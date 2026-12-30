"""Animated cards for choosing the heart animation."""

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QWidget

from widgets.heart_overlay import (
    ANIMATIONS, DEFAULT_ANIMATION, DURATION, paint_heart,
)
from .theme import COLORS


class HeartCard(QAbstractButton):
    def __init__(self, style, label, clock):
        super().__init__()
        self.style_name, self.clock = style, clock
        self.color = "#ffffff"
        self.setText(label)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(116, 124)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        card = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        active = self.isChecked() or self.hasFocus()
        painter.setPen(QPen(QColor(COLORS["accent" if active else "border"]),
                            2 if self.isChecked() else 1))
        painter.setBrush(QColor("#17181c"))
        painter.drawRoundedRect(card, 10, 10)
        t = (self.clock.elapsed() % int(DURATION * 1000)) / (DURATION * 1000)
        center = QPointF(card.center().x(), card.center().y() - 8)
        paint_heart(painter, self.style_name, t, center,
                    min(card.width(), card.height() - 24) / 12, self.color)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(card.adjusted(0, 0, 0, -6),
                         Qt.AlignHCenter | Qt.AlignBottom, self.text())


class HeartGallery(QWidget):
    changed = Signal()

    def __init__(self, current):
        super().__init__()
        self.setAccessibleName("Heart animation")
        current = current if current in ANIMATIONS else DEFAULT_ANIMATION
        self.clock = QElapsedTimer()
        self.clock.start()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.cards = []
        for index, (style, label) in enumerate(ANIMATIONS.items()):
            card = HeartCard(style, label, self.clock)
            card.setChecked(style == current)
            card.clicked.connect(lambda _=False: self.changed.emit())
            grid.addWidget(card, index // 3, index % 3)
            self.cards.append(card)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def set_color(self, color):
        for card in self.cards:
            card.color = color
            card.update()

    def value(self):
        return next(card.style_name for card in self.cards if card.isChecked())

    def _tick(self):
        for card in self.cards:
            card.update()

    def showEvent(self, event):
        self.timer.start(33)  # animate only while the page is on screen
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
