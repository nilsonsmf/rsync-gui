from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ..core.protection import available, operation, restore, verify
from ..core.process import ProcessRunner
from ..core.vault import DAYS
from .background import background
from .progress_panel import format_bytes


class Versions(QWidget):
    changed = pyqtSignal(str)

    def __init__(self, profiles):
        super().__init__()
        self.store = profiles
        self.profiles = {}
        self.pending_profile = ""
        self.busy = False
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        title = QLabel("Protection and versions")
        title.setObjectName("brand")
        body.addWidget(title)
        form = QHBoxLayout()
        self.profile = QComboBox()
        self.profile.setAccessibleName("Saved profile")
        self.profile.currentIndexChanged.connect(self.select)
        form.addWidget(self.profile, 1)
        self.check = QPushButton("Check destination")
        self.check.clicked.connect(self.diagnose)
        form.addWidget(self.check)
        self.days = QComboBox()
        self.days.setAccessibleName("Retention")
        for days in DAYS:
            self.days.addItem(f"Keep {days} days" if days else "Marker only", days)
        form.addWidget(self.days)
        self.save = QPushButton("Apply protection")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.apply)
        form.addWidget(self.save)
        body.addLayout(form)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        body.addWidget(self.info)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter archived files by path")
        self.filter.textChanged.connect(self.search)
        body.addWidget(self.filter)
        row = QHBoxLayout()
        self.versions = QListWidget()
        self.versions.setAccessibleName("Version date, file count and total size")
        self.versions.currentRowChanged.connect(self.browse)
        self.files = QListWidget()
        self.files.setAccessibleName("Files in the selected version")
        self.files.currentRowChanged.connect(self.buttons)
        row.addWidget(self.versions, 1)
        row.addWidget(self.files, 2)
        body.addLayout(row, 1)
        actions = QHBoxLayout()
        self.reload = QPushButton("Load versions")
        self.reload.clicked.connect(self.load)
        actions.addWidget(self.reload)
        actions.addStretch()
        self.recover = QPushButton("Restore a copy…")
        self.recover.clicked.connect(self.recover_file)
        actions.addWidget(self.recover)
        body.addLayout(actions)
        note = QLabel("Versions contain previous copies of changed and deleted files. "
                      "Restore to a new file outside the sync folders.")
        note.setObjectName("caption")
        note.setWordWrap(True)
        body.addWidget(note)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.busy:
            self.refresh()

    def after_sync(self, name):
        self.pending_profile = name
        if self.isVisible() and not self.busy:
            self.refresh()

    def refresh(self):
        previous = self.pending_profile or self.profile.currentText()
        self.pending_profile = ""
        self.profile.blockSignals(True)
        self.profile.clear()
        error = ""
        try:
            self.profiles = self.store.all()
            self.profile.addItems(sorted(self.profiles))
            if previous in self.profiles:
                self.profile.setCurrentText(previous)
        except (OSError, ValueError) as exc:
            self.profiles = {}
            error = str(exc)
        self.profile.blockSignals(False)
        self.select()
        if error:
            self.info.setText(error)

    @property
    def cfg(self):
        return self.profiles.get(self.profile.currentText())

    def select(self, index=None, *, auto=True):
        self.versions.clear()
        self.files.clear()
        self.filter.clear()
        cfg = self.cfg
        self.days.setCurrentIndex(0)
        if cfg:
            self.days.setCurrentIndex(self.days.findData(cfg.retention))
            state = "Protected" if cfg.marker else "No marker"
            self.info.setText(f"{state}  ·  {cfg.destination}")
        else:
            self.info.setText("Save a profile in Sync to get started.")
        self.buttons()
        if auto and cfg and cfg.retention and self.isVisible():
            self.load()

    def buttons(self):
        enabled = bool(self.cfg and not self.busy)
        self.profile.setEnabled(not self.busy)
        for widget in (self.check, self.days, self.save, self.versions, self.files):
            widget.setEnabled(enabled)
        self.reload.setEnabled(bool(enabled and self.cfg.marker))
        item = self.files.currentItem()
        self.recover.setEnabled(bool(enabled and item and not item.isHidden()))

    def start(self, task, done):
        self.busy = True
        self.buttons()
        self.info.setText("Working…")
        self.done = done
        background(task, self.finish)

    def finish(self, result, error):
        self.busy = False
        if error:
            self.info.setText(error)
        else:
            self.done(result)
        self.buttons()
        if self.pending_profile and self.isVisible() and not self.busy:
            self.refresh()

    def diagnose(self):
        cfg = self.cfg

        def check():
            validated = cfg.validated()
            verify(validated)
            return available(validated, ProcessRunner().run)

        self.start(check, lambda n: self.info.setText(
            f"Destination reachable · {n / 2**30:.2f} GiB available · {cfg.destination}"))

    def apply(self):
        name, cfg = self.profile.currentText(), self.cfg
        days = self.days.currentData()
        box = QMessageBox(self)
        box.setWindowTitle("Verify both mounts")
        box.setTextFormat(Qt.TextFormat.PlainText)
        mode = (f"Archive replaced and deleted files for {days} days. After successful syncs, "
                "older managed versions will be removed." if days else
                "Check the marker only. Existing versions will be kept.")
        box.setText(f"Bind {name} to the current folders?\n\n{cfg.source}\n→ {cfg.destination}\n\n"
                    f"Create or verify the destination marker. {mode} Save existing schedules again.")
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.Cancel)
        box.setDefaultButton(buttons.Cancel)
        if box.exec() == buttons.Yes:
            self.start(lambda: self.store.protect(name, cfg, days), self.saved)

    def saved(self, cfg):
        self.profiles[self.profile.currentText()] = cfg
        self.select(auto=False)
        self.changed.emit(self.profile.currentText())
        self.info.setText("Protection saved. Review and save any existing schedule again.")

    def load(self):
        self.versions.clear()
        self.files.clear()
        cfg = self.cfg
        self.start(lambda: operation(cfg, "summary"), self.dates)

    def dates(self, rows):
        self.keys = [row[0] for row in rows]
        for key, count, size in rows:
            stamp = datetime.fromtimestamp(int(key.split("-")[0]))
            details = "Totals unavailable"
            if count is not None:
                unit = "file" if count == 1 else "files"
                details = f"{count:,} {unit}  ·  {format_bytes(size)}"
            self.versions.addItem(f"{stamp:%Y-%m-%d  %H:%M:%S}  ·  {details}")
        self.info.setText("Select a version to browse files." if rows else "No archived files yet.")

    def browse(self, index):
        self.files.clear()
        if index >= 0:
            cfg, key = self.cfg, self.keys[index]
            self.start(lambda: operation(cfg, "files", key=key), self.show_files)

    def show_files(self, files):
        self.files.addItems(files)
        self.info.setText(f"{len(files)} regular files in this version.")
        self.search(self.filter.text())

    def search(self, text):
        for i in range(self.files.count()):
            item = self.files.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())
        self.buttons()

    def recover_file(self):
        path = self.files.currentItem().text()
        cfg, key = self.cfg, self.keys[self.versions.currentRow()]
        output, _ = QFileDialog.getSaveFileName(self, "Restore as a new file", Path(path).name)
        if output:
            self.start(lambda: restore(cfg, key, path, output),
                       lambda _: self.info.setText(f"Restored to {output}"))
