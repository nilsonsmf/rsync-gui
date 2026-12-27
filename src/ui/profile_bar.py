from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QWidget,
)

from ..core.config import RsyncConfig


class ProfileBar(QWidget):
    loaded = pyqtSignal(object)

    def __init__(self, store, snapshot):
        super().__init__()
        self.store = store
        self.snapshot = snapshot
        self._saved = None
        self._combo = QComboBox()
        self._combo.setAccessibleName("Saved profile")
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._combo.activated.connect(self.load)
        self._reload = QPushButton("Refresh")
        self._reload.setToolTip("Refresh profiles saved from the command line")
        self._reload.clicked.connect(lambda: self.refresh(self.name))
        self._save = QPushButton("Save profile…")
        self._save.clicked.connect(self.save)
        self._remove = QPushButton("Remove")
        self._remove.clicked.connect(self.remove)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Profile"))
        layout.addWidget(self._combo, 1)
        layout.addWidget(self._reload)
        layout.addWidget(self._save)
        layout.addWidget(self._remove)
        self.refresh()

    @property
    def name(self):
        return self._combo.currentData() or ""

    def refresh(self, selected=""):
        self._combo.setToolTip("")
        self._combo.clear()
        self._combo.addItem("Custom settings", "")
        try:
            for name in self.store.all():
                self._combo.addItem(name, name)
        except (OSError, ValueError) as exc:
            self._combo.setToolTip(str(exc))
        self._combo.setCurrentIndex(max(0, self._combo.findData(selected)))
        self._remove.setEnabled(bool(self.name))

    def sync_selection(self):
        if self.name and self._saved != self.snapshot():
            self._combo.setCurrentIndex(0)
        self._remove.setEnabled(bool(self.name))

    def load(self, index):
        name = self._combo.itemData(index)
        try:
            config = self.store.get(name) if name else RsyncConfig()
        except (OSError, ValueError) as exc:
            self.refresh()
            QMessageBox.warning(self, "Cannot load profile", str(exc))
            return
        self._combo.setCurrentIndex(0)
        self.loaded.emit(config)
        self._saved = config
        self.refresh(name)

    def save(self):
        name, accepted = QInputDialog.getText(self, "Save profile", "Profile name", text=self.name)
        if not accepted:
            return
        name = name.strip()
        cfg = self.snapshot()
        try:
            try:
                self.store.save(name, cfg)
            except FileExistsError:
                if not self._confirm(f"Replace the settings for {name}?"):
                    return
                self.store.save(name, cfg, overwrite=True)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Cannot save profile", str(exc))
            return
        self._saved = cfg
        self.refresh(name)

    def remove(self):
        if not self.name or not self._confirm(f"Remove profile {self.name}? Files and history will be kept."):
            return
        try:
            self.store.remove(self.name)
            self.loaded.emit(RsyncConfig())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot remove profile", str(exc))
        self.refresh()

    def _confirm(self, text):
        buttons = QMessageBox.StandardButton
        return QMessageBox.question(self, "Profiles", text, buttons.Yes | buttons.No,
                                    buttons.No) == buttons.Yes
