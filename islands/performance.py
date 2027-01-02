"""Performance island: gauges, network speed, busiest apps and PC details."""

import os
import threading
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from core.base import BaseIsland
from core.logging_config import get_logger

try:
    import psutil
except ImportError:  # the island then explains what to install
    psutil = None

logger = get_logger(__name__)

WIDTH, HEIGHT = 340, 516
GOOD, BUSY, HIGH = QColor("#8ee6c4"), QColor("#ffc857"), QColor("#ff6b6b")
COLUMNS, ROWS = 33, 6  # the CPU history dot matrix
OPEN_MS, CLOSED_MS = 1000, 5000
WARN, CRITICAL = 80, 92  # averages that colour the closed pill


def level_color(percent):
    return HIGH if percent >= 90 else BUSY if percent >= 70 else GOOD


def rate_text(bytes_per_second):
    value = float(bytes_per_second)
    for unit in ("B/s", "KB/s", "MB/s"):
        if value < 1024:
            digits = 0 if value >= 100 or unit == "B/s" else 1
            return f"{value:.{digits}f} {unit}"
        value /= 1024
    return f"{value:.1f} GB/s"


def uptime_text(seconds):
    minutes = int(seconds // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    return f"Up {days}d {hours}h" if days else f"Up {hours}h {minutes}m"


def top_apps(count=3):
    """The busiest apps, with all processes of one name added together."""
    cores = psutil.cpu_count() or 1
    apps = {}
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        name, memory = process.info["name"], process.info["memory_info"]
        if not name or process.info["pid"] == 0:
            continue
        try:
            cpu = process.cpu_percent() / cores
        except psutil.Error:
            continue
        total = apps.setdefault(name, [0.0, 0])
        total[0] += cpu
        total[1] += memory.rss if memory else 0
    ranked = sorted(apps.items(), key=lambda a: (round(a[1][0]), a[1][1]), reverse=True)
    return [(name, cpu, memory) for name, (cpu, memory) in ranked[:count]]


def own_usage(processes):
    """Memory and CPU used by Lyrical and the windows it started."""
    main = processes.setdefault(os.getpid(), psutil.Process())
    try:
        family = [main] + main.children(recursive=True)
    except psutil.Error:
        family = [main]
    memory = cpu = 0
    for process in family:
        process = processes.setdefault(process.pid, process)
        try:
            memory += process.memory_info().rss
            cpu += process.cpu_percent()
        except psutil.Error:
            continue
    return memory, cpu / (psutil.cpu_count() or 1)


class Monitor:
    def __init__(self):
        self.history = deque([0.0] * COLUMNS, maxlen=COLUMNS)
        self.recent = deque(maxlen=3)  # (cpu, memory) for the warning
        self.cpu = self.memory = self.up = self.down = 0.0
        self.memory_text = ""
        self.apps = []
        self.process_count = 0
        self.own_memory = self.own_cpu = 0
        self.battery_text = "…"
        self.sent = self.received = 0
        self._own = {}
        self._net = None
        self._scan = None
        if psutil is not None:
            psutil.cpu_percent()  # the first reading is always zero

    def sample(self):
        """Cheap figures; safe to read on the interface thread."""
        if psutil is None:
            return
        self.cpu = psutil.cpu_percent()
        memory = psutil.virtual_memory()
        self.memory = memory.percent
        self.memory_text = (f"{(memory.total - memory.available) / 2**30:.1f}"
                            f" / {memory.total / 2**30:.0f} GB")
        self.recent.append((self.cpu, self.memory))
        counters, now = psutil.net_io_counters(), time.monotonic()
        if counters is not None:
            if self._net is not None:
                before, then = self._net
                span = max(0.1, now - then)
                self.up = max(0, counters.bytes_sent - before.bytes_sent) / span
                self.down = max(0, counters.bytes_recv - before.bytes_recv) / span
            self._net = (counters, now)
            self.sent, self.received = counters.bytes_sent, counters.bytes_recv
        self.history.append(self.cpu)

    def details(self):
        """Battery and Lyrical's own usage, read only while open."""
        if psutil is None:
            return
        self.own_memory, self.own_cpu = own_usage(self._own)
        battery = psutil.sensors_battery()
        if battery is None:
            self.battery_text = "No battery"
        elif battery.power_plugged:
            self.battery_text = f"{battery.percent:.0f}% · plugged in"
        elif battery.secsleft and battery.secsleft > 0:
            hours, minutes = divmod(int(battery.secsleft) // 60, 60)
            self.battery_text = f"{battery.percent:.0f}% · {hours}h {minutes}m left"
        else:
            self.battery_text = f"{battery.percent:.0f}% · on battery"

    def scan_apps(self):
        """Listing every process is slow, so do it on a background thread."""
        if psutil is None or (self._scan is not None and self._scan.is_alive()):
            return

        def work():
            try:
                self.apps = top_apps()
                self.process_count = len(psutil.pids())
            except Exception:
                logger.warning("Could not list processes", exc_info=True)

        self._scan = threading.Thread(target=work, daemon=True)
        self._scan.start()

    def warning(self):
        """0 when fine, 1 when busy for a while, 2 when nearly full."""
        if len(self.recent) < self.recent.maxlen:
            return 0
        worst = max(sum(values) / len(values) for values in zip(*self.recent))
        return 2 if worst >= CRITICAL else 1 if worst >= WARN else 0


def size_text(amount):
    return (f"{amount / 2**30:.1f} GB" if amount >= 2**30
            else f"{amount / 2**20:.0f} MB")


class _Panel(QWidget):
    def __init__(self, parent, island):
        super().__init__(parent)
        self.island = island

    def _text(self, painter, rect, text, size=11, alpha=255, align=Qt.AlignLeft, bold=False):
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
        data, width = self.island.monitor, self.width() - 28
        self._text(painter, QRectF(18, 10, 200, 22), "Performance", 15, bold=True)
        if psutil is None:
            self._text(painter, QRectF(18, 60, width, 40),
                       "Install psutil to see system figures.", 12, 200)
            return
        self._text(painter, QRectF(18, 10, width - 8, 22),
                   uptime_text(time.time() - psutil.boot_time()), 11, 160, Qt.AlignRight)

        half = (width - 8) / 2
        cores = psutil.cpu_count() or 1
        self._gauge(painter, QRectF(14, 40, half, 124), "CPU", data.cpu,
                    f"{cores} thread{'s' if cores != 1 else ''}")
        self._gauge(painter, QRectF(22 + half, 40, half, 124), "Memory", data.memory,
                    data.memory_text)

        history = QRectF(14, 172, width, 72)
        self._card(painter, history)
        self._text(painter, QRectF(26, 178, 120, 14), "CPU history", 11, 170)
        self._text(painter, QRectF(170, 178, width - 168, 14),
                   f"Peak {max(data.history):.0f}%", 11, 170, Qt.AlignRight)
        painter.setPen(Qt.NoPen)
        step = (width - 24) / COLUMNS
        for column, value in enumerate(data.history):
            lit = max(1, round(value / 100 * ROWS)) if value else 0
            for row in range(ROWS):
                painter.setBrush(level_color(value) if row < lit
                                 else QColor(255, 255, 255, 34))
                painter.drawEllipse(
                    QPointF(26 + step * (column + 0.5), 236 - row * 7.5), 2.4, 2.4)

        for index, (title, speed, total) in enumerate((
                ("↓ Download", data.down, data.received),
                ("↑ Upload", data.up, data.sent))):
            card = QRectF(14 + index * (half + 8), 252, half, 60)
            self._card(painter, card)
            self._text(painter, card.adjusted(12, 5, -8, -38), title, 11, 170)
            self._text(painter, card.adjusted(12, 21, -8, -18), rate_text(speed), 15,
                       bold=True)
            self._text(painter, card.adjusted(12, 41, -8, -3),
                       f"{size_text(total)} since startup", 10, 140)

        apps = QRectF(14, 320, width, 104)
        self._card(painter, apps)
        self._text(painter, QRectF(26, 326, 120, 18), "Top apps", 12, 200, bold=True)
        self._text(painter, QRectF(190, 326, 52, 18), "CPU", 10, 140, Qt.AlignRight)
        self._text(painter, QRectF(248, 326, 66, 18), "Memory", 10, 140, Qt.AlignRight)
        if not data.apps:
            self._text(painter, QRectF(26, 348, width - 24, 20), "Measuring…", 11, 150)
        for row, (name, cpu, memory) in enumerate(data.apps):
            y = 347 + row * 24
            label = painter.fontMetrics().elidedText(
                name.removesuffix(".exe"), Qt.ElideRight, 150)
            self._text(painter, QRectF(26, y, 160, 22), label, 12)
            self._text(painter, QRectF(190, y, 52, 22), f"{cpu:.0f}%", 11, 220, Qt.AlignRight)
            self._text(painter, QRectF(248, y, 66, 22), size_text(memory), 11, 220,
                       Qt.AlignRight)

        info = QRectF(14, 432, width, 72)
        self._card(painter, info)
        rows = (
            ("Battery", data.battery_text),
            ("Lyrical", f"{size_text(data.own_memory)} · {data.own_cpu:.1f}% CPU"),
            ("Processes", str(data.process_count or "…")),
        )
        for row, (title, value) in enumerate(rows):
            line = QRectF(26, 439 + row * 20, width - 24, 18)
            self._text(painter, line, title, 11, 170)
            self._text(painter, line, value, 11, 230, Qt.AlignRight)


class PerformanceIsland(BaseIsland):

    def __init__(self, island_id, config):
        config.setdefault("background_mode", "cover")
        self.content_w, self.content_h = WIDTH, HEIGHT
        self.monitor = Monitor()
        self.panel = None
        self.level = 0
        self.watching = False
        self._ticks = 0
        super().__init__(island_id, "performance", config)
        self.sample_timer = QTimer(self)
        self.sample_timer.timeout.connect(self._sample)
        self.sample_timer.start(CLOSED_MS)  # slow checks for the pill warning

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
        level = self.monitor.warning() if not self.watching else self.level
        if level != self.level:
            self.level = level
            self.update()
        if self.watching:
            self._ticks += 1
            self.monitor.details()
            if self._ticks == 1 or self._ticks % 5 == 0:  # the slow part
                self.monitor.scan_apps()
            self.panel.update()

    def tick(self):
        super().tick()
        # Start measuring only once the opening animation has finished, so
        # that reading system figures cannot make it stutter.
        watching = self.is_open and self.isVisible() and self.expand >= 0.999
        if watching != self.watching:
            self.watching = watching
            self._ticks = 0
            if watching:
                self.monitor._net = None  # a long gap would skew the speed
            self.sample_timer.start(OPEN_MS if watching else CLOSED_MS)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.level or self.expand > 0.05:
            return
        rect, radius = self.shape()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(HIGH if self.level == 2 else BUSY)
        painter.drawRoundedRect(rect, radius, radius)
