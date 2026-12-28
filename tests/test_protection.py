import os
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.core.config import RsyncConfig
from src.core.engine import SyncEngine
from src.core.job import JobState
from src.core.preview import prepare
from src.core.profiles import ProfileStore
from src.core.protection import destination_lock, enroll, operation, restore, verify
from src.core.schedules import fingerprint
from src.core.vault import ARCHIVE, MARKER, operate


class ProtectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="sync test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.dst = self.root / "source", self.root / "destination"
        self.src.mkdir()
        self.dst.mkdir()
        (self.src / "new").write_text("new data")
        self.cfg = RsyncConfig(str(self.src), str(self.dst))

    def test_same_destination_different_profile(self):
        alias = self.root / "alias"
        alias.symlink_to(self.dst)
        with destination_lock(str(alias)):
            with self.assertRaisesRegex(ValueError, "Another job"):
                with destination_lock(str(self.dst) + "/"):
                    self.fail()
        with destination_lock(str(self.dst)):
            pass

    def test_wrong_volume_blocks(self):
        cfg = enroll(self.cfg, 0)
        verify(cfg)
        (self.dst / MARKER).unlink()
        with self.assertRaisesRegex(ValueError, "marker missing"):
            verify(cfg)
        self.src.rename(self.root / "moved")
        self.src.mkdir()
        with self.assertRaisesRegex(ValueError, "Source directory changed"):
            verify(cfg)

    def test_no_marker_as_source(self):
        (self.src / "new").rename(self.src / MARKER)
        with self.assertRaisesRegex(ValueError, "empty source"):
            replace(self.cfg, delete=True).validated()

    def test_protected_profile(self):
        store = ProfileStore(self.root)
        store.save("docs", self.cfg)
        protected = store.protect("docs", self.cfg, 15)
        self.assertNotEqual(fingerprint(self.cfg), fingerprint(protected))
        self.assertEqual(store.get("docs"), protected)
        with self.assertRaises(ValueError):
            store.save("docs", self.cfg, True)

    def test_space_estimate(self):
        def listing(args, consume):
            self.assertIn("--dry-run", args)
            consume("Total transferred file size: 1,001 bytes")
            return 0

        with patch("src.core.protection.available", return_value=1000):
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                prepare(self.cfg, listing, None)

    def test_version_totals(self):
        cfg = enroll(self.cfg, 7)
        operation(cfg, "begin")
        self.assertEqual(operation(cfg, "summary"), [])
        data = Path(operation(cfg, "begin"))
        (data / "empty").touch()
        (data / "nested").mkdir()
        (data / "nested" / "file").write_bytes(b"abc")
        (data / "link").symlink_to(self.src)
        (data / "alias").symlink_to(data / "nested" / "file")
        other = Path(operation(cfg, "begin"))
        (other / "file").write_bytes(b"12345")
        self.assertCountEqual(operation(cfg, "summary"),
                              [[data.parent.name, 2, 3], [other.parent.name, 1, 5]])

    def test_retention_and_safe_restore(self):
        cfg = enroll(self.cfg, 7)
        data = Path(operation(cfg, "begin"))
        (data / "lost file").write_text("old")
        (data / "unsafe").symlink_to(self.src / "new")
        key, = operation(cfg, "list")
        self.assertEqual(operation(cfg, "files", key=key), ["lost file"])
        target = self.root / "saved"
        restore(cfg, key, "lost file", target)
        self.assertEqual(target.read_text(), "old")
        for path in ("unsafe", "../owner", "/etc/hosts"):
            with self.assertRaises(ValueError):
                restore(cfg, key, path, self.root / "invalid")
        with self.assertRaises(ValueError):
            restore(cfg, key, "lost file", target)
        with self.assertRaises(ValueError):
            restore(cfg, key, "lost file", self.src / "restored")
        keep = self.dst / ARCHIVE / "unrelated"
        keep.touch()
        stamp = int(key.split("-")[0])
        for days in (7, 15, 30, 90):
            with patch("src.core.vault.time.time", return_value=stamp + days * 86400 - 1):
                operate("prune", cfg.destination, cfg.marker, days)
                self.assertTrue(data.exists())
        with patch("src.core.vault.time.time", return_value=stamp + 8 * 86400):
            operate("prune", cfg.destination, cfg.marker, 7)
        self.assertFalse(data.exists())
        self.assertTrue(keep.exists())
        self.assertEqual((self.src / "new").read_text(), "new data")

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_versioned_mirror(self):
        cfg = enroll(replace(self.cfg, delete=True), 30)
        (self.dst / "new").write_text("former")
        (self.dst / "obsolete").write_text("gone")
        engine = SyncEngine(cfg)
        engine.run()
        self.assertEqual(engine.state, JobState.AWAITING_CONFIRMATION, engine.error)
        self.assertEqual(engine.result.deletions, ("obsolete",))
        self.assertEqual(operation(cfg, "list"), [])
        transfer = SyncEngine(cfg, engine.result)
        transfer.run()
        self.assertEqual(transfer.state, JobState.COMPLETED, transfer.error)
        key, = operation(cfg, "list")
        self.assertEqual(operation(cfg, "files", key=key), ["new", "obsolete"])
        restore(cfg, key, "obsolete", self.root / "copy")
        self.assertEqual((self.root / "copy").read_text(), "gone")
        self.assertEqual((self.dst / "new").read_text(), "new data")
        self.assertTrue((self.dst / MARKER).exists())
