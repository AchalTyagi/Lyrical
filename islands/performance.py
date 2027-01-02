"""Performance island: CPU, memory, network and disk at a glance."""

import os
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from core.base import BaseIsland

try:
    import psutil
except ImportError:  # the island then explains what to install
    psutil = None

GOOD, BUSY, HIGH = QColor("#8ee6c4"), QColor("#ffc857"), QColor("#ff6b6b")
COLUMNS, ROWS = 33, 6  # the CPU history dot matrix


def level_color(percent):
    return HIGH if percent >= 90 else BUSY if percent >= 70 else GOOD


def rate_text(bytes_per_second):
    value = float(bytes_per_second)
    for unit in ("B/s", "KB/s", "MB/s"):
        if value < 1024:
            return f"{value:.0f} {unit}" if value >= 100 or unit == "B/s" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB/s"


class Monitor:
    """Reads system figures. Only called while the island is open."""

    def __init__(self):
        self.history = deque([0.0] * COLUMNS, maxlen=COLUMNS)
        self.cpu = self.memory = self.disk = 0.0
        self.memory_text = self.disk_text = ""
        self.up = self.down = 0.0
        self._net = None

    def reset(self):
        """Start fresh measurements after a pause."""
        self._net = None
        if psutil is not None:
            psutil.cpu_percent()
            self.sample(first=True)

    def sample(self, first=False):
        if psutil is None:
            return
        if not first:
            self.cpu = psutil.cpu_percent()
            self.history.append(self.cpu)
        memory = psutil.virtual_memory()
        self.memory = memory.percent
        self.memory_text = f"{(memory.total - memory.available) / 2**30:.1f} of {memory.total / 2**30:.0f} GB"
        root = os.environ.get("SystemDrive", "") + os.sep
        disk = psutil.disk_usage(root)
        self.disk = disk.percent
        self.disk_text = f"{disk.free / 2**30:.0f} GB free of {disk.total / 2**30:.0f} GB"
        counters = psutil.net_io_counters()
        now = time.monotonic()
        if counters is not None:
            if self._net is not None:
                before, then = self._net
                span = max(0.1, now - then)
                self.up = max(0, counters.bytes_sent - before.bytes_sent) / span
                self.down = max(0, counters.bytes_recv - before.bytes_recv) / span
            self._net = (counters, now)


class _Panel(QWidget):
    def __init__(self, parent, island):
        super().__init__(parent)
        self.island = island

    def _text(self, painter, rect, text, size, alpha=255, align=Qt.AlignLeft, bold=False):
        color = QColor(self.island.text_color or "#ffffff")
        color.setAlpha(alpha)
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(QFont.DemiBold if bold else QFont.Normal)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(rect, int(align | Qt.AlignVCenter), text)

    def _card(self, painter, rect):
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1))
        painter.setBrush(QColor(255, 255, 255, 20))
        painter.drawRoundedRect(rect, 18, 18)

    def _gauge(self, painter, card, title, percent, detail):
        self._card(painter, card)
        ring = QRectF(card.center().x() - 34, card.top() + 28, 68, 68)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 40), 7, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(ring, 225 * 16, -270 * 16)
        painter.setPen(QPen(level_color(percent), 7, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(ring, 225 * 16, int(-270 * 16 * min(percent, 100) / 100))
        self._text(painter, QRectF(card.left(), card.top() + 8, card.width(), 16),
                   title, 12, 190, Qt.AlignHCenter, True)
        self._text(painter, ring, f"{percent:.0f}%", 18, 255, Qt.AlignHCenter, True)
        self._text(painter, QRectF(card.left(), card.bottom() - 22, card.width(), 16),
                   detail, 11, 170, Qt.AlignHCenter)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        data = self.island.monitor
        width = self.width() - 28
        self._text(painter, QRectF(14, 10, width, 22), "Performance", 15, 255,
                   Qt.AlignHCenter, True)
        if psutil is None:
            self._text(painter, QRectF(14, 60, width, 40),
                       "Install psutil to see system figures.", 12, 200, Qt.AlignHCenter)
            return
        half = (width - 8) / 2
        cores = psutil.cpu_count() or 1
        self._gauge(painter, QRectF(14, 40, half, 124), "CPU", data.cpu, f"{cores} thread{'s' if cores != 1 else ''}")
        self._gauge(painter, QRectF(22 + half, 40, half, 124), "Memory", data.memory,
                    data.memory_text)

        history = QRectF(14, 172, width, 72)
        self._card(painter, history)
        self._text(painter, QRectF(26, 178, 120, 14), "CPU history", 11, 170)
        painter.setPen(Qt.NoPen)
        step = (width - 24) / COLUMNS
        for column, value in enumerate(data.history):
            lit = round(value / 100 * ROWS) if value else 0
            for row in range(ROWS):
                on = row < max(lit, 1 if value else 0)
                painter.setBrush(level_color(value) if on else QColor(255, 255, 255, 34))
                painter.drawEllipse(QPointF(26 + step * (column + 0.5), 236 - row * 7.5), 2.4, 2.4)

        for index, (title, value) in enumerate((("↓ Download", data.down), ("↑ Upload", data.up))):
            card = QRectF(14 + index * (half + 8), 252, half, 46)
            self._card(painter, card)
            self._text(painter, card.adjusted(12, 5, -8, -24), title, 11, 170)
            self._text(painter, card.adjusted(12, 21, -8, -4), rate_text(value), 15, 255,
                       Qt.AlignLeft, True)

        disk = QRectF(14, 306, width, 46)
        self._card(painter, disk)
        self._text(painter, disk.adjusted(12, 5, -12, -24), "Disk", 11, 170)
        self._text(painter, disk.adjusted(12, 5, -12, -24), data.disk_text, 11, 200, Qt.AlignRight)
        painter.setPen(Qt.NoPen)
        bar = QRectF(26, 334, width - 24, 6)
        painter.setBrush(QColor(255, 255, 255, 40))
        painter.drawRoundedRect(bar, 3, 3)
        painter.setBrush(level_color(data.disk))
        painter.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * data.disk / 100, 6), 3, 3)


class PerformanceIsland(BaseIsland):

    def __init__(self, island_id, config):
        config.setdefault("background_mode", "cover")
        self.content_w = 340
        self.content_h = 366
        self.monitor = Monitor()
        self.panel = None
        super().__init__(island_id, "performance", config)
        self.sample_timer = QTimer(self)
        self.sample_timer.setInterval(1000)
        self.sample_timer.timeout.connect(self._sample)

    def build(self):
        super().build()
        self.panel = _Panel(self.content, self)
        self.panel.setGeometry(0, 0, self.content_w, self.content_h)

    def apply_text_color(self, name):
        self.text_color = name
        if self.panel is not None:
            self.panel.update()

    def _sample(self):
        self.monitor.sample()
        self.panel.update()

    def tick(self):
        super().tick()
        # Measure only while someone can see the figures.
        watching = self.is_open and self.isVisible()
        if watching and not self.sample_timer.isActive():
            self.monitor.reset()
            self.sample_timer.start()
            self.panel.update()
        elif not watching and self.sample_timer.isActive():
            self.sample_timer.stop()
