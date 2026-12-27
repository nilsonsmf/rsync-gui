import os
import shutil
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.config import RsyncConfig
from src.core.preview import prepare


def listing(*names, rc=0):
    def run(args, consume):
        assert "--dry-run" in args and "--delete" in args
        for name in names:
            consume("*deleting  |" + name)
        return rc
    return run


class SafetyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "src"
        self.dst = self.root / "dst"
        self.src.mkdir()
        self.dst.mkdir()
        (self.src / "keep").touch()
        self.cfg = RsyncConfig(str(self.src), str(self.dst), delete=True)

    def test_paths(self):
        link = self.root / "link"
        link.symlink_to(self.src)
        for path in ("/", ".", self.src, self.src / "nested", self.root, link,
                     self.root / "missing", "host:/"):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                replace(self.cfg, destination=str(path)).validated()

    def test_empty_source(self):
        (self.src / "keep").unlink()
        with self.assertRaises(ValueError):
            self.cfg.validated()

    def test_options(self):
        for option in ("--delete", "--del", "--remove-source-files", "--inplace",
                       "-e ssh", "--", "--exclude='unterminated", "other-source"):
            with self.subTest(option=option), self.assertRaises(ValueError):
                replace(self.cfg, delete=False, extra_options=option).build_args()

    def test_arguments(self):
        args = replace(self.cfg, delete=False, extra_options='--exclude="My Files"').build_args()
        self.assertIn("--exclude=My Files", args)
        self.assertEqual(args[-3:], ["--", str(self.src) + "/", str(self.dst)])

    def test_bandwidth(self):
        for value in ("-1", "0", "1.5", "1 --delete"):
            with self.assertRaises(ValueError):
                replace(self.cfg, bwlimit=value).validated()

    def test_ssh_copy(self):
        remote = replace(self.cfg, delete=False, destination="user@host:/backup")
        self.assertEqual(remote.validated(), remote)
        for target in ("host:/", "host:/../backup", "-bad:/tmp", "host:/dir;cmd"):
            with self.assertRaises(ValueError):
                replace(remote, destination=target).validated()

    def test_dry_run(self):
        args = prepare(replace(self.cfg, dry_run=True), None, None)
        self.assertIn("--dry-run", args)

    def test_delete_needs_approval(self):
        with self.assertRaises(ValueError):
            self.cfg.build_args()

    def test_changed_deletions(self):
        plan = prepare(self.cfg, listing("one"), None)
        with self.assertRaises(ValueError):
            prepare(self.cfg, listing("two"), plan)

    def test_changed_directory(self):
        plan = prepare(self.cfg, listing(), None)
        self.dst.rename(self.root / "old")
        self.dst.mkdir()
        with self.assertRaises(ValueError):
            prepare(self.cfg, listing(), plan)

    def test_failed_preview(self):
        with self.assertRaises(ValueError):
            prepare(self.cfg, listing(rc=23), None)

    def test_malformed_preview(self):
        def malformed(args, consume):
            consume("*deleting  unexpected")
            return 0
        with self.assertRaises(ValueError):
            prepare(self.cfg, malformed, None)

    def test_large_preview(self):
        files = listing(*map(str, range(1001)))
        plan = prepare(self.cfg, files, None)
        self.assertEqual(len(plan.deletions), 1001)
        self.assertIn("--max-delete=1001", prepare(self.cfg, files, plan))

    def test_accepted(self):
        for names in ([], ["a", " b"]):
            plan = prepare(self.cfg, listing(*names), None)
            args = prepare(self.cfg, listing(*reversed(names)), plan)
            self.assertIn(f"--max-delete={len(names) or -1}", args)
            self.assertNotIn("--dry-run", args)

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_real_mirror(self):
        def run(args, consume):
            result = subprocess.run(["rsync", *args], capture_output=True,
                                    env={**os.environ, "LC_ALL": "C"}, text=True, timeout=10)
            for line in result.stdout.splitlines():
                consume(line)
            return result.returncode

        sentinel = self.root / "outside"
        sentinel.touch()
        extra = self.dst / "extra file"
        extra.touch()
        plan = prepare(self.cfg, run, None)
        self.assertEqual(plan.deletions, ("extra file",))
        args = prepare(self.cfg, run, plan)
        self.assertTrue(extra.exists())
        self.assertEqual(run(args, lambda line: None), 0)
        self.assertFalse(extra.exists())
        self.assertTrue((self.dst / "keep").exists())
        self.assertTrue(sentinel.exists())
