from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTime, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QTimeEdit, QVBoxLayout, QWidget,
)

from ..core.schedules import DAYS, Schedules, fingerprint


class Result(QObject):
    finished = pyqtSignal(object, str)


class Refresh(QRunnable):
    def __init__(self, schedules, args):
        super().__init__()
        self.result = Result()
        self.schedules = schedules
        self.args = args

    def run(self):
        try:
            if self.args:
                self.schedules.change(*self.args)
            rows = self.schedules.rows()
        except Exception as exc:
            self.result.finished.emit(None, str(exc))
        else:
            self.result.finished.emit(rows, "")


class SchedulePanel(QWidget):
    def __init__(self, profiles, history):
        super().__init__()
        self.backend = Schedules(profiles, history)
        self._busy = False
        self._rows = []
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        header = QHBoxLayout()
        heading = QLabel("Scheduled copies")
        heading.setObjectName("brand")
        header.addWidget(heading)
        header.addStretch()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        layout.addLayout(header)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.info)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Profile", "Timer", "Local time", "Next run", "Last scheduled copy", "Result"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._selection)
        layout.addWidget(self.table)
        form = QHBoxLayout()
        self.days = QComboBox()
        for day in DAYS:
            self.days.addItem(day.capitalize(), day)
        form.addWidget(self.days)
        self.time = QTimeEdit(QTime(2, 0))
        self.time.setDisplayFormat("HH:mm")
        self.time.setMinimumWidth(92)
        form.addWidget(self.time)
        self.save = QPushButton("Save schedule")
        self.save.setObjectName("primary")
        self.save.clicked.connect(lambda: self._change("set"))
        form.addWidget(self.save)
        form.addStretch()
        self.pause = QPushButton("Pause")
        self.pause.clicked.connect(lambda: self._change("resume" if self.pause.text() == "Resume" else "pause"))
        self.remove = QPushButton("Remove schedule")
        self.remove.clicked.connect(lambda: self._change("remove"))
        form.addWidget(self.pause)
        form.addWidget(self.remove)
        layout.addLayout(form)
        note = QLabel("Uses your systemd user session. Closing this window keeps timers active. "
                      "Missed runs are not replayed at login.")
        note.setObjectName("caption")
        note.setWordWrap(True)
        layout.addWidget(note)
        self._buttons()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self._timer.start(10000)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self):
        self._start(())

    def _start(self, args):
        if self._busy:
            return
        self._busy = True
        self._buttons()
        if args:
            self.info.setText("Updating schedule…")
        task = Refresh(self.backend, args)
        task.result.finished.connect(self._display)
        QThreadPool.globalInstance().start(task)

    def _selected(self):
        index = self.table.currentRow()
        if self.table.selectedItems() and 0 <= index < len(self._rows):
            return self._rows[index]
        return {}

    def _buttons(self):
        state = self._selected().get("state")
        editable = bool(state and state not in ("Mirror", "Profile missing") and not self._busy)
        self.save.setEnabled(editable)
        self.pause.setText("Resume" if state == "Paused" else "Pause")
        self.pause.setEnabled(not self._busy and state in ("Paused", "Active"))
        self.remove.setEnabled(bool(not self._busy and state and state not in ("Not scheduled", "Mirror")))

    def _selection(self):
        calendar = self._selected().get("calendar", "")
        if calendar:
            prefix, _, at = calendar.rpartition(" ")
            day = next((d for d, value in DAYS.items() if value.strip() == prefix), "daily")
            self.days.setCurrentIndex(self.days.findData(day))
            self.time.setTime(QTime.fromString(at, "HH:mm"))
        self._buttons()

    def _display(self, rows, error):
        self._busy = False
        if error:
            self._rows = []
            self.table.setRowCount(0)
            self.info.setText(error)
            self._buttons()
            return
        self.info.setText("Select a copy profile to schedule it. Times use the system clock."
                          if rows else "Save a copy profile on the Sync tab to get started.")
        selected = self._selected().get("profile")
        old = self._selected().get("calendar")
        self.table.blockSignals(True)
        self._rows = rows
        self.table.setRowCount(len(rows))
        self.table.clearSelection()
        for i, row in enumerate(rows):
            values = [row[k] for k in ("profile", "state", "calendar", "next_run",
                                       "last_finished", "last_status")]
            values[4] = values[4].replace("T", " ")
            if row.get("service_failed") and values[5] not in ("Failed", "Partial", "Cancelled"):
                values[5] = "Service failed"
                values[4] = ""
            if row["running"]:
                values[5] = "Running"
            for j, value in enumerate(values):
                item = QTableWidgetItem(value or "—")
                item.setToolTip(item.text())
                if j in (1, 5):
                    if value in ("Completed", "Active", "Running"):
                        item.setForeground(QColor("#76e6c7"))
                    elif value in ("Failed", "Partial", "Service failed", "Check timer", "Profile changed", "Profile missing"):
                        item.setForeground(QColor("#ffa995"))
                self.table.setItem(i, j, item)
            if row["profile"] == selected:
                self.table.selectRow(i)
        self.table.blockSignals(False)
        if old != self._selected().get("calendar"):
            self._selection()
        self._buttons()

    def _change(self, action):
        row = self._selected()
        if not row or self._busy:
            return
        name = row["profile"]
        day = self.days.currentData()
        at = self.time.time().toString("HH:mm")
        expected = None
        if action in ("set", "resume"):
            try:
                cfg = self.backend.profiles.get(name)
            except (OSError, ValueError) as exc:
                self.info.setText(str(exc))
                return
            expected = fingerprint(cfg)
            when = f"{day} {at}" if action == "set" else row["calendar"]
            message = (f"Enable automatic copies for {name} ({when})?\n\n"
                       f"{cfg.source}\n→ {cfg.destination}\n\nExisting files may be overwritten.")
        else:
            message = f"{action.capitalize()} the schedule for {name}? A running copy will continue."
        box = QMessageBox(self)
        box.setWindowTitle("Schedules")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        box.setDefaultButton(buttons.Cancel)
        self._timer.stop()
        accepted = box.exec() == buttons.Yes
        if self.isVisible():
            self._timer.start()
        if accepted:
            self._start((action, name, day, at, expected))
