"""Sound visualizer — animated bars shown when media is playing."""

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class SoundBars(QWidget):
    """Short animated equalizer bars used in the closed music pill."""
    """Small animated equalizer indicator used beside the music title."""

    def __init__(self, parent):
        super().__init__(parent)
        self.color = QColor("white")
        self.phase = 0.0
        self.active = False

    def step(self):
        """Advance the sine-wave animation one frame, only while playing."""
        if self.active:
            self.phase += 0.35
            self.update()
        elif self.phase:
            self.phase = 0.0
            self.update()  # one last repaint to show the resting bars

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        color = QColor(self.color)
        color.setAlpha(170)
        painter.setBrush(color)
        for i in range(5):
            level = 0.2
            if self.active:
                level = 0.55 + 0.45 * math.sin(self.phase * (0.8 + i * 0.23) + i * 1.7)
            h = max(3, int(self.height() * level))
            painter.drawRoundedRect(
                QRectF(i * 5, (self.height() - h) / 2, 3, h), 1.5, 1.5
            )
