from dataclasses import replace

from PyQt6.QtCore import Qt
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
from ..core.preview import Preview
from ..core.rsync_worker import RsyncWorker
from ..core.config import RsyncConfig
from ..core.storage import Storage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Rsync GUI 0.2.0-dev")
        self.setMinimumSize(780, 620)

        self._storage = Storage()
        self._worker: RsyncWorker | None = None
        self._last_config: RsyncConfig | None = None
        self._cancelled = False
        self._setup_ui()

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
        self._last_config = replace(
            self._options.to_config(), source=self._source.path,
            destination=self._dest.path,
        )
        self._progress.clear()
        self._start()

    def _start(self, approved=None) -> None:
        self._cancelled = False
        cfg = self._last_config
        checking = cfg.delete and not cfg.dry_run
        self._progress.set_status("Checking and syncing..." if approved else (
            "Checking deletions..." if checking else "Running..."
        ))
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._worker = RsyncWorker(cfg, approved)
        self._worker.progress_updated.connect(self._progress.set_progress)
        self._worker.output_line.connect(self._progress.append_log)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _stop_rsync(self) -> None:
        if self._worker:
            self._cancelled = True
            self._stop_btn.setEnabled(False)
            self._progress.set_status("Stopping...")
            self._worker.stop()

    def closeEvent(self, event) -> None:
        if self._worker:
            event.ignore()
            self._progress.append_log("Stop the current job before closing.")
            return
        super().closeEvent(event)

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
        worker.deleteLater()
        self._stop_btn.setEnabled(False)
        result = worker.result
        if not self._cancelled and isinstance(result, Preview) and self._confirm(result):
            self._start(result)
            return

        self._worker = None
        for widget in (self._source, self._dest, self._options, self._run_btn):
            widget.setEnabled(True)
        if self._cancelled or isinstance(result, Preview):
            self._progress.set_status("Cancelled")
        elif result is None:
            self._progress.set_status("Failed")
            self._progress.append_log(f"ERROR: {worker.error}")
        elif result.return_code:
            self._progress.set_status(f"Failed (exit {result.return_code})")
        elif self._last_config.dry_run:
            self._progress.set_status("Simulation complete. No files copied.")
        else:
            self._progress.set_status("Completed")
            cfg = self._last_config
            record = self._storage.make_record(
                source=cfg.source, destination=cfg.destination, options=result.options,
                bytes_sent=result.bytes_sent, bytes_received=result.bytes_received,
                elapsed_seconds=int(result.elapsed_seconds), status="Completed",
            )
            try:
                self._storage.add_job(record)
                self._history.add_job(record)
                self._dest.add_destination(cfg.destination)
            except OSError as exc:
                self._progress.append_log(f"Could not save history: {exc}")
