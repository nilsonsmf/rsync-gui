from PyQt6.QtWidgets import QWidget, QHBoxLayout, QComboBox, QFileDialog, QPushButton
from PyQt6.QtCore import pyqtSignal

from .icons import icon
from ..core.storage import DESTINATION_LIMIT, Storage


class DestinationSelector(QWidget):
    path_changed = pyqtSignal(str)

    def __init__(self, storage: Storage, parent=None):
        super().__init__(parent)
        self._storage = storage
        self._combo = QComboBox()
        self._combo.setEditable(True)
        self._combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._combo.setAccessibleName("Destino")
        self._combo.lineEdit().setPlaceholderText("Pasta local ou usuário@servidor:/pasta")
        self._combo.lineEdit().setClearButtonEnabled(True)
        self._combo.currentTextChanged.connect(self.path_changed.emit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._combo, 1)
        self._browse_btn = QPushButton(icon("folder"), " Procurar")
        self._browse_btn.setAccessibleName("Procurar pasta de destino")
        self._browse_btn.clicked.connect(self._browse)
        layout.addWidget(self._browse_btn)

        self._load()
        self._combo.setCurrentIndex(-1)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Selecionar pasta de destino")
        if path:
            self.path = path

    def _load(self) -> None:
        for dest in self._storage.get_recent_destinations():
            self._combo.addItem(dest)

    def add_destination(self, dest: str) -> None:
        if not dest:
            return
        idx = self._combo.findText(dest)
        if idx >= 0:
            self._combo.removeItem(idx)
        self._combo.insertItem(0, dest)
        self._combo.setCurrentIndex(0)
        while self._combo.count() > DESTINATION_LIMIT:
            self._combo.removeItem(self._combo.count() - 1)

    @property
    def path(self) -> str:
        return self._combo.currentText()

    @path.setter
    def path(self, value: str) -> None:
        self._combo.setCurrentText(value)
