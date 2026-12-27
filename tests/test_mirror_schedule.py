import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core.config import RsyncConfig
from src.core.mirror_policy import MirrorPolicy, scheduled_plan
from src.core.process import ProcessRunner
from src.core.profiles import ProfileStore
from src.core.schedules import Schedules
from src.core.storage import Storage


class MirrorScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src, self.dst = self.root / "src", self.root / "dst"
        self.src.mkdir()
        self.dst.mkdir()
        (self.src / "new").write_text("new")
        (self.dst / "old").touch()
        self.cfg = RsyncConfig(str(self.src), str(self.dst), delete=True)
        self.store = ProfileStore(self.root / ".config/rsync-gui")
        self.store.save("docs", self.cfg)
        self.history = Storage(self.root / ".config/rsync-gui/config.yaml")
        launcher = self.root / "rsync-gui"
        launcher.touch(mode=0o700)
        self.env = dict(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / ".config"),
                        RSYNC_GUI_LAUNCHER=str(launcher))
        env = patch.dict(os.environ, self.env)
        env.start()
        self.addCleanup(env.stop)
        self.manager = Schedules(self.store, self.history, ctl=lambda *a: "")
        self.run_cmd = ProcessRunner().run

    def save(self):
        self.manager.change("set", "docs", "Fri", "02:00", allow_mirror=True)
        service, timer = self.manager._paths("docs")
        self.assertIn("Fri *-*-* 02:00:00", timer.read_text())
        return shlex.split(service.read_text().split("ExecStart=:")[1])[1:]

    def invoke(self, args, expected="Blocked"):
        result = subprocess.run([sys.executable, "-m", "src", *args],
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, int(expected == "Blocked"), result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], expected)
        if expected == "Blocked":
            job = self.history.get_job_history(issues=True, origin="scheduled")[0]
            self.assertEqual(job.status, expected)
            self.assertIn("blocked=", job.options)
            self.assertTrue((self.dst / "old").exists())
            self.assertFalse((self.dst / "new").exists())

    def test_large_mirror_without_count_scan(self):
        policy = MirrorPolicy.capture(self.cfg, self.run_cmd)
        def listing(args, consume):
            self.assertIn("--dry-run", args)
            for i in range(1200):
                consume(f"*deleting  |file{i}")
            return 0
        plan = scheduled_plan(self.cfg, listing, self.fail, policy)
        self.assertIn("--max-delete=1200", plan)

    def test_changed_target_and_empty_source(self):
        args = self.save()
        self.dst.rename(self.root / "previous")
        self.dst.mkdir()
        (self.dst / "old").touch()
        self.invoke(args)
        with self.assertRaisesRegex(ValueError, "Directory changed"):
            self.manager.change("resume", "docs", allow_mirror=True)
        args = self.save()
        (self.src / "new").unlink()
        self.invoke(args)
        self.src.rmdir()
        self.invoke(args)

    def test_revoke_and_change(self):
        args = self.save()
        service, _ = self.manager._paths("docs")
        token = args[-1]
        legacy = token.replace("v2:", "50:10:")
        service.write_text(service.read_text().replace(token, legacy))
        self.invoke([*args[:-1], legacy])
        row, = self.manager.rows()
        self.assertEqual(row["state"], "Reauthorize")
        self.assertNotIn("percent", row)
        self.assertNotIn("maximum", row)
        new = self.save()
        self.invoke([*args[:-1], legacy])
        self.manager.change("remove", "docs")
        self.invoke(new)

    def test_mismatch_and_preview_failure(self):
        policy = MirrorPolicy.capture(self.cfg, self.run_cmd)

        def listing(args, consume):
            self.assertIn("--dry-run", args)
            consume("*deleting  |" + next(names))
            return 0

        names = iter(("a", "b"))
        with self.assertRaisesRegex(ValueError, "Preview changed"):
            scheduled_plan(self.cfg, listing, self.run_cmd, policy)
        with self.assertRaisesRegex(ValueError, "Preview failed"):
            scheduled_plan(self.cfg, lambda *_: 23, self.run_cmd, policy)

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_installed_service_arguments(self):
        for i in range(1001):
            (self.dst / str(i)).touch()
        self.invoke(self.save(), "Completed")
        self.assertEqual(list(self.dst.iterdir()), [self.dst / "new"])
        self.assertFalse((self.dst / "old").exists())
        self.assertEqual((self.dst / "new").read_text(), "new")
