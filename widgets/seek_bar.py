"""Seek bar — thin normally, thicker on hover/drag."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class SeekBar(QWidget):
    """Clickable playback-position control shared by the music island."""
    """Clickable progress bar that emits a position from 0.0 to 1.0."""

    seeked = Signal(float)

    def __init__(self, parent):
        super().__init__(parent)
        self.fraction = 0.0
        self.dragging = False
        self.hover = False
        self.color = QColor("white")
        self.setCursor(Qt.PointingHandCursor)

        self.normal_thickness = 4
        self.hover_thickness = 8

    def fraction_at(self, event):
        """Convert a mouse position into a seek fraction."""
        usable = max(1, self.width() - 12)
        return min(1.0, max(0.0, (event.position().x() - 6) / usable))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        middle = self.height() / 2
        usable = self.width() - 12
        thickness = (
            self.hover_thickness
            if (self.hover or self.dragging)
            else self.normal_thickness
        )
        top = middle - thickness / 2
        track = QColor(self.color)
        track.setAlpha(60)
        painter.setBrush(track)
        painter.drawRoundedRect(
            QRectF(6, top, usable, thickness), thickness / 2, thickness / 2
        )
        painter.setBrush(self.color)
        filled = usable * self.fraction
        painter.drawRoundedRect(
            QRectF(6, top, filled, thickness), thickness / 2, thickness / 2
        )
        if self.hover or self.dragging:
            painter.drawEllipse(QRectF(6 + filled - 6, middle - 6, 12, 12))

    def enterEvent(self, event):
        self.hover = True
        self.update()

    def leaveEvent(self, event):
        self.hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.fraction = self.fraction_at(event)
            self.update()

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.fraction = self.fraction_at(event)
            self.update()

    def mouseReleaseEvent(self, event):
        if self.dragging:
            self.dragging = False
            self.fraction = self.fraction_at(event)
            self.seeked.emit(self.fraction)
