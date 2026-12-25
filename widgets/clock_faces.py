"""Self-contained clock face widgets used by the clock island."""

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


CLOCK_FACE_NAMES = (
    "digital",
    "analog",
    "minimal",
    "12h",
    "date",
    "flip",
    "binary",
    "neon",
    "pastel",
)


class ClockFaceWidget(QWidget):
    """Paint the selected clock face inside its parent island."""

    def __init__(self, parent, face, color):
        super().__init__(parent)
        self.face = face if face in CLOCK_FACE_NAMES else "digital"
        self.color = QColor(color)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(1000)

    def set_color(self, color):
        self.color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        now = datetime.now()

        if self.face == "analog":
            self._draw_analog(painter, now)
        elif self.face == "minimal":
            self._draw_digital(painter, now.strftime("%H:%M"), 34)
        elif self.face == "12h":
            self._draw_digital(painter, now.strftime("%I:%M %p"), 44)
        elif self.face == "date":
            self._draw_date(painter, now)
        elif self.face == "flip":
            self._draw_flip(painter, now)
        elif self.face == "binary":
            self._draw_binary(painter, now)
        elif self.face == "neon":
            self._draw_neon(painter, now)
        elif self.face == "pastel":
            self._draw_pastel(painter, now)
        else:
            self._draw_digital(painter, now.strftime("%H %M"), 52)

    def _draw_digital(self, painter, text, size):
        font_size = min(size, max(16, int(self.height() * 0.42)))
        painter.setPen(self.color)
        painter.setFont(QFont("Times New Roman", font_size, QFont.Bold))
        painter.drawText(self.rect(), Qt.AlignCenter, text)

    def _draw_date(self, painter, now):
        rect = self.rect()
        painter.setPen(self.color)
        painter.setFont(QFont(
            "Times New Roman", min(50, max(24, int(rect.height() * 0.36))),
            QFont.Bold,
        ))
        painter.drawText(
            QRectF(rect.left(), rect.top() + rect.height() * 0.16,
                   rect.width(), rect.height() * 0.5),
            Qt.AlignCenter,
            now.strftime("%H:%M"),
        )

        secondary = QColor(self.color)
        secondary.setAlpha(190)
        painter.setPen(secondary)
        painter.setFont(QFont("Segoe UI", 15))
        painter.drawText(
            QRectF(rect.left(), rect.top() + rect.height() * 0.63,
                   rect.width(), rect.height() * 0.18),
            Qt.AlignCenter,
            now.strftime("%A  |  %B %d"),
        )

    def _draw_flip(self, painter, now):
        digits = now.strftime("%H%M")
        card_width = min(48, max(34, (self.width() - 64) // 4))
        card_height = min(74, max(52, int(self.height() * 0.44)))
        gap = 6
        separator_gap = 15
        total_width = card_width * 4 + gap * 3 + separator_gap
        x_start = (self.width() - total_width) / 2
        y = (self.height() - card_height) / 2
        positions = (
            x_start,
            x_start + card_width + gap,
            x_start + card_width * 2 + gap * 2 + separator_gap,
            x_start + card_width * 3 + gap * 3 + separator_gap,
        )

        background = QColor(self.color)
        background.setAlpha(38)
        for index, digit in enumerate(digits):
            x = positions[index]
            rect = QRectF(x, y, card_width, card_height)
            painter.setPen(Qt.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(rect, 7, 7)
            painter.setPen(self.color)
            painter.setFont(QFont("Segoe UI", min(48, card_height - 12), QFont.Bold))
            painter.drawText(rect, Qt.AlignCenter, digit)

            divider = QColor(self.color)
            divider.setAlpha(55)
            painter.setPen(QPen(divider, 1))
            painter.drawLine(
                QPointF(x + 4, y + card_height / 2),
                QPointF(x + card_width - 4, y + card_height / 2),
            )

        painter.setPen(self.color)
        painter.setFont(QFont("Segoe UI", 25, QFont.Bold))
        colon_x = x_start + card_width * 2 + gap * 1.5
        painter.drawText(
            QRectF(colon_x, y, separator_gap, card_height),
            Qt.AlignCenter,
            ":",
        )

    def _draw_binary(self, painter, now):
        values = (now.hour, now.minute, now.second)
        labels = ("HR", "MIN", "SEC")
        center_x = (self.width() / 4, self.width() / 2, self.width() * 3 / 4)
        row_gap = min(17, max(12, (self.height() - 62) / 5))
        radius = min(8, row_gap * 0.36)
        start_y = max(43, (self.height() - row_gap * 5) / 2)

        painter.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        for column, value in enumerate(values):
            painter.setPen(self.color)
            painter.drawText(
                QRectF(center_x[column] - 25, 10, 50, 20),
                Qt.AlignCenter,
                labels[column],
            )
            for row in range(6):
                bit = 5 - row
                lit = bool(value & (1 << bit))
                dot_color = QColor(self.color)
                if lit:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_color)
                else:
                    dot_color.setAlpha(75)
                    painter.setPen(QPen(dot_color, 1.5))
                    painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(
                    QPointF(center_x[column], start_y + row * row_gap),
                    radius,
                    radius,
                )

    def _draw_neon(self, painter, now):
        rect = self.rect().adjusted(12, 12, -12, -12)
        text = now.strftime("%H:%M")
        font = QFont("Segoe UI", min(56, max(30, int(self.height() * 0.44))),
                     QFont.Bold)

        for alpha, width in ((28, 12), (55, 6)):
            glow = QColor(self.color)
            glow.setAlpha(alpha)
            painter.setPen(QPen(glow, width))
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignCenter, text)

        painter.setPen(self.color)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, text)

    def _draw_pastel(self, painter, now):
        width, height = self.width(), self.height()
        cx, cy = width / 2.0, height / 2.0
        radius = min(width, height) / 2.0 - 8
        if radius <= 0:
            return

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(246, 245, 248))
        painter.drawEllipse(QRectF(cx - radius, cy - radius,
                                   2 * radius, 2 * radius))

        hour_angle = math.tau * (
            (now.hour % 12) + now.minute / 60.0
        ) / 12 - math.pi / 2
        minute_angle = math.tau * (
            now.minute + now.second / 60.0
        ) / 60 - math.pi / 2

        center = QPointF(cx, cy)

        hour_end = QPointF(
            cx + radius * 0.52 * math.cos(hour_angle),
            cy + radius * 0.52 * math.sin(hour_angle),
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(18, 20, 28))
        painter.drawEllipse(QRectF(
            center.x() - radius * 0.11,
            center.y() - radius * 0.11,
            radius * 0.22,
            radius * 0.22,
        ))
        painter.setPen(QPen(QColor(18, 20, 28), max(10, radius * 0.18),
                            Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(center, hour_end)

        minute_end = QPointF(
            cx + radius * 0.72 * math.cos(minute_angle),
            cy + radius * 0.72 * math.sin(minute_angle),
        )
        painter.setPen(QPen(QColor(94, 94, 96), max(8, radius * 0.12),
                            Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(center, minute_end)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#62B56A"))
        dot_radius = max(5, radius * 0.08)
        second_angle = math.tau * now.second / 60 - math.pi / 2
        dot = QPointF(
            cx + radius * 0.62 * math.cos(second_angle),
            cy + radius * 0.62 * math.sin(second_angle),
        )
        painter.drawEllipse(dot, dot_radius, dot_radius)

        painter.setBrush(QColor(18, 20, 28))
        painter.drawEllipse(center, max(4, radius * 0.06),
                            max(4, radius * 0.06))

    def _draw_analog(self, painter, now):
        width, height = self.width(), self.height()
        cx, cy = width / 2.0, height / 2.0
        radius = min(width, height) / 2.0 - 12
        if radius <= 0:
            return

        painter.setPen(QPen(self.color, 2.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius))

        for index in range(60):
            angle = math.tau * index / 60 - math.pi / 2
            outer = QPointF(cx + radius * math.cos(angle),
                            cy + radius * math.sin(angle))
            inner_radius = radius - (8 if index % 5 == 0 else 4)
            inner = QPointF(cx + inner_radius * math.cos(angle),
                            cy + inner_radius * math.sin(angle))
            painter.setPen(QPen(self.color, 2 if index % 5 == 0 else 1))
            painter.drawLine(outer, inner)

        for number in range(1, 13):
            angle = math.tau * number / 12 - math.pi / 2
            x = cx + radius * 0.78 * math.cos(angle)
            y = cy + radius * 0.78 * math.sin(angle)
            painter.setPen(self.color)
            painter.setFont(QFont("Segoe UI", max(8, int(radius * 0.12))))
            painter.drawText(
                QRectF(x - 12, y - 10, 24, 20),
                Qt.AlignCenter,
                str(number),
            )

        center = QPointF(cx, cy)
        angles = (
            math.tau * ((now.hour % 12) + now.minute / 60.0) / 12 - math.pi / 2,
            math.tau * (now.minute + now.second / 60.0) / 60 - math.pi / 2,
            math.tau * now.second / 60 - math.pi / 2,
        )
        lengths = (0.48, 0.68, 0.82)
        widths = (5, 3, 1)
        for index, (angle, length, line_width) in enumerate(
            zip(angles, lengths, widths)
        ):
            hand_color = QColor(self.color)
            if index == 2:
                hand_color = QColor("#62B56A")
            end = QPointF(
                cx + radius * length * math.cos(angle),
                cy + radius * length * math.sin(angle),
            )
            painter.setPen(QPen(hand_color, line_width))
            painter.drawLine(center, end)

        painter.setPen(Qt.NoPen)
        painter.setBrush(self.color)
        painter.drawEllipse(QPointF(cx, cy), 4, 4)
