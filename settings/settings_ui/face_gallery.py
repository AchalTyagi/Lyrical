"""Clickable gallery that shows every clock face running live."""

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QWidget

from widgets.clock_faces import CLOCK_FACE_NAMES, ClockFaceWidget
from .theme import COLORS

FACE_W, FACE_H = 260, 180


def render_face(face, color):
    """Draw a face at its real island size onto a transparent pixmap."""
    widget = ClockFaceWidget(None, face, color)
    widget.timer.stop()
    widget.resize(FACE_W, FACE_H)
    pixmap = QPixmap(FACE_W, FACE_H)
    pixmap.fill(Qt.transparent)
    widget.render(pixmap, QPoint(), QRegion(), QWidget.DrawChildren)
    widget.deleteLater()
    return pixmap


class FaceCard(QAbstractButton):
    """One clickable clock-face preview card."""
    def __init__(self, face, label):
        super().__init__()
        self.face = face
        self.color = "#ffffff"
        self.setText(label)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(150, 122)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        card = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        active = self.isChecked() or self.hasFocus()
        border = COLORS["accent"] if active else COLORS["border"]
        painter.setPen(QPen(QColor(border), 2 if self.isChecked() else 1))
        painter.setBrush(QColor("#0a0a0c"))
        painter.drawRoundedRect(card, 10, 10)
        scale = min((card.width() - 12) / FACE_W, (card.height() - 30) / FACE_H)
        target = QRectF(
            card.center().x() - FACE_W * scale / 2, card.top() + 5,
            FACE_W * scale, FACE_H * scale,
        )
        pixmap = render_face(self.face, self.color)
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        painter.setPen(QColor(COLORS["text"]))
        painter.drawText(
            card.adjusted(0, 0, 0, -5), Qt.AlignHCenter | Qt.AlignBottom, self.text()
        )


class ClockFaceGallery(QWidget):
    """Grid of clock-face cards that keeps the selected face and theme in sync."""
    changed = Signal()

    def __init__(self, labels, current):
        super().__init__()
        self.setAccessibleName("Clock face")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.cards = []
        for index, face in enumerate(CLOCK_FACE_NAMES):
            card = FaceCard(face, labels.get(face, face.title()))
            card.setChecked(face == current)
            card.clicked.connect(lambda _=False: self.changed.emit())
            grid.addWidget(card, index // 3, index % 3)
            self.cards.append(card)
        if not any(card.isChecked() for card in self.cards):
            self.cards[0].setChecked(True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def value(self):
        return next(card.face for card in self.cards if card.isChecked())

    def set_color(self, color):
        for card in self.cards:
            card.color = color
            card.update()

    def _tick(self):
        for card in self.cards:
            card.update()

    def showEvent(self, event):
        self.timer.start(1000)
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
