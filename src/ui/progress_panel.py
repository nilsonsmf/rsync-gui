import time
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from ..core.progress_parser import OutputBuffer, Progress


def format_bytes(count: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if count < 1024:
            return f"{count:.1f} {unit}" if unit != "B" else f"{count} B"
        count /= 1024
    return f"{count:.1f} EiB"


class ProgressPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._bar = QProgressBar()
        self._bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._bar.setValue(0)
        self._status = QLabel("Ready")
        self._metrics = QLabel()
        self._metrics.setTextFormat(Qt.TextFormat.PlainText)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(5000)
        self._buffer = None
        self._latest = None
        self._started = None
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._refresh)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Output · latest 5,000 lines"))
        controls.addStretch()
        copy = QPushButton("Copy log")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self._log.toPlainText()))
        controls.addWidget(copy)
        clear = QPushButton("Clear log")
        clear.clicked.connect(self._log.clear)
        controls.addWidget(clear)

        layout = QVBoxLayout(self)
        layout.addWidget(self._status)
        layout.addWidget(self._bar)
        layout.addWidget(self._metrics)
        layout.addLayout(controls)
        layout.addWidget(self._log)

    def attach(self, buffer: OutputBuffer):
        self._buffer = buffer
        self._bar.setRange(0, 0)
        self._timer.start()

    def begin_transfer(self):
        self._started = time.monotonic()
        self._refresh()

    def _refresh(self):
        if self._buffer is None:
            return
        progress, lines = self._buffer.drain()
        if lines:
            self.append_log(lines)
        if progress is not None:
            self._latest = progress
            self._sample_time = time.monotonic()
            self._bar.setRange(0, 100)
            self._bar.setValue(min(progress.percent, 99))
        if self._started is not None:
            self._show_metrics(self._latest)

    def _show_metrics(self, progress: Progress | None, final=False):
        seconds = int(time.monotonic() - self._started)
        hours, rest = divmod(seconds, 3600)
        minutes, seconds = divmod(rest, 60)
        text = f"Elapsed {hours}:{minutes:02}:{seconds:02}"
        if progress:
            text += f"    Processed {format_bytes(progress.transferred)}"
            if not final and time.monotonic() - self._sample_time < 5:
                text += f"    Speed {progress.rate}    ETA {progress.remaining or '—'}"
        self._metrics.setText(text)

    def detach(self):
        self._timer.stop()
        self._refresh()
        self._buffer = None
        self._bar.setRange(0, 100)
        if self._latest is None:
            self._bar.setValue(0)
        if self._started is not None:
            self._show_metrics(self._latest, final=True)

    def finish(self, success: bool):
        if success:
            self._bar.setValue(100)
        self.event_log(self._status.text())

    def event_log(self, text: str):
        self.append_log(f"[{datetime.now():%H:%M:%S}] {text}")

    def append_log(self, text: str) -> None:
        self._log.appendPlainText(text)

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def clear(self) -> None:
        self._latest = self._started = None
        self._bar.setValue(0)
        self._metrics.clear()
        self._status.setText("Running...")
        self._log.clear()
