import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core.config import RsyncConfig
from src.core.profiles import ProfileStore
from src.core.schedules import Schedules, fingerprint, systemctl, units
from src.core.storage import JobRecord, Storage


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="schedule test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        directory = self.home / ".config/rsync-gui"
        self.store = ProfileStore(directory)
        self.history = Storage(directory / "config.yaml")
        self.src = self.home / "src"
        self.src.mkdir()
        self.cfg = RsyncConfig(source=str(self.src), destination=str(self.home / "dst"))
        self.store.save("docs", self.cfg)
        self.launcher = self.home / "rsync-gui"
        self.launcher.write_text("#!/bin/sh\nexit 0\n")
        self.launcher.chmod(0o700)
        env = patch.dict(os.environ, RSYNC_GUI_LAUNCHER=str(self.launcher))
        env.start()
        self.addCleanup(env.stop)
        self.enabled = False
        self.active = False
        self.calls = []
        self.backend = Schedules(self.store, self.history, self.home / "units", self.ctl)
        self.service, self.timer = self.backend._paths("docs")

    def ctl(self, action, *args):
        self.calls.append((action, *args))
        if action == "enable":
            self.enabled = True
            if "--now" in args:
                self.active = True
        elif action == "disable":
            self.enabled = self.active = False
        elif action == "start":
            self.active = True
        elif action == "show":
            return (f"Id={self.timer.name}\nActiveState={'active' if self.active else 'inactive'}\n"
                    f"UnitFileState={'enabled' if self.enabled else 'disabled'}\n"
                    "NextElapseUSecRealtime=Mon 2026-12-28 03:20:00 UTC\n")
        return ""

    def test_run_now(self):
        self.backend.change("set", "docs", "daily", "02:00")
        self.backend.run_now("docs", fingerprint(self.cfg))
        self.assertIn(("start", "--no-block", self.service.name), self.calls)
        with self.assertRaises(ValueError):
            self.backend.run_now("docs", "stale")
        self.assertTrue(self.active)

    def test_lifecycle(self):
        self.assertEqual(self.backend.rows()[0]["state"], "Not scheduled")
        self.backend.change("set", "docs", "weekdays", "03:20")
        row, = self.backend.rows()
        self.assertEqual(row["state"], "Active")
        self.assertEqual(row["calendar"], "Mon..Fri 03:20")
        self.assertIn("03:20:00", row["next_run"])
        self.assertIn(fingerprint(self.cfg), self.service.read_text())
        self.assertNotIn(str(self.src), self.service.read_text())
        self.backend.change("pause", "docs")
        self.assertEqual(self.backend.rows()[0]["state"], "Paused")
        self.backend.change("resume", "docs")
        self.assertTrue(self.active)
        self.backend.change("set", "docs", "Sun", "23:00")
        self.assertEqual(self.backend.rows()[0]["calendar"], "Sun 23:00")
        self.backend.change("remove", "docs")
        self.assertFalse(self.timer.exists() or self.service.exists() or self.active)
        self.assertEqual(self.store.get("docs"), self.cfg)

    def test_missing_profile_cleanup(self):
        self.backend.change("set", "docs", at="02:00")
        self.store.remove("docs")
        self.assertEqual(self.backend.rows()[0]["state"], "Profile missing")
        self.backend.change("remove", "docs")
        self.assertEqual(self.backend.rows(), [])

    def test_changed_profile_blocks_run(self):
        self.backend.change("set", "docs", at="02:00")
        self.store.save("docs", RsyncConfig(str(self.src), str(self.home / "other")), True)
        self.assertEqual(self.backend.rows()[0]["state"], "Profile changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.backend.change("resume", "docs")
        result = subprocess.run([sys.executable, "-m", "src", "run", "docs", "--scheduled",
                                 "--expected-profile", fingerprint(self.cfg)],
                                env=dict(os.environ, HOME=str(self.home)), capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Profile changed", result.stderr)
        self.assertFalse((self.home / "other").exists())

    def test_unsafe_input(self):
        for at in ("24:00", "1:00", "20:00\nExecStart=bad", "11:60"):
            with self.assertRaises(ValueError):
                self.backend.change("set", "docs", at=at)
        with self.assertRaises(ValueError):
            self.backend.change("remove", "../docs")
        (self.src / "file").touch()
        (self.home / "dst").mkdir()
        self.store.save("docs", RsyncConfig(str(self.src), self.cfg.destination, delete=True), True)
        with self.assertRaisesRegex(ValueError, "Mirrors"):
            self.backend.change("set", "docs", at="02:00")
        self.assertEqual(self.calls, [])

    def test_refuse_unmanaged_units_and_links(self):
        self.timer.parent.mkdir()
        self.timer.write_text("external")
        with self.assertRaisesRegex(ValueError, "Unmanaged"):
            self.backend.change("set", "docs", at="02:00")
        self.assertEqual(self.timer.read_text(), "external")
        self.timer.unlink()
        self.timer.symlink_to(self.launcher)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.backend.change("remove", "docs")
        self.assertEqual(self.calls, [])

    def test_activation_failure_rolls_back(self):
        self.backend.change("set", "docs", at="02:00")
        previous = self.timer.read_bytes()

        def broken(*args):
            if args[:2] == ("enable", "--now"):
                raise OSError("activation failed")
            return self.ctl(*args)

        self.backend.ctl = broken
        with self.assertRaisesRegex(OSError, "activation failed"):
            self.backend.change("set", "docs", at="03:00")
        self.assertEqual(self.timer.read_bytes(), previous)
        self.assertTrue(self.enabled and self.active)

    def test_history_excludes_manual_and_preview(self):
        for origin, status in (("scheduled", "Partial"), ("cli", "Completed"), ("scheduled", "Simulated")):
            self.history.add_job(JobRecord("2026-12-27", "/a", "/b", status, profile="docs", origin=origin))
        self.assertEqual(self.backend.rows()[0]["last_status"], "Partial")

    def test_manager_unavailable(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("systemctl", 8)):
            with self.assertRaisesRegex(OSError, "Timed out"):
                systemctl("show")

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze unavailable")
    def test_systemd_syntax(self):
        self.backend.change("set", "docs", "weekdays", "02:00")
        subprocess.run(["systemd-analyze", "verify", self.timer, self.service], check=True, timeout=15)
