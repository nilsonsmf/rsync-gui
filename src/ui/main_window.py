import time
from dataclasses import replace

import yaml

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QMessageBox,
)

from .directory_selector import DirectorySelector
from .destination_selector import DestinationSelector
from .options_panel import OptionsPanel
from .progress_panel import ProgressPanel
from .history_panel import HistoryPanel
from ..core.job import JobState, exit_message
from ..core.preview import Preview
from ..core.rsync_worker import RsyncWorker
from ..core.config import REMOTE, RsyncConfig
from ..core.storage import Storage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Rsync GUI 0.5.0")
        self.setMinimumSize(780, 620)

        self._storage = Storage()
        self._worker: RsyncWorker | None = None
        self._last_config: RsyncConfig | None = None
        self._stopping = False
        self._closing = False
        self._close_prompt = None
        self._setup_ui()
        if self._storage.warning:
            self._progress.append_log(self._storage.warning)

    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        layout.addWidget(QLabel("Source (contents of local directory):"))
        self._source = DirectorySelector(
            placeholder="/path/to/local/directory"
        )
        layout.addWidget(self._source)

        layout.addWidget(QLabel("Destination:"))
        self._dest = DestinationSelector(self._storage)
        layout.addWidget(self._dest)

        self._options = OptionsPanel()
        layout.addWidget(self._options)

        btn_row = QHBoxLayout()
        self._run_btn = QPushButton("Run Rsync")
        self._run_btn.clicked.connect(self._run_rsync)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.clicked.connect(self._stop_rsync)
        self._stop_btn.setEnabled(False)
        btn_row.addStretch()
        btn_row.addWidget(self._run_btn)
        btn_row.addWidget(self._stop_btn)
        layout.addLayout(btn_row)

        self._progress = ProgressPanel()
        layout.addWidget(self._progress, 1)

        self._history = HistoryPanel(self._storage)
        layout.addWidget(self._history)

    def _run_rsync(self) -> None:
        if self._worker or self._closing:
            return
        self._started = time.monotonic()
        self._last_config = replace(
            self._options.to_config(), source=self._source.path,
            destination=self._dest.path,
        )
        self._progress.clear()
        self._start()

    def _start(self, approved=None) -> None:
        self._stopping = False
        cfg = self._last_config
        self._progress.set_status("Starting...")
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._worker = RsyncWorker(cfg, approved)
        self._worker.phase_changed.connect(self._phase_changed)
        self._progress.attach(self._worker.output)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _phase_changed(self, state: JobState) -> None:
        if self._stopping:
            return
        if state is JobState.PREVIEWING:
            self._progress.set_status("Checking deletions...")
            self._progress.event_log("Checking deletions...")
        else:
            label = "Simulating..." if self._last_config.dry_run else "Running..."
            self._progress.set_status(label)
            self._progress.event_log(label)
            if not self._last_config.dry_run:
                self._progress.begin_transfer()

    def _stop_rsync(self) -> None:
        if self._worker and not self._stopping:
            self._stopping = True
            self._stop_btn.setEnabled(False)
            self._progress.set_status("Stopping...")
            self._worker.stop()

    def closeEvent(self, event) -> None:
        if self._worker is None:
            super().closeEvent(event)
            return
        event.ignore()
        if self._stopping:
            self._closing = True
            return
        if self._close_prompt or not self._worker.isRunning():
            return
        buttons = QMessageBox.StandardButton
        prompt = QMessageBox(QMessageBox.Icon.Warning, "Transfer in progress",
                             "Stop and close? Changes already made will remain.",
                             buttons.Yes | buttons.Cancel, self)
        prompt.setDefaultButton(buttons.Cancel)
        self._close_prompt = prompt
        prompt.finished.connect(self._close_answer)
        prompt.open()

    def _close_answer(self, answer: int) -> None:
        self._close_prompt.deleteLater()
        self._close_prompt = None
        if answer == QMessageBox.StandardButton.Yes and self._worker:
            self._closing = True
            self._stop_rsync()

    def _confirm(self, plan: Preview) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Confirm mirror")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(
            f"Copy contents of {plan.config.source} to {plan.config.destination}?\n"
            f"Delete {len(plan.deletions)} extra entries and overwrite changed files. "
            "Check that the correct volumes are mounted. This cannot be undone."
        )
        if plan.deletions:
            box.setDetailedText("\n".join(ascii(name) for name in plan.deletions))
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        box.setDefaultButton(buttons.Cancel)
        return box.exec() == buttons.Yes

    def _on_finished(self) -> None:
        worker = self._worker
        if self._close_prompt:
            self._close_prompt.reject()
        self._progress.detach()
        worker.deleteLater()
        self._stop_btn.setEnabled(False)
        result = worker.result
        if isinstance(result, Preview) and not self._stopping and self._confirm(result):
            self._start(result)
            return

        self._worker = None
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(True)
        if self._closing:
            QTimer.singleShot(0, self.close)
        if worker.state is JobState.CANCELLED or isinstance(result, Preview):
            status = "Cancelled"
        elif result is None:
            status = "Failed"
            self._progress.append_log(f"ERROR: {worker.error}")
        elif worker.state is JobState.PARTIAL:
            status = "Partial"
        elif worker.state is JobState.FAILED:
            status = "Failed"
        elif worker.state is JobState.SIMULATED:
            status = "Simulated"
        else:
            status = "Completed"

        message = {"Simulated": "Simulation complete. No files copied.",
                   "Partial": "Partial transfer"}.get(status, status)
        if worker.exit_code:
            message += f": {exit_message(worker.exit_code)}"
        self._progress.set_status(message)
        self._progress.finish(status == "Completed")
        self._record_job(worker, status)

    def _record_job(self, worker: RsyncWorker, status: str) -> None:
        cfg = self._last_config
        flags = [name for name in ("dry_run", "delete", "compress", "partial")
                 if getattr(cfg, name)]
        destination = cfg.destination
        if not destination.startswith("/") and not REMOTE.fullmatch(destination):
            destination = "(invalid destination)"
        record = self._storage.make_record(
            source=cfg.source if cfg.source.startswith("/") else "(invalid source)",
            destination=destination, options=" ".join(flags),
            bytes_sent=getattr(worker.result, "bytes_sent", None),
            bytes_received=getattr(worker.result, "bytes_received", None),
            elapsed_seconds=int(time.monotonic() - self._started),
            status=status, exit_code=worker.exit_code,
        )
        self._history.add_job(record)
        if status == "Completed":
            self._dest.add_destination(destination)
        try:
            self._storage.add_job(record)
        except (OSError, yaml.YAMLError, ValueError, RecursionError) as exc:
            self._progress.append_log(f"Could not save history: {exc}")
        if self._storage.warning:
            self._progress.append_log(self._storage.warning)
