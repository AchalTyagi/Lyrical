"""Dot-matrix heart animations, played near the islands."""

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget

HEART = (
    "011101110",
    "111111111",
    "111111111",
    "111111111",
    "011111110",
    "001111100",
    "000111000",
    "000010000",
)
_random = random.Random(7)  # fixed, so the preview matches the real thing
# (row, col, x, y, delay, angle) with x and y measured from the middle
DOTS = [
    (row, col, col - 4, row - 3.5, _random.random(), _random.random() * math.tau)
    for row, line in enumerate(HEART)
    for col, pixel in enumerate(line)
    if pixel == "1"
]

ANIMATIONS = {
    "heartbeat": "Heartbeat",
    "assemble": "Assemble",
    "fill": "Fill up",
    "ripple": "Ripple",
    "twinkle": "Twinkle",
    "trace": "Trace",
}
DEFAULT_ANIMATION = "ripple"

DURATION = 2.4  # seconds
SIZE = 260  # only this square is redrawn
SPACING = 15  # distance between dots

_current = None


def _clamp(value):
    return max(0.0, min(1.0, value))


def _ease(value):
    return 1 - (1 - _clamp(value)) ** 3


def _beat(t, center):
    return math.exp(-((t - center) / 0.07) ** 2)


def _dot(style, t, row, x, y, delay, angle):
    """Where one dot is at time t (0 to 1): x, y, opacity and size."""
    if style == "heartbeat":
        k = 1 + 0.22 * _beat(t, 0.3) + 0.16 * _beat(t, 0.5)
        return x * k, y * k, _ease(t / 0.15), k
    if style == "assemble":
        e = _ease((t - delay * 0.25) / 0.35)
        far = (1 - e) * 7
        return x + math.cos(angle) * far, y + math.sin(angle) * far, e, 1
    if style == "fill":
        e = _ease((t - (7 - row) * 0.065) / 0.12)
        return x, y + (1 - e) * 0.8, 0.12 + 0.88 * e, 0.6 + 0.4 * e
    if style == "twinkle":
        e = _ease((t - delay * 0.5) / 0.1)
        flash = _beat(t, delay * 0.5 + 0.08)
        shimmer = 0.75 + 0.25 * math.sin(t * 25 + angle * 1.5)
        return x, y, e * shimmer + flash, 1 + 0.7 * flash
    if style == "trace":
        turn = (math.atan2(x, -y) % math.tau) / math.tau
        distance = math.hypot(x, y)
        start = turn * 0.45 if distance > 2.6 else 0.45 + distance * 0.05
        e = _ease((t - start) / 0.1)
        return x, y, e, e
    distance = math.hypot(x, y)  # ripple
    e = _ease((t - distance * 0.07) / 0.15)
    return x, y, e, e * (1 + 0.6 * _beat(t - distance * 0.05, 0.45))


def album_color(color):
    """A bright version of an album cover color; white if the cover is grey."""
    color = QColor(color)
    if not color.isValid() or color.hsvSaturation() < 40:
        return QColor("#ffffff")
    return QColor.fromHsv(color.hsvHue(), max(110, min(color.hsvSaturation(), 210)), 255)


def paint_heart(painter, style, t, center, spacing, color="#ffffff"):
    """Draw one frame; used by the overlay and by the settings previews."""
    fade = min(1.0, (1 - t) / 0.18)
    painter.setPen(Qt.NoPen)
    for row, _, x, y, delay, angle in DOTS:
        px, py, alpha, size = _dot(style, t, row, x, y, delay, angle)
        dot = QColor(color)
        dot.setAlpha(int(255 * _clamp(alpha * fade)))
        painter.setBrush(dot)
        radius = max(0.0, spacing * 0.36 * size)
        painter.drawEllipse(
            QPointF(center.x() + px * spacing, center.y() + py * spacing),
            radius, radius,
        )


class HeartOverlay(QWidget):
    def __init__(self, style, color):
        super().__init__()
        self.color = QColor(color)
        self.style_name = style if style in ANIMATIONS else DEFAULT_ANIMATION
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.resize(SIZE, SIZE)
        area = QApplication.primaryScreen().geometry()
        self.move(area.center().x() - SIZE // 2, area.center().y() - SIZE // 2)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    def _tick(self):
        if self.clock.elapsed() >= DURATION * 1000:
            self.timer.stop()
            self.close()  # never quit the application from here
        else:
            self.update()

    def paintEvent(self, event):
        t = min(self.clock.elapsed() / (DURATION * 1000), 1.0)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QPointF(SIZE / 2, SIZE / 2)
        paint_heart(painter, self.style_name, t, center, SPACING, self.color)


def show_heart(style=DEFAULT_ANIMATION, color="#ffffff"):
    """Play the chosen animation once, replacing one that is still running."""
    global _current
    if _current is not None:
        _current.timer.stop()
        _current.close()
        _current.deleteLater()
    _current = HeartOverlay(style, color)
    _current.show()
