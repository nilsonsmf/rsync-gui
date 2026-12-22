import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@unittest.skipUnless(find_spec("PyQt6"), "PyQt6 unavailable")
class WindowTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        from src.core.storage import Storage
        from src.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        src, dst = root / "src", root / "dst"
        src.mkdir()
        dst.mkdir()
        (src / "file").touch()
        with patch("src.ui.main_window.Storage", return_value=Storage(str(root / "test.yaml"))):
            self.window = MainWindow()
        self.addCleanup(self.window.close)
        self.window._source.path = str(src)
        self.window._dest.path = str(dst)
        self.window._options._delete.setChecked(True)

    def run_job(self, approve):
        from PyQt6.QtCore import QElapsedTimer

        calls = []

        def execute(worker, args, consume):
            calls.append(args)
            if "--dry-run" in args:
                consume("*deleting  |obsolete")
            return 0

        with patch("src.core.rsync_worker.RsyncWorker._execute", execute), \
                patch.object(self.window, "_confirm", return_value=approve):
            self.window._run_rsync()
            timer = QElapsedTimer()
            timer.start()
            while self.window._worker and timer.elapsed() < 5000:
                self.app.processEvents()
            self.assertIsNone(self.window._worker)
            self.assertTrue(self.window._run_btn.isEnabled())
        return calls

    def test_reject(self):
        calls = self.run_job(False)
        self.assertEqual(len(calls), 1)
        self.assertIn("--dry-run", calls[0])

    def test_confirm(self):
        calls = self.run_job(True)
        self.assertEqual(len(calls), 3)
        self.assertIn("--dry-run", calls[0])
        self.assertIn("--dry-run", calls[1])
        self.assertIn("--max-delete=1", calls[2])
