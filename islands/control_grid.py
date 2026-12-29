"""A 4-column tile grid for the Control Center, like Android quick settings."""

from PySide6.QtCore import QEasingCurve, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

COLUMNS = 4
GAP = 8
MARGIN = 14
TOP = 50
PANEL_WIDTH = 312  # gives cells of about 65 px

LAYOUT_KEY = "deck"  # settings key; a new name so this layout replaces the old

# Quick tiles: name -> (label, icon code in the Windows icon font, fallback).
ACTIONS = {
    "mic": ("Mic", 0xE720, "Mic"),
    "awake": ("Stay awake", 0xEC32, "Awk"),
    "dark": ("Dark mode", 0xE708, "Drk"),
    "screenshot": ("Snip", 0xE722, "Snp"),
    "lock": ("Lock", 0xE72E, "Lck"),
    "project": ("Project", 0xE7F4, "Prj"),
    "tasks": ("Task Manager", 0xE9D9, "Tsk"),
    "winsettings": ("Settings", 0xE713, "Set"),
}

# Allowed sizes in (columns, rows). Editing cycles through them in order.
SIZES = {
    "wifi": [(1, 1), (2, 1), (2, 2)],
    "bluetooth": [(1, 1), (2, 1), (2, 2)],
    "battery": [(1, 1), (2, 1), (2, 2)],
    "volume": [(2, 1), (3, 1), (4, 1)],
    "brightness": [(2, 1), (3, 1), (4, 1)],
    **{name: [(1, 1), (2, 1)] for name in ACTIONS},
}
DEFAULT_LAYOUT = {  # name: (column, row, width, height)
    "wifi": (0, 0, 2, 1),
    "bluetooth": (2, 0, 2, 1),
    "mic": (0, 1, 1, 1),
    "awake": (1, 1, 1, 1),
    "dark": (0, 2, 1, 1),
    "screenshot": (1, 2, 1, 1),
    "battery": (2, 1, 2, 2),
    "volume": (0, 3, 4, 1),
    "brightness": (0, 4, 4, 1),
    "lock": (0, 5, 1, 1),
    "project": (1, 5, 1, 1),
    "tasks": (2, 5, 1, 1),
    "winsettings": (3, 5, 1, 1),
}


def visible_tiles(config):
    hidden = {name for name in ("volume", "brightness") if not config.get(name, True)}
    return [name for name in DEFAULT_LAYOUT if name not in hidden]


def cells(x, y, w, h):
    return {(col, row) for col in range(x, x + w) for row in range(y, y + h)}


def arrange(saved, names, first=None):
    """Place every tile without overlaps.

    ``first`` is placed exactly where asked; others keep their spot if it is
    free, and otherwise move to the first free space.
    """
    saved = saved if isinstance(saved, dict) else {}
    order = sorted(names, key=lambda n: (n != first,) + tuple(_read(saved, n)[1::-1]))
    used, result = set(), {}
    for name in order:
        x, y, w, h = _read(saved, name)
        if cells(x, y, w, h) & used:
            y, x = next(
                (row, col)
                for row in range(100)
                for col in range(COLUMNS - w + 1)
                if not cells(col, row, w, h) & used
            )
        used |= cells(x, y, w, h)
        result[name] = (x, y, w, h)
    return result


def _read(saved, name):
    """A saved position, or the default if it is missing or damaged."""
    try:
        x, y, w, h = (int(v) for v in saved[name])
    except (KeyError, TypeError, ValueError):
        x, y, w, h = DEFAULT_LAYOUT[name]
    if (w, h) not in SIZES[name]:
        w, h = DEFAULT_LAYOUT[name][2:]
    return max(0, min(x, COLUMNS - w)), max(0, min(y, 50)), w, h


def cell_size(panel_width):
    return (panel_width - 2 * MARGIN - (COLUMNS - 1) * GAP) // COLUMNS


def tile_rect(panel_width, x, y, w, h):
    size = cell_size(panel_width)
    left = (panel_width - COLUMNS * size - (COLUMNS - 1) * GAP) // 2
    return QRect(left + x * (size + GAP), TOP + y * (size + GAP),
                 w * size + (w - 1) * GAP, h * size + (h - 1) * GAP)


def panel_height(panel_width, layout):
    rows = max((y + h for _, y, _, h in layout.values()), default=1)
    return TOP + rows * cell_size(panel_width) + (rows - 1) * GAP + MARGIN


class StateRing(QWidget):
    """An accent ring that draws itself around a tile that is switched on."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.on = False
        self.progress = 0.0
        self.radius = 0
        self.color = QColor("#8ee6c4")
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(380)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self._step)

    def _step(self, value):
        self.progress = value
        self.update()

    def set_on(self, on):
        if on == self.on:
            return
        self.on = on
        self.animation.stop()
        if not self.isVisible():
            self._step(float(on))
            return
        self.animation.setStartValue(self.progress)
        self.animation.setEndValue(float(on))
        self.animation.start()

    def paintEvent(self, event):
        p = self.progress
        if p <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if p < 1:  # a soft ripple spreading from the middle
            ripple = QColor(self.color)
            ripple.setAlpha(int(90 * (1 - p)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(ripple)
            reach = max(area.width(), area.height()) * p / 2
            painter.drawEllipse(area.center(), reach, reach)
        color = QColor(self.color)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(color, 2.5, Qt.SolidLine, Qt.RoundCap))
        if abs(area.width() - area.height()) < 2 and self.radius >= area.width() / 2 - 2:
            painter.drawArc(area, 90 * 16, int(-360 * 16 * p))
        else:
            color.setAlpha(int(255 * p))
            painter.setPen(QPen(color, 2.5))
            painter.drawRoundedRect(area, self.radius, self.radius)


class EditHandle(QWidget):
    """Covers a tile in edit mode: drag to move, corner dot to resize."""

    def __init__(self, parent, name, island):
        super().__init__(parent)
        self.name, self.island = name, island
        self.press = None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to move · click the corner dot to resize")

    def _corner(self):
        return QRect(self.width() - 22, self.height() - 22, 22, 22)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.setPen(QPen(QColor(255, 255, 255, 180), 1.5, Qt.DashLine))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(self._corner()).adjusted(4, 4, -4, -4))
        painter.setPen(QColor("#202020"))
        painter.drawText(self._corner(), Qt.AlignCenter, "↔")

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self._corner().contains(event.position().toPoint()):
            self.island.resize_tile(self.name)
            return
        self.press = event.position().toPoint()
        self.island.start_drag(self.name)

    def mouseMoveEvent(self, event):
        if self.press is not None:
            self.move(self.pos() + event.position().toPoint() - self.press)
            self.island.drag_tile(self.name, self.pos())

    def mouseReleaseEvent(self, event):
        if self.press is None:
            return
        self.press = None
        self.island.drop_tile(self.name, self.pos())
