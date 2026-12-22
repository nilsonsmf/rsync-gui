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
        calls = []

        def execute(worker, args, consume):
            calls.append(args)
            if "--dry-run" in args:
                consume("*deleting  |obsolete")
            return 0

        with patch("src.core.rsync_worker.RsyncWorker._execute", execute), \
                patch.object(self.window, "_confirm", return_value=approve):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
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

    def wait_until(self, condition):
        from PyQt6.QtCore import QElapsedTimer
        timer = QElapsedTimer()
        timer.start()
        while not condition() and timer.elapsed() < 5000:
            self.app.processEvents()
        self.assertTrue(condition())

    def test_close_while_running(self):
        import sys
        from PyQt6.QtWidgets import QMessageBox

        def execute(worker, args, consume):
            worker._runner._grace = 0.05
            return worker._runner.run([sys.executable, "-c", "import time; time.sleep(4)"], consume)

        self.window._options._delete.setChecked(False)
        with patch("src.core.rsync_worker.RsyncWorker._execute", execute):
            self.window.show()
            self.window._run_rsync()
            self.wait_until(lambda: self.window._progress._status.text() == "Running...")
            self.window.close()
            self.window._close_prompt.button(QMessageBox.StandardButton.Cancel).click()
            self.assertFalse(self.window._stopping)
            self.assertTrue(self.window.isVisible())
            self.window.close()
            self.window._close_prompt.button(QMessageBox.StandardButton.Yes).click()
            self.assertTrue(self.window._stopping)
            self.assertTrue(self.window.isVisible())
            self.wait_until(lambda: not self.window.isVisible())
            self.assertIsNone(self.window._worker)
            self.assertEqual(self.window._progress._status.text(), "Cancelled")

    def test_stop_during_second_preview(self):
        calls = []

        def execute(worker, args, consume):
            calls.append(args)
            if len(calls) == 2:
                worker.stop()
            return 0

        with patch("src.core.rsync_worker.RsyncWorker._execute", execute), \
                patch.object(self.window, "_confirm", return_value=True):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("--dry-run" in args for args in calls))
        self.assertEqual(self.window._progress._status.text(), "Cancelled")

    def test_failure_then_retry(self):
        self.window._options._delete.setChecked(False)
        with patch("src.core.rsync_worker.RsyncWorker._execute",
                   side_effect=[PermissionError("denied"), 23, 0]):
            for expected in ("Failed", "Partial transfer", "Completed"):
                self.window._run_rsync()
                self.wait_until(lambda: self.window._worker is None)
                self.assertTrue(self.window._progress._status.text().startswith(expected))
                self.assertTrue(self.window._run_btn.isEnabled())
                self.assertFalse(self.window._stop_btn.isEnabled())
        self.assertEqual(len(self.window._storage.get_job_history()), 1)
