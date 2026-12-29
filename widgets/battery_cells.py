"""The "Cells" battery icon: four slanted bars with a state badge."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

WIDTH, HEIGHT = 200, 100  # drawn large, then scaled to fit the tile

NORMAL, CHARGING, SAVER, LOW = "#f3efe6", "#05ef4f", "#ffc857", "#ff6b6b"


def cells_pixmap(status):
    """Draw the icon for a ``get_battery_status()`` result."""
    available = bool(status and status.get("available"))
    percent = status.get("percent") if available else None
    saver = available and bool(status.get("energy_saver"))
    charging = available and (
        status.get("charging") is True or status.get("ac_online") is True
    )
    if saver:
        color = SAVER
    elif charging:
        color = CHARGING
    elif percent is not None and percent <= 20:
        color = LOW
    else:
        color = NORMAL

    filled = 0 if not percent else max(1, int(percent / 25 + 0.5))

    pixmap = QPixmap(WIDTH, HEIGHT)
    pixmap.fill(QColor("#00000000"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    for index in range(4):
        bar = QColor(color)
        if index >= filled:
            bar = QColor("#32FFFFFF")  # an empty cell
        painter.setPen(QPen(bar, 20, Qt.SolidLine, Qt.RoundCap))
        x = 18 + index * 36
        painter.drawLine(QPointF(x, 82), QPointF(x + 16, 18))

    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    if saver:  # a leaf
        leaf = QPainterPath(QPointF(160, 68))
        leaf.cubicTo(158, 34, 176, 26, 196, 28)
        leaf.cubicTo(198, 52, 186, 70, 160, 68)
        painter.drawPath(leaf)
        painter.setPen(QPen(QColor(color), 5, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(160, 68), QPointF(154, 80))
    elif charging:  # a bolt
        bolt = QPainterPath(QPointF(184, 20))
        for x, y in ((162, 56), (176, 56), (172, 80), (196, 44), (181, 44)):
            bolt.lineTo(x, y)
        bolt.closeSubpath()
        painter.drawPath(bolt)
    painter.end()
    return pixmap
