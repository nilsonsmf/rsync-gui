from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .background import background


class Overview(QWidget):
    navigate = pyqtSignal(int)

    def __init__(self, schedules):
        super().__init__()
        self.backend = schedules
        self.busy = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        top = QHBoxLayout()
        heading = QLabel("Sync overview")
        heading.setObjectName("brand")
        top.addWidget(heading)
        top.addStretch()
        for title, index in (("View history", 1), ("Schedules", 2), ("New sync", 0)):
            button = QPushButton(title)
            if index == 0:
                button.setObjectName("primary")
            button.clicked.connect(lambda _, page=index: self.navigate.emit(page))
            top.addWidget(button)
        layout.addLayout(top)
        cards = QHBoxLayout()
        self.counts = []
        for title, color in (("Running now", "#9ac6ff"), ("Completed", "#76e6c7"),
                             ("Failed or partial", "#ffa995"), ("Blocked", "#ffcf87")):
            frame = QFrame()
            frame.setObjectName("panel")
            box = QVBoxLayout(frame)
            box.setContentsMargins(18, 14, 18, 14)
            label = QLabel(title)
            label.setObjectName("caption")
            box.addWidget(label)
            count = QLabel("—")
            count.setStyleSheet(f"color: {color}; font-size: 27px; font-weight: bold")
            box.addWidget(count)
            self.counts.append(count)
            cards.addWidget(frame, 1)
        layout.addLayout(cards)
        self.info = QLabel()
        self.info.setObjectName("caption")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Profile", "Latest sync", "Last success", "Timer", "Next run"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(5000)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        background(self._read, self._display)

    def _read(self):
        history = self.backend.history
        warning = ""
        try:
            rows = self.backend.rows()
        except OSError as exc:
            warning = f"Timer information unavailable. {exc}"
            rows = [dict(profile=n, running=self.backend.profiles.running(n),
                         state="Unknown", next_run="") for n in self.backend.profiles.all()]
        latest = history.latest([row["profile"] for row in rows])
        counts = history.recent_outcomes()
        return rows, latest, counts, warning

    def _display(self, result, error):
        self.busy = False
        if error:
            self.info.setText(error)
            self.table.setRowCount(0)
            for label in self.counts:
                label.setText("—")
            return
        rows, latest, counts, warning = result
        values = (sum(r["running"] for r in rows), counts.get("Completed", 0),
                  counts.get("Failed", 0) + counts.get("Partial", 0), counts.get("Blocked", 0))
        for label, value in zip(self.counts, values):
            label.setText(str(value))
        self.info.setText(warning or ("Running profiles now · Results from the last 100 syncs · Refreshes every 5 seconds"
                                      if rows else "Choose New sync and save a profile to monitor it here."))
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            name = row["profile"]
            _, job, success = latest[name]
            status = "Running" if row["running"] else job.status if job else "—"
            for j, text in enumerate((name, status, success.timestamp.replace("T", " ") if success else "—",
                                      row["state"], row["next_run"] or "—")):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if j == 1:
                    item.setForeground(QColor({"Completed": "#76e6c7", "Failed": "#ffa995",
                                               "Partial": "#ffcf87", "Blocked": "#ffcf87",
                                               "Running": "#9ac6ff"}.get(text, "#bcc8d7")))
                self.table.setItem(i, j, item)
