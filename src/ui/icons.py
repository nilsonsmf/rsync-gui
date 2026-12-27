"""Small line icons in a 24-unit grid, rendered with Qt on all desktops."""

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF


PATHS = {
    "grid": ["3 3 10 3 10 10 3 10 3 3", "14 3 21 3 21 10 14 10 14 3", "3 14 10 14 10 21 3 21 3 14", "14 14 21 14 21 21 14 21 14 14"],
    "sync": ["3 8 20 8 15 3", "21 16 4 16 9 21"],
    "folder": ["2 19 2 5 9 5 12 8 22 8 22 19 2 19", "3 11 21 11"],
    "calendar": ["3 5 21 5 21 21 3 21 3 5", "7 3 7 7", "17 3 17 7", "3 10 21 10", "7 15 11 15"],
    "history": ["3 4 3 10 9 10", "3 10 6 5 11 3 16 4 20 8 21 13 19 18 14 21 9 21 5 18", "12 7 12 13 16 15"],
    "settings": ["3 7 7 7", "11 7 21 7", "3 17 13 17", "17 17 21 17",
                 "7 5 11 5 11 9 7 9 7 5", "13 15 17 15 17 19 13 19 13 15"],
    "play": ["6 3 20 12 6 21 6 3"],
    "eye": ["2 12 6 7 12 5 18 7 22 12 18 17 12 19 6 17 2 12",
            "9 12 10 10 12 9 14 10 15 12 14 14 12 15 10 14 9 12"],
    "copy": ["9 9 20 9 20 21 9 21 9 9", "6 15 4 15 4 3 15 3 15 6"],
    "terminal": ["4 6 10 12 4 18", "12 18 21 18"],
    "down": ["12 3 12 21", "5 14 12 21 19 14"],
    "mirror": ["12 3 12 21", "8 6 3 8 3 16 8 18 8 6", "16 6 21 8 21 16 16 18 16 6"],
}


def icon(name, color="#aebfd1"):
    pixmap = QPixmap(72, 72)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(3, 3)
    pen = QPen(QColor(color))
    pen.setWidthF(1.9)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    for path in PATHS[name]:
        coords = iter(map(int, path.split()))
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in zip(coords, coords)]))
    painter.end()
    return QIcon(pixmap)
