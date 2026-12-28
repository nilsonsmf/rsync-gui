import os
import shutil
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

        with patch("src.core.engine.SyncEngine._execute", execute), \
                patch.object(self.window, "_confirm", return_value=approve):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
            self.assertTrue(self.window._run_btn.isEnabled())
        return calls

    def test_reject(self):
        calls = self.run_job(False)
        self.assertEqual(len(calls), 1)
        job, = self.window._storage.get_job_history()
        self.assertEqual(job.status, "Cancelled")
        self.assertIn("--dry-run", calls[0])

    def test_confirm(self):
        calls = self.run_job(True)
        self.assertEqual(len(calls), 3)
        job, = self.window._storage.get_job_history()
        self.assertEqual(job.status, "Completed")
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
            if "--stats" in args and "--delete" not in args:
                return 0
            worker._runner._grace = 0.05
            return worker._runner.run([sys.executable, "-c", "import time; time.sleep(4)"], consume)

        self.window._options._delete.setChecked(False)
        with patch("src.core.engine.SyncEngine._execute", execute):
            self.window.show()
            self.window._run_rsync()
            self.wait_until(lambda: self.window._progress._status.text() == "Syncing…")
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

        with patch("src.core.engine.SyncEngine._execute", execute), \
                patch.object(self.window, "_confirm", return_value=True):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("--dry-run" in args for args in calls))
        self.assertEqual(self.window._progress._status.text(), "Cancelled")

    def test_failure_then_retry(self):
        self.window._options._delete.setChecked(False)
        with patch("src.core.engine.SyncEngine._execute",
                   side_effect=[PermissionError("denied"), 0, 23, 0, 0]):
            for expected in ("Failed", "Partial transfer", "Completed"):
                self.window._run_rsync()
                self.wait_until(lambda: self.window._worker is None)
                self.assertTrue(self.window._progress._status.text().startswith(expected))
                self.assertTrue(self.window._run_btn.isEnabled())
                self.assertFalse(self.window._stop_btn.isEnabled())
        jobs = self.window._storage.get_job_history()
        self.assertEqual([j.status for j in jobs], ["Completed", "Partial", "Failed"])
        self.assertEqual([j.exit_code for j in jobs], [0, 23, None])
        self.assertEqual(self.window._history._table.item(1, 5).text(), "Partial (23)")

    def test_preview_failure(self):
        with patch("src.core.engine.SyncEngine._execute", return_value=23):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
        job, = self.window._storage.get_job_history()
        self.assertEqual((job.status, job.exit_code), ("Failed", 23))

    def test_simulated_history(self):
        def execute(worker, args, consume):
            self.assertIn("--no-human-readable", args)
            consume("sent 1536 bytes  received 20 bytes  3112 bytes/sec")
            return 0

        self.window._options._extra.setText("--exclude=private-pattern")
        with patch("src.core.engine.SyncEngine._execute", execute):
            self.window._simulate.click()
            self.wait_until(lambda: self.window._worker is None)
        job, = self.window._storage.get_job_history()
        self.assertEqual(job.status, "Simulated")
        self.assertIn("dry_run", job.options)
        self.assertNotIn("private-pattern", job.options)
        self.assertEqual((job.bytes_sent, job.bytes_received), (1536, 20))
        self.assertEqual(self.window._history._table.item(0, 3).text(), "1.5KiB")
        self.assertEqual(self.window._storage.get_recent_destinations(), [])

    def test_disk_full_does_not_change_result(self):
        self.window._options._delete.setChecked(False)
        with patch("src.core.engine.SyncEngine._execute", return_value=0), \
                patch.object(self.window._storage, "add_job", side_effect=OSError("disk full")):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
        self.assertEqual(self.window._progress._status.text(), "Completed")
        self.assertIn("disk full", self.window._progress._log.toPlainText())
        self.assertTrue(self.window._run_btn.isEnabled())
        self.assertEqual(self.window._history._table.rowCount(), 1)

    def test_live_progress_and_completion(self):
        from src.core.progress_parser import OutputBuffer, Progress

        panel = self.window._progress
        buf = OutputBuffer()
        panel.attach(buf)
        panel.begin_transfer()
        buf.update(Progress(1024, 50, "3.00MB/s", "0:00:01"))
        panel._refresh()
        self.assertEqual(panel._bar.value(), 50)
        self.assertIn("3.00MB/s", panel._metrics.text())
        self.assertIn("ETA 0:00:01", panel._metrics.text())
        panel._sample_time -= 6
        panel._refresh()
        self.assertNotIn("ETA", panel._metrics.text())
        buf.update(Progress(2048, 100, "3.00MB/s", None))
        buf.append("last line")
        panel.detach()
        panel.finish(False)
        self.assertEqual(panel._bar.value(), 99)
        self.assertFalse(panel._timer.isActive())
        self.assertIn("last line", panel._log.toPlainText())
        self.assertNotIn("ETA", panel._metrics.text())

    def test_progress_does_not_flood_log(self):
        def execute(worker, args, consume):
            consume("File: example")
            consume("2048 65% 1.23MB/s 0:00:01")
            return 0

        self.window._options._delete.setChecked(False)
        with patch("src.core.engine.SyncEngine._execute", execute):
            self.window._run_rsync()
            self.wait_until(lambda: self.window._worker is None)
        panel = self.window._progress
        self.assertEqual(panel._bar.value(), 100)
        self.assertIn("2.0 KiB", panel._metrics.text())
        self.assertIn("File: example", panel._log.toPlainText())
        self.assertNotIn("65%", panel._log.toPlainText())
        self.assertIn("Completed", panel._log.toPlainText())

    def test_mode_and_path_guards(self):
        w = self.window
        w._dest.path = "user@server:/"
        self.assertFalse(w._run_btn.isEnabled())
        self.assertFalse(w._simulate.isEnabled())
        w._dest.path = "user@server:/backup"
        self.assertTrue(w._simulate.isEnabled())
        w._options._copy.click()
        self.assertFalse(w._options.to_config().delete)
        self.assertTrue(w._run_btn.isEnabled())
        w._dest.path = w._source.path
        self.assertFalse(w._run_btn.isEnabled())
        w._dest.path = ""
        self.assertFalse(w._run_btn.isEnabled())

    def test_browse_destination(self):
        w = self.window
        with patch("src.ui.destination_selector.QFileDialog.getExistingDirectory",
                   side_effect=["/mnt/data", ""]):
            w._dest._browse_btn.click()
            w._dest._browse_btn.click()
        self.assertEqual(w._dest.path, "/mnt/data")

    def test_authorize_scheduled_mirror(self):
        from PyQt6.QtWidgets import QMessageBox
        panel = self.window._schedules
        panel.backend.profiles.save("docs", self.window._snapshot())
        panel._display(panel.backend.rows(), "")
        panel.table.selectRow(0)
        self.assertTrue(panel.save.isEnabled())
        with patch.object(panel, "_start") as start:
            with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel):
                panel.save.click()
                start.assert_not_called()
            with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
                panel.save.click()
                self.assertIs(start.call_args.args[0][-1], True)

    def test_schedule_panel(self):
        from PyQt6.QtCore import QThreadPool
        from PyQt6.QtWidgets import QMessageBox
        panel = self.window._schedules
        row = dict(profile="docs", state="Paused", calendar="Sun 17:00", next_run="",
                   last_status="Partial", last_finished="2026-12-27T11:00:00", running=False)
        with patch.object(panel.backend, "rows", return_value=[row]):
            panel.refresh()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(3000))
            self.app.processEvents()
        panel.table.selectRow(0)
        self.assertEqual(panel.days.currentData(), "Sun")
        self.assertEqual(panel.time.time().toString("HH:mm"), "17:00")
        self.assertEqual(panel.pause.text(), "Resume")
        self.assertTrue(panel.remove.isEnabled())
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel), \
                patch.object(panel, "_start") as start:
            panel.remove.click()
            start.assert_not_called()
        panel._display(None, "No user session")
        self.assertFalse(panel.save.isEnabled())
        self.assertEqual(panel.info.text(), "No user session")

    def test_history_origin_and_issue_filters(self):
        from src.core.storage import JobRecord
        store = self.window._storage
        history = self.window._history
        for origin, status in (("cli", "Failed"), ("scheduled", "Partial"), ("scheduled", "Completed")):
            store.add_job(JobRecord("2026-12-27", "/src", "/dst", status, origin=origin))
        history._origin.setCurrentIndex(history._origin.findData("scheduled"))
        self.assertEqual(history._table.rowCount(), 2)
        history._issues.setChecked(True)
        self.assertEqual(history._table.rowCount(), 1)
        self.assertEqual(history._table.item(0, 7).text(), "Scheduled")
        history._table.selectRow(0)
        history.refresh()
        self.assertTrue(history._reuse.isEnabled())

    def test_history_reuse_clears_destructive_options(self):
        w = self.window
        self.run_job(False)
        w._options._extra.setText("--checksum")
        w._nav.button(1).click()
        history = w._history
        history._search.setText("missing-path")
        self.assertTrue(history._table.isRowHidden(0))
        history._search.clear()
        history._table.selectRow(0)
        self.assertTrue(history._reuse.isEnabled())
        with patch("src.ui.main_window.RsyncWorker.start") as start:
            history._reuse.click()
            start.assert_not_called()
        self.assertEqual(w._pages.currentIndex(), 0)
        self.assertFalse(w._options.to_config().delete)
        self.assertEqual(w._options.to_config().extra_options, "")

    def test_cancel_advanced_options(self):
        from PyQt6.QtCore import QTimer
        panel = self.window._options

        def edit():
            panel._compress.setChecked(True)
            panel._bwlimit.setText("-1")
            panel._apply()
            panel._dialog.reject()

        QTimer.singleShot(0, edit)
        panel.edit()
        self.assertFalse(panel.to_config().compress)
        self.assertEqual(panel.to_config().bwlimit, "")
        self.assertTrue(panel.to_config().delete)

    def test_remote_mirror_actions(self):
        w = self.window
        w._dest.path = "user@192.0.2.4:/home/user/snapshots/backup/"
        self.assertTrue(w._run_btn.isEnabled())
        self.assertTrue(w._simulate.isEnabled())
        self.assertIn("SSH mirror", w._hint.text())
        self.assertEqual(w._run_btn.text().strip(), "Review mirror")
        self.assertEqual(w._snapshot().validated().destination,
                         "user@192.0.2.4:/home/user/snapshots/backup")

    def test_overview_and_protection(self):
        from PyQt6.QtWidgets import QMessageBox
        w = self.window
        self.assertIs(w._pages.currentWidget(), w._overview)
        w._profiles.store.save("docs", w._snapshot())
        w._profiles.refresh("docs")
        w._profiles.load(w._profiles._combo.currentIndex())
        w._versions.refresh()
        panel = w._versions
        panel.days.setCurrentIndex(panel.days.findData(30))
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            panel.save.click()
            self.wait_until(lambda: not panel.busy)
        self.assertEqual(w._snapshot().retention, 30, panel.info.text())
        self.assertTrue(w._snapshot().marker)
        w._overview.refresh()
        self.wait_until(lambda: not w._overview.busy)
        self.assertEqual(w._overview.table.item(0, 0).text(), "docs")

    def test_custom_mirror_uses_saved_protection(self):
        w = self.window
        cfg = w._snapshot()
        store = w._profiles.store
        store.save("docs", cfg)
        store.protect("docs", cfg, 30)
        w._dest.path = cfg.destination + "/"
        calls = self.run_job(True)
        self.assertIn("--backup", calls[-1])
        self.assertNotIn("--backup", calls[0])
        self.assertIn("archive=empty", w._storage.get_job_history()[0].options)
        self.assertFalse(store.running("docs"))
        store.save("other", cfg)
        store.protect("other", cfg, 7)
        with patch("src.ui.main_window.RsyncWorker.start") as start:
            w._run_rsync()
            start.assert_not_called()
        self.assertIn("Conflicting protection", w._progress._log.toPlainText())

    @unittest.skipUnless(shutil.which("rsync"), "rsync unavailable")
    def test_manual_reuse_archives_and_displays_previous_file(self):
        from src.core.protection import restore
        w = self.window
        cfg = w._snapshot()
        store = w._profiles.store
        store.save("docs", cfg)
        protected = store.protect("docs", cfg, 30)
        dst = Path(cfg.destination)
        (dst / "extra").touch()
        (dst / "file").write_text("previous")
        (Path(cfg.source) / "file").write_text("new")
        w._reuse_paths(cfg.source + "/", cfg.destination)
        w.show()
        w._run_rsync()
        self.wait_until(lambda: w._worker is None)
        self.assertIn("archive=created", w._storage.get_job_history()[0].options)
        self.assertTrue((dst / "extra").exists())
        self.assertEqual((dst / "file").read_text(), "new")
        panel = w._versions
        w._nav.button(4).click()
        self.wait_until(lambda: not panel.busy)
        self.assertEqual(panel.versions.count(), 1, panel.info.text())
        self.assertIn("1 file  ·  8 B", panel.versions.item(0).text())
        panel.versions.setCurrentRow(0)
        self.wait_until(lambda: not panel.busy)
        self.assertEqual(panel.files.item(0).text(), "file")
        restore(protected, panel.keys[0], "file", dst.parent / "recovered")
        self.assertEqual((dst.parent / "recovered").read_text(), "previous")

    def test_version_labels(self):
        panel = self.window._versions
        panel.dates([["1700000000-a", 2, 1536], ["1700000000-b", None, None]])
        self.assertIn("2 files  ·  1.5 KiB", panel.versions.item(0).text())
        self.assertIn("Totals unavailable", panel.versions.item(1).text())

    def test_english_interface(self):
        window = self.window
        self.assertEqual(window._nav.button(1).text().strip(), "History")
        self.assertEqual(window._simulate.text().strip(), "Dry run")
        self.assertEqual(window._run_btn.text().strip(), "Review mirror")
        window._options.set_copy_mode()
        self.assertEqual(window._run_btn.text().strip(), "Sync now")
        self.assertEqual(window._options._dialog.windowTitle(), "Advanced options")
        self.assertEqual(window._history._table.horizontalHeaderItem(5).text(), "Status")

    def test_profile_roundtrip(self):
        w = self.window
        w._options._compress.setChecked(True)
        bar = w._profiles
        with patch("src.ui.profile_bar.QInputDialog.getText", return_value=("docs", True)):
            bar.save()
        self.assertEqual(bar.name, "docs")
        w._options.set_copy_mode()
        self.assertEqual(bar.name, "")
        with patch("src.ui.main_window.RsyncWorker.start") as start:
            bar.load(bar._combo.findData("docs"))
            start.assert_not_called()
        self.assertTrue(w._snapshot().delete)
        self.assertTrue(w._snapshot().compress)
        self.run_job(False)
        job, = w._storage.get_job_history()
        self.assertEqual(job.profile, "docs")
        self.assertFalse(bar.store.running("docs"))

    def test_profile_busy_or_modified(self):
        w = self.window
        bar = w._profiles
        bar.store.save("docs", w._snapshot())
        bar.refresh()
        bar.load(1)
        with patch("src.ui.main_window.RsyncWorker.start") as start:
            with bar.store.acquire("docs"):
                w._run_rsync()
                self.assertIn("already running", w._progress._log.toPlainText())
            bar.store.remove("docs")
            w._run_rsync()
            start.assert_not_called()
        self.assertFalse(bar.store.running("docs"))
