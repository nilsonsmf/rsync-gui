from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTime, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QTimeEdit, QSpinBox, QVBoxLayout, QWidget,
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
            if self.args and self.args[0] == "run":
                self.schedules.run_now(self.args[1], self.args[4])
            elif self.args:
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
        heading = QLabel("Scheduled syncs")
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
            ["Profile", "Timer", "Local time", "Next run", "Last scheduled sync", "Result"])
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
        self.limits = QWidget()
        controls = QHBoxLayout(self.limits)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(QLabel("Mirror · block if deletions exceed"))
        self.maximum = QSpinBox()
        self.maximum.setRange(0, 1000)
        self.maximum.setValue(50)
        self.maximum.setAccessibleName("Maximum deletions")
        controls.addWidget(self.maximum)
        controls.addWidget(QLabel("items or"))
        self.percent = QSpinBox()
        self.percent.setRange(0, 100)
        self.percent.setValue(10)
        self.percent.setSuffix("%")
        self.percent.setAccessibleName("Maximum deletion percentage")
        controls.addWidget(self.percent)
        controls.addWidget(QLabel("of destination files, whichever is lower."))
        controls.addStretch()
        layout.addWidget(self.limits)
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
        self.now = QPushButton("Run now")
        self.now.clicked.connect(lambda: self._change("run"))
        form.addWidget(self.now)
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
        self.limits.setVisible(bool(self._selected().get("mirror")))
        editable = bool(state and state != "Profile missing" and not self._busy)
        reason = ("Updating schedules…" if self._busy else "Select a profile first." if not state
                  else "Restore the missing profile first." if state == "Profile missing" else "")
        self.save.setToolTip(reason)
        self.pause.setToolTip(reason or ("" if state in ("Active", "Paused") else "Save a valid schedule first."))
        self.remove.setToolTip("Save a schedule first." if state == "Not scheduled" else
                               "Select a schedule first." if not state else "")
        self.save.setEnabled(editable)
        self.now.setEnabled(not self._busy and state in ("Active", "Paused") and not self._selected().get("running"))
        self.now.setToolTip("Start the saved service once without changing its timer.")
        self.pause.setText("Resume" if state == "Paused" else "Pause")
        self.pause.setEnabled(not self._busy and state in ("Paused", "Active"))
        self.remove.setEnabled(bool(not self._busy and state and state != "Not scheduled"))

    def _selection(self):
        self.maximum.setValue(self._selected().get("maximum", 50))
        self.percent.setValue(self._selected().get("percent", 10))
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
        self.info.setText("Select a profile. Mirror schedules can delete files. Times use the system clock."
                          if rows else "Save a profile on the Sync tab to get started.")
        previous = self._selected()
        selected = previous.get("profile")
        old = self._selected().get("calendar")
        self.table.blockSignals(True)
        self._rows = rows
        self.table.setRowCount(len(rows))
        self.table.clearSelection()
        for i, row in enumerate(rows):
            values = [row[k] for k in ("profile", "state", "calendar", "next_run",
                                       "last_finished", "last_status")]
            if row.get("mirror"):
                values[1] = "Mirror · " + values[1]
            values[4] = values[4].replace("T", " ")
            if row.get("service_failed") and values[5] not in ("Failed", "Partial", "Cancelled", "Blocked"):
                values[5] = "Service failed"
                values[4] = ""
            if row["running"]:
                values[5] = "Running"
            for j, value in enumerate(values):
                item = QTableWidgetItem(value or "—")
                item.setToolTip(item.text())
                if j in (1, 5):
                    value = row["state"] if j == 1 else value
                    if value in ("Completed", "Active", "Running"):
                        item.setForeground(QColor("#76e6c7"))
                    elif value in ("Blocked", "Failed", "Partial", "Service failed", "Check timer", "Profile changed", "Profile missing"):
                        item.setForeground(QColor("#ffa995"))
                self.table.setItem(i, j, item)
            if row["profile"] == selected:
                self.table.selectRow(i)
        self.table.blockSignals(False)
        current = self._selected()
        if (old != current.get("calendar") or
                any(previous.get(k) != current.get(k) for k in ("maximum", "percent", "mirror"))):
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
        mirror = False
        maximum, percent = self.maximum.value(), self.percent.value()
        if action in ("set", "resume", "run"):
            try:
                cfg = self.backend.profiles.get(name)
            except (OSError, ValueError) as exc:
                self.info.setText(str(exc))
                return
            if cfg.delete != row.get("mirror", False):
                self.info.setText("Profile changed. Refresh and review the schedule.")
                return
            mirror = cfg.delete
            expected = fingerprint(cfg)
            when = f"{day} {at}" if action == "set" else row["calendar"]
            message = (f"Enable automatic copies for {name} ({when})?\n\n"
                       f"{cfg.source}\n→ {cfg.destination}\n\nExisting files may be overwritten.")
            if mirror:
                if action in ("resume", "run"):
                    maximum, percent = row["maximum"], row["percent"]
                message = (f"Allow unattended mirror deletions for {name} ({when})?\n\n"
                           f"{cfg.source}\n→ {cfg.destination}\n\n"
                           f"Each run may overwrite files and delete up to {maximum} items or "
                           f"{percent}% of destination files, whichever is lower. "
                           "Check both mounts. Changes cannot be undone.")
            if action == "run":
                message = (f"Run the saved schedule for {name} now?\n\n"
                           f"{cfg.source}\n→ {cfg.destination}\n\nFiles may be overwritten."
                           + (f" Up to {maximum} items or {percent}% may be deleted." if mirror else ""))
        else:
            message = f"{action.capitalize()} the schedule for {name}? A running copy will continue."
        box = QMessageBox(self)
        box.setWindowTitle("Schedules")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        if mirror:
            box.setIcon(QMessageBox.Icon.Warning)
            box.button(buttons.Yes).setText("Run mirror now" if action == "run" else "Allow scheduled deletions")
        box.setDefaultButton(buttons.Cancel)
        self._timer.stop()
        accepted = box.exec() == buttons.Yes
        if self.isVisible():
            self._timer.start()
        if accepted:
            self._start((action, name, day, at, expected, mirror, maximum, percent))
