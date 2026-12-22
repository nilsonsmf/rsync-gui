from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from ..core.config import RsyncConfig, extra_args
from .icons import icon


class ModeButton(QPushButton):
    def __init__(self, title, description, symbol):
        super().__init__()
        self.setObjectName("mode")
        self.setAccessibleName(title)
        self.setAccessibleDescription(description)
        self.setCheckable(True)
        self.setMinimumWidth(280)
        self.setMinimumHeight(76)
        row = QHBoxLayout(self)
        row.setContentsMargins(15, 10, 15, 10)
        row.setSpacing(12)
        image = QLabel()
        color = "#ffad92" if symbol == "mirror" else "#67e3c3"
        image.setPixmap(icon(symbol, color).pixmap(24, 24))
        row.addWidget(image)
        labels = QVBoxLayout()
        labels.setSpacing(4)
        heading = QLabel(title)
        heading.setObjectName("field")
        labels.addWidget(heading)
        hint = QLabel(description)
        hint.setObjectName("caption")
        hint.setWordWrap(True)
        labels.addWidget(hint)
        row.addLayout(labels, 1)
        radio = QLabel()
        radio.setFixedSize(16, 16)
        row.addWidget(radio)
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        def indicate(checked):
            fill = color if checked else "transparent"
            border = color if checked else "#76869b"
            radio.setStyleSheet(f"border: 2px solid {border}; background: {fill}; border-radius: 8px;")

        self.toggled.connect(indicate)
        indicate(False)


class OptionsPanel(QWidget):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self._copy = ModeButton("Copiar e atualizar", "Mantém os arquivos extras no destino.", "copy")
        self._delete = ModeButton("Espelhar", "Exclui os arquivos extras no destino.", "mirror")
        self._delete.setProperty("mirror", True)
        self._copy.setChecked(True)
        self._copy.clicked.connect(self.set_copy_mode)
        self._delete.toggled.connect(self._mode_changed)
        row.addWidget(self._copy, 1)
        row.addWidget(self._delete, 1)
        self._dialog = QDialog(self)
        self._dialog.setWindowTitle("Opções avançadas")
        self._dialog.setMinimumWidth(485)
        form = QVBoxLayout(self._dialog)
        form.setContentsMargins(22, 22, 22, 22)
        form.setSpacing(12)
        self._compress = QCheckBox("Comprimir dados durante a transferência")
        self._partial = QCheckBox("Manter arquivos parciais se a cópia for interrompida")
        self._bwlimit = QLineEdit()
        self._bwlimit.setPlaceholderText("Sem limite")
        self._extra = QLineEdit()
        self._extra.setPlaceholderText('Exemplo: --exclude="*.tmp"')
        form.addWidget(self._compress)
        form.addWidget(self._partial)
        for title, field in (("Limite de velocidade (KiB/s)", self._bwlimit),
                             ("Opções adicionais do rsync", self._extra)):
            field.setAccessibleName(title)
            form.addWidget(QLabel(title))
            form.addWidget(field)
        help_text = QLabel("--checksum, --update, --ignore-existing, --one-file-system, "
                           "--include=PADRÃO e --exclude=PADRÃO")
        help_text.setObjectName("caption")
        help_text.setWordWrap(True)
        form.addWidget(help_text)
        self._error = QLabel()
        self._error.setObjectName("warning")
        self._error.setWordWrap(True)
        self._error.setTextFormat(Qt.TextFormat.PlainText)
        form.addWidget(self._error)
        buttons = QHBoxLayout()
        reset = QPushButton("Restaurar padrões")
        reset.clicked.connect(self.reset)
        buttons.addWidget(reset)
        buttons.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self._dialog.reject)
        buttons.addWidget(cancel)
        apply = QPushButton("Aplicar")
        apply.setObjectName("primary")
        apply.setDefault(True)
        apply.clicked.connect(self._apply)
        buttons.addWidget(apply)
        form.addLayout(buttons)

    def set_copy_mode(self):
        self._delete.setChecked(False)
        self._copy.setChecked(True)

    def _mode_changed(self, mirror):
        self._copy.setChecked(not mirror)
        self.changed.emit()

    def _apply(self):
        cfg = self.to_config()
        if cfg.bwlimit and not (cfg.bwlimit.isascii() and cfg.bwlimit.isdigit()
                                and len(cfg.bwlimit) <= 9 and not cfg.bwlimit.startswith("0")):
            self._error.setText("Digite um limite inteiro positivo de até 9 dígitos.")
            return
        try:
            extra_args(cfg.extra_options)
        except ValueError:
            self._error.setText("Confira as opções permitidas e as aspas dos parâmetros.")
            return
        self._dialog.accept()

    def edit(self):
        previous = self.to_config()
        self._error.clear()
        if self._dialog.exec():
            self.changed.emit()
        else:
            self._load(previous)

    def _load(self, cfg):
        self._compress.setChecked(cfg.compress)
        self._partial.setChecked(cfg.partial)
        self._bwlimit.setText(cfg.bwlimit)
        self._extra.setText(cfg.extra_options)
        self._error.clear()

    def to_config(self):
        return RsyncConfig(
            delete=self._delete.isChecked(), compress=self._compress.isChecked(),
            partial=self._partial.isChecked(), bwlimit=self._bwlimit.text().strip(),
            extra_options=self._extra.text().strip(),
        )

    def reset(self):
        self._load(RsyncConfig())
