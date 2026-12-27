from PyQt6.QtGui import QPalette, QColor
from PyQt6.QtWidgets import QApplication


class DarkTheme:
    @staticmethod
    def apply(app: QApplication) -> None:
        app.setStyle("Fusion")
        palette = QPalette()
        for role, color in {
            "Window": "#10151e", "WindowText": "#eff4fb", "Base": "#101620",
            "AlternateBase": "#19212d", "Text": "#e8eef8", "Button": "#212b39",
            "ButtonText": "#e8eef8", "Highlight": "#65dfc0", "HighlightedText": "#102a26",
            "ToolTipBase": "#202c39", "ToolTipText": "#f0f6ff", "PlaceholderText": "#8798ac",
        }.items():
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
        app.setPalette(palette)
        app.setStyleSheet(STYLE)


STYLE = """
QWidget { font-size: 14px; }
QMainWindow, QDialog { background: #10151e; }
QLabel { background: transparent; }
QLabel#brand { font-size: 21px; font-weight: bold; }
QLabel#title { font-size: 17px; font-weight: bold; }
QLabel#caption { font-size: 13px; color: #a3b4c9; }
QLabel#muted { font-size: 13px; color: #9cacc1; }
QLabel#warning { font-size: 13px; color: #ffb39d; }
QLabel#mark { background: #67e3c3; border-radius: 10px; }
QListWidget { background: #101620; border: 1px solid #344153; border-radius: 7px; padding: 4px; }
QListWidget::item { padding: 9px 10px; }
QFrame#panel { background: #181f2b; border: 1px solid #2b3646; border-radius: 12px; }
QFrame#separator { background: #293545; }
QLabel#field { font-weight: bold; color: #dde7f4; }
QLineEdit, QComboBox, QSpinBox, QTimeEdit, QPlainTextEdit, QTableWidget {
    background: #101620; color: #e4ecf6; border: 1px solid #344153; border-radius: 7px;
}
QLineEdit, QComboBox, QSpinBox, QTimeEdit { padding: 8px 11px; min-height: 22px; }
QComboBox QLineEdit { padding: 0; min-height: 0; border: none; }
QComboBox QAbstractItemView { background: #202a37; padding: 4px; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTableWidget:focus { border-color: #62d9c1; }
QPushButton { padding: 9px 14px; min-height: 20px; background: #232e3e;
    border: 1px solid #384659; border-radius: 7px; color: #e3ebf6; }
QPushButton:hover { background: #2d3a4d; border-color: #72869f; }
QPushButton:pressed { background: #121b28; }
QPushButton#nav, QPushButton#flat { background: transparent; border-color: transparent; color: #b3c3d6; }
QPushButton#flat { padding: 4px 9px; font-size: 13px; }
QPushButton#nav:hover, QPushButton#flat:hover { background: #253242; color: #ffffff; }
QPushButton#nav:checked { background: #203736; color: #7ce7ce; }
QPushButton#primary { background: #67e3c3; border-color: #67e3c3; color: #082921; font-weight: bold; }
QPushButton#primary:hover { background: #8bf0d7; }
QPushButton#danger { background: #ffad92; border-color: #ffad92; color: #391c12; font-weight: bold; }
QPushButton#danger:hover { background: #ffc2ae; }
QPushButton#mode { min-height: 78px; background: #181f2b; border-radius: 10px; border-color: #354155; padding: 0; }
QPushButton#mode:hover { border-color: #71849e; }
QPushButton#mode:checked { background: #16312f; border-color: #61d8ba; }
QPushButton#mode[mirror="true"]:checked { background: #392727; border-color: #fa997f; }
QPushButton:focus, QPushButton#nav:focus, QPushButton#flat:focus, QPushButton#mode:focus,
QPushButton#primary:focus, QPushButton#danger:focus { border-color: #f2f7ff; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled {
    background: #222b38; border-color: #2f3b4b; color: #8c9caf;
}
QCheckBox { spacing: 9px; padding: 4px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 2px solid #8194af; border-radius: 4px; }
QCheckBox::indicator:checked { background: #67e3c3; border-color: #67e3c3; }
QCheckBox::indicator:focus { border-color: white; }
QProgressBar { background: #303e50; border-radius: 4px; border: none; max-height: 8px; }
QProgressBar::chunk { background: #64dfc0; border-radius: 4px; }
QPlainTextEdit { padding: 9px; font-family: monospace; font-size: 13px; color: #becfe0; }
QTableWidget { padding: 3px; alternate-background-color: #19212d; }
QTableWidget::item { padding: 4px; }
QHeaderView::section { padding: 9px 5px; background: #212c3b; color: #c9d6e5; border: none; }
QToolTip { background: #253244; color: #eff5ff; border: 1px solid #546780; padding: 5px; }
"""
