import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

from src.core.config import RsyncConfig
from src.core.profiles import ProfileStore


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.src = self.home / "my source"
        self.dst = self.home / "my destination"
        self.src.mkdir()
        self.dst.mkdir()
        (self.src / "file").write_text("data")
        self.config = RsyncConfig(str(self.src), str(self.dst))
        self.directory = self.home / ".config/rsync-gui"
        self.store = ProfileStore(self.directory)
        self.env = dict(os.environ, HOME=str(self.home), DISPLAY="", WAYLAND_DISPLAY="")

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-m", "src", *args],
                                env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_profile_lifecycle(self):
        self.cli("save", "docs", self.src, self.dst, "--compress", "--bwlimit", "512",
                 '--extra=--exclude="Skip This"')
        self.assertEqual((self.directory / "profiles.yaml").stat().st_mode & 0o777, 0o600)
        cfg = json.loads(self.cli("show", "docs", "--json").stdout)
        self.assertTrue(cfg["compress"])
        self.assertEqual(cfg["bwlimit"], "512")
        self.assertNotIn("dry_run", cfg)
        self.cli("save", "docs", self.src, self.dst, code=2)
        self.cli("save", "docs", self.src, self.dst, "--replace")
        self.assertEqual(self.store.get("docs"), self.config)
        self.cli("remove", "docs")
        self.assertEqual(json.loads(self.cli("list", "--json").stdout), [])
        self.assertTrue((self.src / "file").exists())

    def test_no_qt_imports(self):
        code = """
import sys
from src.__main__ import main
sys.argv = ["rsync-gui", "status"]
assert main() == 0
assert not any(name.startswith("PyQt") for name in sys.modules)
"""
        subprocess.run([sys.executable, "-c", code], env=self.env, check=True, timeout=10)

    def test_invalid_settings(self):
        self.cli("save", "../bad", self.src, self.dst, code=2)
        self.cli("save", "docs", self.src, self.dst, "--extra=--delete", code=2)
        self.cli("run", "missing", code=2)
        self.assertEqual(self.store.all(), {})

    def test_invalid_file_is_preserved(self):
        self.directory.mkdir(parents=True)
        path = self.directory / "profiles.yaml"
        for raw in ("[", "version: 42", "version: 1\nprofiles: {docs: null}"):
            path.write_text(raw)
            with self.assertRaises(ValueError):
                self.store.save("docs", self.config)
            self.assertEqual(path.read_text(), raw)

    def test_wrong_boolean_type(self):
        self.store.save("docs", self.config)
        path = self.directory / "profiles.yaml"
        data = yaml.safe_load(path.read_text())
        data["profiles"]["docs"]["delete"] = "false"
        path.write_text(yaml.safe_dump(data))
        self.cli("run", "docs", code=2)

    def test_lock_across_processes(self):
        self.store.save("docs", self.config)
        with self.store.acquire("docs"):
            result = self.cli("run", "docs", code=2)
            self.assertIn("already running", result.stderr)
            status = json.loads(self.cli("status", "docs", "--json").stdout)
            self.assertTrue(status[0]["running"])
        self.assertFalse(self.store.running("docs"))

    def test_mirror_is_never_executed_unattended(self):
        self.cli("save", "docs", self.src, self.dst, "--mirror")
        result = self.cli("run", "docs", code=2)
        self.assertIn("confirmation", result.stderr)

    def test_revalidation(self):
        self.store.save("docs", self.config)
        self.src.rename(self.home / "gone")
        result = self.cli("run", "docs", "--json", code=1)
        self.assertEqual(json.loads(result.stdout)["status"], "Failed")
        self.assertFalse(self.store.running("docs"))

    def test_monitoring(self):
        self.store.save("docs", self.config)
        executable = self.home / "rsync"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o700)
        self.env["PATH"] = str(self.home)
        success = json.loads(self.cli("run", "docs", "--json").stdout)
        executable.write_text("#!/bin/sh\n[ \"$1\" = --stats ] && exit 0\nexit 23\n")
        failure = json.loads(self.cli("run", "docs", "--scheduled", "--json", code=23).stdout)
        self.assertEqual(failure["origin"], "scheduled")
        executable.write_text("#!/bin/sh\nexit 0\n")
        self.cli("run", "docs", "--dry-run")
        row, = json.loads(self.cli("status", "docs", "--json").stdout)
        self.assertEqual(row["last_status"], "Simulated")
        self.assertEqual(row["last_sync_status"], "Partial")
        self.assertEqual(row["last_success"], success["timestamp"])
        self.assertEqual(json.loads(self.cli("logs", "--issues", "--origin", "scheduled",
                                             "--json").stdout), [failure])
        self.assertEqual(json.loads(self.cli("logs", "--limit", "1", "--offset", "1",
                                             "--json").stdout), [failure])
        self.cli("logs", "--limit", "0", code=2)

    def test_rsync_exit_code_and_history(self):
        self.store.save("docs", self.config)
        executable = self.home / "rsync"
        executable.write_text("#!/bin/sh\n[ \"$1\" = --stats ] && exit 0\necho 'sent 101 bytes  received 30 bytes'\nexit 23\n")
        executable.chmod(0o700)
        self.env["PATH"] = str(self.home)
        result = self.cli("run", "docs", "--json", code=23)
        record = json.loads(result.stdout)
        self.assertEqual(record["status"], "Partial")
        self.assertEqual(record["profile"], "docs")
        self.assertEqual(record["bytes_sent"], 101)
        self.assertEqual(json.loads(self.cli("logs", "docs", "--json").stdout), [record])
        self.assertEqual(json.loads(self.cli("status", "--json").stdout)[0]["last_status"], "Partial")

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_real_run(self):
        sentinel = self.dst / "extra"
        sentinel.touch()
        self.cli("save", "docs", self.src, self.dst, "--mirror")
        self.cli("run", "docs", "--dry-run")
        self.assertFalse((self.dst / "file").exists())
        self.assertTrue(sentinel.exists())
        self.cli("save", "docs", self.src, self.dst, "--replace")
        self.cli("run", "docs")
        self.assertEqual((self.dst / "file").read_text(), "data")
        self.assertTrue(sentinel.exists())
