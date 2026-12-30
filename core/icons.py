
"""Unified vector icon drawing for Dynamic Island."""

import math

from PySide6.QtCore import QRectF, Qt, QPointF
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QIcon,
)



ICON_CANVAS_SIZE = 48

ICON_SCALE = 0.94
ICON_STROKE_WIDTH = 1.9

SYSTEM_ICON_SCALE = 0.94
SYSTEM_ICON_STROKE_WIDTH = 2.4

PROGRESS_ICON_SCALE = 0.82
PROGRESS_ICON_STROKE_WIDTH = 1.9

ICON_BACKGROUND_ALPHA = 26



def _icon_circle(painter, color):
    bg = QColor(color)
    bg.setAlpha(ICON_BACKGROUND_ALPHA)

    painter.setPen(Qt.NoPen)
    painter.setBrush(bg)
    painter.drawEllipse(QRectF(4, 4, 40, 40))


def make_icon(kind, color, circular=False, progress_icon=False):

    color = QColor(color)

    pixmap = QPixmap(ICON_CANVAS_SIZE, ICON_CANVAS_SIZE)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    if circular:
        _icon_circle(painter, color)

    system_icons = {
        "settings",
        "lyrics",
        "lyrics_off",
        "wifi",
        "wifi_off",
        "bluetooth",
        "bluetooth_off",
        "mute",
        "unmute",
        "battery",
        "battery_charging",
        "power",
        "close",
        "back",
        "trash",
        "heart",
        "heart_off",
    }

    if progress_icon:
        scale = PROGRESS_ICON_SCALE
        stroke = PROGRESS_ICON_STROKE_WIDTH

    elif kind in system_icons:
        scale = SYSTEM_ICON_SCALE
        stroke = SYSTEM_ICON_STROKE_WIDTH

    else:
        scale = ICON_SCALE
        stroke = ICON_STROKE_WIDTH

    painter.save()
    painter.translate(24, 24)
    painter.scale(scale, scale)
    painter.translate(-24, -24)


    def pen(width=None):
        return QPen(
            color,
            stroke if width is None else width,
            Qt.SolidLine,
            Qt.RoundCap,
            Qt.RoundJoin,
        )

    def line(x1, y1, x2, y2, width=None):
        painter.setPen(pen(width))
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(
            QPointF(x1, y1),
            QPointF(x2, y2)
        )

    def polygon(points):
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(
            QPolygonF([
                QPointF(x, y) for x, y in points
            ])
        )

    def ellipse(x, y, w, h, filled=False, width=None):
        painter.setPen(
            Qt.NoPen if filled else pen(width)
        )
        painter.setBrush(
            color if filled else Qt.NoBrush
        )
        painter.drawEllipse(QRectF(x, y, w, h))

    def rounded_bar(x, y, w, h, radius=2):
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(
            QRectF(x, y, w, h),
            radius,
            radius
        )

    def path(points, width=None):
        p = QPainterPath()
        p.moveTo(*points[0])

        for point in points[1:]:
            p.lineTo(*point)

        painter.setPen(pen(width))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(p)

    def speaker():
        polygon([
            (9.5, 19),
            (16, 19),
            (24.5, 12.5),
            (24.5, 35.5),
            (16, 29),
            (9.5, 29),
        ])


    if kind == "back":

        path([
            (29, 12),
            (17, 24),
            (29, 36),
        ])


    elif kind == "trash":

        line(14, 15, 34, 15)
        line(20, 15, 20, 11)
        line(20, 11, 28, 11)
        line(28, 11, 28, 15)
        path([
            (16, 17),
            (18, 38),
            (30, 38),
            (32, 17),
        ])
        line(21, 21, 21, 34)
        line(27, 21, 27, 34)


    elif kind == "play":

        polygon([
            (17, 13),
            (17, 35),
            (34, 24),
        ])


    elif kind == "pause":

        rounded_bar(15, 13, 6, 22, 2)
        rounded_bar(27, 13, 6, 22, 2)


    elif kind == "next":

        polygon([
            (10, 14),
            (10, 34),
            (23, 24),
        ])

        polygon([
            (23, 14),
            (23, 34),
            (36, 24),
        ])

        rounded_bar(38, 14, 2, 20, 1)


    elif kind == "previous":

        polygon([
            (38, 14),
            (38, 34),
            (25, 24),
        ])

        polygon([
            (25, 14),
            (25, 34),
            (12, 24),
        ])

        rounded_bar(8, 14, 2, 20, 1)


    elif kind == "settings":

        gear = QPainterPath()

        for i in range(129):

            angle = (
                (2 * math.pi * i / 128)
                - math.pi / 2
            )

            radius = (
                15.2
                + 1.65 * math.cos(8 * angle)
            )

            x = 24 + radius * math.cos(angle)
            y = 24 + radius * math.sin(angle)

            if i == 0:
                gear.moveTo(x, y)
            else:
                gear.lineTo(x, y)

        gear.closeSubpath()

        painter.setPen(pen())
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(gear)

        ellipse(20, 20, 8, 8)


    elif kind in ("heart", "heart_off"):

        # Dot matrix in the same colour as the other buttons: every dot when
        # liked, only the outline when not.
        liked = kind == "heart"
        rows = (
            "0110110",
            "1111111" if liked else "1001001",
            "1111111" if liked else "1000001",
            "0111110" if liked else "0100010",
            "0011100" if liked else "0010100",
            "0001000",
        )
        for row, line_ in enumerate(rows):
            for col, pixel in enumerate(line_):
                if pixel == "1":
                    ellipse(5.9 + col * 5.4, 8 + row * 5.4, 3.8, 3.8, filled=True)


    elif kind in ("lyrics", "lyrics_off"):

        line(9.5, 15, 25.5, 15)
        line(9.5, 22, 23.5, 22)
        line(9.5, 29, 19.5, 29)

        line(32, 12.5, 32, 29)
        line(32, 12.5, 39, 10.5)
        line(39, 10.5, 39, 25)

        ellipse(27.5, 27, 6.5, 5, filled=True)
        ellipse(35.5, 23, 6.5, 5, filled=True)

        if kind == "lyrics_off":
            line(8.5, 8.5, 41, 41, width=2.4)


    elif kind in ("wifi", "wifi_off"):

        wifi_arcs = [
            (
                (6.5, 16.5),
                (24, 2.5),
                (41.5, 16.5),
            ),
            (
                (12, 22),
                (24, 13),
                (36, 22),
            ),
            (
                (17.5, 27.5),
                (24, 22.5),
                (30.5, 27.5),
            ),
        ]

        for start, control, end in wifi_arcs:

            arc = QPainterPath()
            arc.moveTo(*start)
            arc.quadTo(*control, *end)

            painter.setPen(pen())
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(arc)

        ellipse(22.2, 31.5, 3.6, 3.6, filled=True)

        if kind == "wifi_off":
            line(9, 9, 39, 39, width=2.4)


    elif kind in ("bluetooth", "bluetooth_off"):

        line(24, 7, 24, 41)

        path([
            (24, 7),
            (34, 16),
            (24, 24),
            (34, 32),
            (24, 41),
        ])

        path([
            (14, 14),
            (24, 24),
            (14, 34),
        ])

        if kind == "bluetooth_off":
            line(10, 10, 38, 38, width=2.4)


    elif kind in ("mute", "unmute"):

        speaker()

        if kind == "mute":

            line(30, 19, 39, 29, width=2.4)
            line(39, 19, 30, 29, width=2.4)

        else:

            wave1 = QPainterPath()
            wave1.moveTo(29, 18)
            wave1.quadTo(36, 24, 29, 30)

            painter.setPen(pen())
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(wave1)

            wave2 = QPainterPath()
            wave2.moveTo(33, 13.5)
            wave2.quadTo(44, 24, 33, 34.5)

            painter.setPen(pen())
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(wave2)


    elif kind in ("battery", "battery_charging"):
        painter.setPen(pen(2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(7, 15, 32, 18), 3, 3)
        painter.drawRoundedRect(QRectF(39, 20, 3, 8), 1, 1)

        if kind == "battery_charging":
            polygon([
                (25, 16),
                (18, 25),
                (23, 25),
                (21, 32),
                (30, 21),
                (25, 21),
            ])


    elif kind == "power":

        power_ring = QPainterPath()

        power_ring.moveTo(15.2, 15.2)

        power_ring.cubicTo(
            10.0, 20.4,
            10.1, 29.0,
            15.5, 34.1
        )

        power_ring.cubicTo(
            20.2, 38.6,
            27.8, 38.6,
            32.5, 34.1
        )

        power_ring.cubicTo(
            37.9, 29.0,
            38.0, 20.4,
            32.8, 15.2
        )

        painter.setPen(pen())
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(power_ring)

        line(24, 7.5, 24, 23.5)

    elif kind == "close":

        line(16, 16, 32, 32, width=2.6)
        line(32, 16, 16, 32, width=2.6)


    painter.restore()
    painter.end()

    return QIcon(pixmap)



def rounded(pixmap, radius):

    result = QPixmap(pixmap.size())
    result.fill(Qt.transparent)

    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)

    clip = QPainterPath()

    clip.addRoundedRect(
        QRectF(result.rect()),
        radius,
        radius
    )

    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, pixmap)

    painter.end()

    return result
