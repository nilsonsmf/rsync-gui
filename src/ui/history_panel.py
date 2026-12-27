from PyQt6.QtWidgets import (
    QComboBox, QCheckBox, QWidget, QLineEdit, QPushButton, QHBoxLayout, QLabel,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from PyQt6.QtCore import pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor
from ..core.storage import HISTORY_LIMIT, Storage, JobRecord


STATUS = {"Completed": "Completed", "Cancelled": "Cancelled", "Failed": "Failed",
          "Simulated": "Dry run", "Partial": "Partial"}


class HistoryPanel(QWidget):
    reuse = pyqtSignal(str, str)

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self._storage = storage

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        toolbar = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.setPlaceholderText("Search by profile, folder, date or status")
        toolbar.addWidget(self._search, 1)
        self._origin = QComboBox()
        self._origin.setAccessibleName("Job origin")
        for label, value in (("All origins", None), ("Scheduled", "scheduled"),
                             ("Desktop", "gui"), ("CLI", "cli"), ("Legacy", "legacy")):
            self._origin.addItem(label, value)
        toolbar.addWidget(self._origin)
        self._issues = QCheckBox("Issues only")
        self._issues.setToolTip("Blocked, failed, partial and cancelled jobs")
        toolbar.addWidget(self._issues)
        self._origin.currentIndexChanged.connect(self.refresh)
        self._issues.toggled.connect(self.refresh)
        self._reuse = QPushButton("Reuse folders")
        self._reuse.setEnabled(False)
        self._reuse.clicked.connect(self._restore)
        toolbar.addWidget(self._reuse)
        layout.addLayout(toolbar)
        self._info = QLabel()
        self._info.setObjectName("caption")
        layout.addWidget(self._info)
        self._table = QTableWidget(0, 8)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setDefaultSectionSize(36)
        self._search.textChanged.connect(self._filter)
        self._table.itemSelectionChanged.connect(self._selection_changed)
        self._table.setHorizontalHeaderLabels(
            ["Date and time", "Source", "Destination", "Traffic", "Duration", "Status", "Profile", "Origin"]
        )
        self._table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)

        h = self._table.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        h.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._table)
        self._unsaved = []
        self._snapshot = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start(5000)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self):
        origin = self._origin.currentData()
        issues = self._issues.isChecked()
        jobs = [j for j in self._unsaved if (not origin or j.origin == origin)
                and (not issues or j.status in ("Failed", "Partial", "Cancelled", "Blocked"))]
        jobs.extend(self._storage.get_job_history(origin=origin, issues=issues))
        snapshot = (jobs[:HISTORY_LIMIT], self._storage.warning)
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self._table.clearSelection()
        self._table.setRowCount(0)
        for job in snapshot[0]:
            self._add_row(job)
        self._filter()

    def _selection_changed(self):
        row = self._table.currentRow()
        self._reuse.setEnabled(bool(self._table.selectedItems()) and row >= 0
                               and not self._table.isRowHidden(row)
                               and self._table.item(row, 1).text().startswith("/")
                               and not self._table.item(row, 2).text().startswith("("))

    def _restore(self):
        row = self._table.currentRow()
        if row >= 0 and self._reuse.isEnabled():
            self.reuse.emit(self._table.item(row, 1).text(), self._table.item(row, 2).text())

    def _filter(self):
        text = self._search.text().casefold()
        count = 0
        for row in range(self._table.rowCount()):
            visible = any(text in self._table.item(row, col).text().casefold()
                          for col in (0, 1, 2, 5, 6))
            self._table.setRowHidden(row, not visible)
            count += int(visible)
        noun = "job" if count == 1 else "jobs"
        self._info.setText(f"{count} {noun}  ·  Reuse folders to start with the same paths and default settings."
                           if count else ("No matching jobs." if text else "No jobs yet."))
        if self._storage.warning:
            self._info.setText(self._storage.warning)
        self._selection_changed()

    def add_job(self, job: JobRecord, *, saved=True) -> None:
        if not saved:
            self._unsaved = [job, *self._unsaved][:HISTORY_LIMIT]
        self.refresh()

    def _add_row(self, job: JobRecord) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._set_row(row, job)

    def _set_row(self, row: int, job: JobRecord) -> None:
        self._table.setItem(row, 0, QTableWidgetItem(job.timestamp.replace("T", " ")))
        self._table.setItem(row, 1, QTableWidgetItem(job.source))
        self._table.setItem(row, 2, QTableWidgetItem(job.destination))
        self._table.setItem(row, 6, QTableWidgetItem(job.profile or "—"))
        label = {"gui": "Desktop", "cli": "CLI"}.get(job.origin, job.origin.title())
        self._table.setItem(row, 7, QTableWidgetItem(label))
        traffic = "—"
        if job.bytes_sent is not None and job.bytes_received is not None:
            traffic = self._format_size(job.bytes_sent + job.bytes_received)
        self._table.setItem(row, 3, QTableWidgetItem(traffic))
        label = STATUS.get(job.status, job.status)
        if "dry_run" in job.options.split() and job.status != "Simulated":
            label = f"Dry run · {label}"
        if job.exit_code not in (None, 0):
            label += f" ({job.exit_code})"
        status = QTableWidgetItem(label)
        if "archive=created" in job.options.split():
            status.setToolTip("Previous files saved in Versions")
        elif "archive=empty" in job.options.split():
            status.setToolTip("Versioning enabled. No previous files archived.")
        elif "archive=unknown" in job.options.split():
            status.setToolTip("Could not verify version. Check Versions.")
        if job.status == "Blocked":
            status.setToolTip(job.options.partition("blocked=")[2])
        colors = {"Blocked": "#ffcf87", "Completed": "#76e6c7", "Failed": "#ffa995", "Simulated": "#99c6ff",
                  "Partial": "#ffcf87"}
        status.setForeground(QColor(colors.get(job.status, "#becbdd")))
        self._table.setItem(row, 5, status)
        self._table.setItem(row, 4, QTableWidgetItem(self._format_time(job.elapsed_seconds)))

    @staticmethod
    def _format_size(b: int) -> str:
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if b < 1024:
                return f"{b:.1f}{unit}"
            b /= 1024
        return f"{b:.1f}PiB"

    @staticmethod
    def _format_time(s: int) -> str:
        if s < 60:
            return f"{s}s"
        m, s = divmod(s, 60)
        return f"{m}m{s}s" if m < 60 else f"{m // 60}h{m % 60}m"
