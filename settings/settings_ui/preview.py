"""Animated live preview of the islands and the lyrics box."""

from PySide6.QtCore import QElapsedTimer, QRectF, Qt, QTime, QTimer
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

from core.base import HEIGHT, SPEEDS, WIDTH
from core.layout import closed_row
from .face_gallery import FACE_H, FACE_W, render_face
from .theme import COLORS

SAMPLE_LINES = (
    "Your lyrics will look like this",
    "Each new line rises into place",
    "Change a setting and watch it here",
)

DESKTOP_COLOR = "#0f5fa8"
TASKBAR_HEIGHT = 28
MIN_PILL_HEIGHT = 18
# Sample desktop icons, listed top to bottom: (label, kind, color).
DESKTOP_ICONS = (
    ("This PC", "pc", "#4cc2ff"),
    ("Recycle Bin", "bin", "#dfe7ee"),
    ("Documents", "folder", "#ffca4b"),
    ("Music", "music", "#e8618c"),
)


def draw_icon(painter, rect, kind, color):
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    x, y, s = rect.left(), rect.top(), rect.width()
    if kind == "pc":
        painter.drawRoundedRect(QRectF(x, y + s * 0.08, s, s * 0.64), 2, 2)
        painter.drawRect(QRectF(x + s * 0.4, y + s * 0.72, s * 0.2, s * 0.14))
        painter.drawRect(QRectF(x + s * 0.22, y + s * 0.86, s * 0.56, s * 0.08))
    elif kind == "bin":
        painter.drawRect(QRectF(x + s * 0.15, y + s * 0.12, s * 0.7, s * 0.1))
        painter.drawRoundedRect(QRectF(x + s * 0.22, y + s * 0.28, s * 0.56, s * 0.68), 2, 2)
    elif kind == "folder":
        painter.drawRoundedRect(QRectF(x, y + s * 0.12, s * 0.46, s * 0.3), 2, 2)
        painter.drawRoundedRect(QRectF(x, y + s * 0.26, s, s * 0.62), 2, 2)
    else:
        painter.drawRoundedRect(rect, s * 0.2, s * 0.2)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI Symbol", max(4, int(s * 0.45))))
        painter.drawText(rect, Qt.AlignCenter, "♪")


def draw_desktop_icons(painter, area, height):
    """A single column of icons down the left side of the desktop."""
    cell = (height - 12) / len(DESKTOP_ICONS)
    size = min(32.0, cell * 0.55)
    width = max(size * 2.4, 12.0)
    for index, (label, kind, color) in enumerate(DESKTOP_ICONS):
        x = area.left() + 8
        y = area.top() + 8 + index * cell
        draw_icon(painter, QRectF(x + (width - size) / 2, y, size, size), kind, color)
        if size >= 20:  # labels are unreadable on the tiny lyrics-page screen
            painter.setPen(QColor("#ffffff"))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(QRectF(x - 6, y + size + 1, width + 12, 16),
                             Qt.AlignHCenter | Qt.AlignTop, label)


def draw_taskbar(painter, area, height):
    """Centered Start button and pinned apps, with the time on the right."""
    bar = QRectF(area.left(), area.bottom() - height, area.width(), height)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(32, 32, 32, 235))
    painter.drawRect(bar)
    icon = height * 0.55
    step = icon * 1.6
    x = bar.center().x() - step * 2.5
    top = bar.center().y() - icon / 2
    painter.setBrush(QColor("#4cc2ff"))
    tile = icon / 2 - 0.5
    for dx in (0, icon / 2 + 0.5):
        for dy in (0, icon / 2 + 0.5):
            painter.drawRect(QRectF(x + dx, top + dy, tile, tile))
    for index, color in enumerate(("#ffca4b", "#3aa0f3", "#6ccb5f", "#e8e8e8"), 1):
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(x + index * step, top, icon, icon), 2, 2)
    painter.setFont(QFont("Segoe UI", max(4, int(height * 0.3))))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(bar.adjusted(0, 0, -8, 0), Qt.AlignRight | Qt.AlignVCenter,
                     QTime.currentTime().toString("h:mm AP"))


def draw_desktop(painter, area, radius, taskbar):
    """A solid wallpaper, desktop icons and a Windows taskbar."""
    clip = QPainterPath()
    clip.addRoundedRect(area, radius, radius)
    painter.save()
    painter.setClipPath(clip)
    painter.fillRect(area, QColor(DESKTOP_COLOR))
    draw_desktop_icons(painter, area, area.height() - taskbar)
    draw_taskbar(painter, area, taskbar)
    painter.restore()


def open_size(cfg):
    """Open size of an island, using the same rules as the island classes."""
    kind = cfg.get("type")
    if kind == "music":
        return WIDTH, HEIGHT
    if kind == "clock":
        return cfg.get("open_width", 260), cfg.get("open_height", 180)
    if kind == "system":
        return (max(cfg.get("open_width", 340), 360),
                max(cfg.get("open_height", 140), 350))
    if kind == "shortcuts":
        rows = max(1, (len(cfg.get("apps", [])) + len(cfg.get("folders", [])) + 5) // 5)
        return cfg.get("open_width", 360), 54 + rows * 68 + (rows - 1) * 6
    return cfg.get("open_width", 360), cfg.get("open_height", 340)


def island_colors(cfg):
    mode = cfg.get("background_mode", "black")
    if mode == "solid":
        top = bottom = cfg.get("color", "#0a0a0c")
    elif mode == "gradient":
        top, bottom = cfg.get("color_top", "#0a0a0c"), cfg.get("color_bottom", "#0a0a0c")
    elif mode == "cover":
        top, bottom = "#5b3a78", "#1d2b4f"
    else:
        top = bottom = "#0a0a0c"
    colors = [QColor(top), QColor(bottom)]
    for color in colors:
        color.setAlpha(round(cfg.get("opacity", 98) * 2.55))
    return colors


def approach(now, target, amount=0.25):
    """Ease a number toward its target and snap when close."""
    if abs(target - now) < 0.5:
        return target
    return now + (target - now) * amount


def mix(now, target, amount=0.2):
    values = []
    for a, b in zip(now.getRgb(), target.getRgb()):
        step = int((b - a) * amount)
        values.append(a + (step or (b > a) - (b < a)))
    return QColor(*values)


class LivePreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(560, 315)
        self.setMouseTracking(True)
        self.data = {}
        self.mode = "lyrics"
        self.selected = None
        self.states = {}
        self.hovered = None
        self.away = QElapsedTimer()
        self.line = 0
        self.fade = 1.0
        self.box_pos = None
        self.clock = QElapsedTimer()
        self.clock.start()

        controls = QHBoxLayout(self)
        controls.setContentsMargins(10, 10, 10, TASKBAR_HEIGHT + 8)
        controls.setAlignment(Qt.AlignBottom | Qt.AlignRight)
        self.open_button = QPushButton("Open")
        self.play_button = QPushButton("▶ Play")
        for button in (self.open_button, self.play_button):
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.toggled.connect(lambda _: self._wake())
            controls.addWidget(button)
        self.play_button.toggled.connect(lambda _: self.clock.restart())

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)


    def set_settings(self, data):
        self.data = data
        self._wake()

    def set_mode(self, mode, selected=None):
        self.mode, self.selected = mode, selected
        for button in (self.open_button, self.play_button):
            button.setVisible(mode == "islands")
            button.setChecked(False)
        self.hovered = None
        self._wake()

    def _wake(self):
        if self.isVisible() and not self.timer.isActive():
            self.timer.start(16)
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._wake()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def mouseMoveEvent(self, event):
        ordered = sorted(
            self.states.items(), key=lambda item: -item[1]["expand"]
        )
        hit = next(
            (key for key, s in ordered
             if s.get("rect") and s["rect"].adjusted(-6, 0, 6, 8).contains(event.position())),
            None,
        )
        if hit:
            self.hovered = hit
            self.away.invalidate()
        elif self.hovered and not self.away.isValid():
            self.away.start()
        self._wake()

    def leaveEvent(self, event):
        if self.hovered and not self.away.isValid():
            self.away.start()
        self._wake()


    def _screen(self):
        return QApplication.primaryScreen().availableGeometry()

    def _scale(self):
        return min((self.width() - 16) / self._screen().width(),
                   (self.height() - 16 - TASKBAR_HEIGHT) / 400)

    def _targets(self):
        """Where every island is heading, in real screen pixels."""
        islands = self.data.get("islands", [])
        active = [c for c in islands if c.get("enabled", True)]
        row = closed_row(
            [(c.get("position", "center"), c.get("type"),
              max(1, int(c.get("closed_width", 160)))) for c in active],
            0, self._screen().width(),
        )
        placed = {c["id"]: slot for c, slot in zip(active, row)}
        music_radius = next(
            (c.get("radius", 36) for c in islands if c.get("type") == "music"), 36
        )
        result = {}
        for cfg in islands:
            left, width = placed.get(cfg["id"], (None, None))
            w, h = open_size(cfg)
            top, bottom = island_colors(cfg)
            if left is None:
                top.setAlpha(0)
                bottom.setAlpha(0)
            radius = cfg.get("radius", 36)
            result[cfg["id"]] = {
                "cfg": cfg,
                "center": None if left is None else left + width / 2,
                "cw": width, "ch": cfg.get("closed_height", 8), "ow": w, "oh": h,
                "gap": cfg.get("top_gap", 0), "radius": radius,
                "open_radius": radius if cfg.get("type") == "music" else music_radius,
                "top": top, "bottom": bottom,
            }
        return result

    def _wanted_open(self):
        if self.open_button.isChecked():
            return self.selected
        if self.play_button.isChecked():
            return self.selected if self.clock.elapsed() % 2400 < 1400 else None
        if self.hovered and self.away.isValid():
            cfg = self.states.get(self.hovered, {}).get("cfg", {})
            if self.away.elapsed() > cfg.get("delay", 330):
                self.hovered = None
                self.away.invalidate()
        return self.hovered

    def _tick(self):
        if self.mode == "lyrics":
            self._tick_lyrics()
            return
        moving = False
        wanted = self._wanted_open()
        for key, goal in self._targets().items():
            state = self.states.get(key)
            if state is None:
                state = dict(goal, expand=0.0)
                state["center"] = goal["center"] or self._screen().width() / 2
                state["cw"] = goal["cw"] or goal["cfg"].get("closed_width", 160)
                self.states[key] = state
            state["cfg"] = goal["cfg"]
            for name in ("center", "cw", "ch", "ow", "oh", "gap", "radius", "open_radius"):
                if goal[name] is None:
                    continue
                new = approach(state[name], goal[name])
                moving = moving or new != state[name]
                state[name] = new
            for name in ("top", "bottom"):
                new = mix(state[name], goal[name])
                moving = moving or new != state[name]
                state[name] = new
            busy = any(
                other["expand"] > 0
                for other_key, other in self.states.items() if other_key != key
            )
            target = 1.0 if (
                key == wanted and goal["center"] is not None and not busy
            ) else 0.0
            if state["expand"] != target:
                speed = SPEEDS.get(goal["cfg"].get("speed", "normal"), 0.22)
                state["expand"] += (target - state["expand"]) * speed
                if abs(target - state["expand"]) < 0.005:
                    state["expand"] = target
                moving = True
        self.update()
        if not (moving or self.play_button.isChecked() or self.away.isValid()):
            self.timer.stop()

    def _tick_lyrics(self):
        if self.clock.elapsed() > 2400:
            self.clock.restart()
            self.line = (self.line + 1) % len(SAMPLE_LINES)
            self.fade = 0.0
        self.fade = min(1.0, self.fade + 0.045)
        goal = self._box_position()
        if self.box_pos is None:
            self.box_pos = goal
        self.box_pos = tuple(approach(a, b) for a, b in zip(self.box_pos, goal))
        self.update()


    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.Antialiasing | QPainter.TextAntialiasing
            | QPainter.SmoothPixmapTransform
        )
        frame = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.mode == "lyrics":
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(COLORS["surface"]))
            painter.drawRoundedRect(frame, 12, 12)
        else:
            draw_desktop(painter, frame, 8, TASKBAR_HEIGHT)
        if self.mode == "lyrics":
            self._paint_lyrics(painter)
        else:
            self._paint_islands(painter)

    def _caption(self, painter, text):
        painter.setFont(QFont("Segoe UI", 8))
        width = min(painter.fontMetrics().horizontalAdvance(text) + 16,
                    self.width() - 290)
        pill = QRectF(100, self.height() - TASKBAR_HEIGHT - 30, width, 22)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 160))
        painter.drawRoundedRect(pill, 6, 6)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(pill.adjusted(8, 0, -8, 0),
                         Qt.AlignLeft | Qt.AlignVCenter, text)

    def _paint_islands(self, painter):
        scale = self._scale()
        screen_w = self._screen().width()
        left = (self.width() - screen_w * scale) / 2
        note = "Top of your screen · hover an island to open it"
        order = sorted(self.states.items(), key=lambda item: item[1]["expand"])
        for key, s in order:
            e = s["expand"]
            w = s["cw"] + (s["ow"] - s["cw"]) * e
            h = s["ch"] + (s["oh"] - s["ch"]) * e
            open_now = e > 0.005
            # Thin closed pills are drawn taller so they stay easy to see.
            drawn = max(h * scale, MIN_PILL_HEIGHT)
            radius = min(
                (s["open_radius"] if open_now else s["radius"]) * scale,
                drawn, w * scale / 2,
            )
            x = left + (s["center"] - w / 2) * scale
            visible = QRectF(x, 8 + s["gap"] * scale, w * scale, drawn)
            s["rect"] = visible if s["top"].alpha() else None
            shape = QRectF(visible)
            r = radius
            if s["gap"] < 0.5:
                shape.setTop(visible.top() - r)
            path = QPainterPath()
            path.addRoundedRect(shape, r, r)
            gradient = QLinearGradient(visible.topLeft(), visible.bottomRight())
            gradient.setColorAt(0, s["top"])
            gradient.setColorAt(1, s["bottom"])
            painter.save()
            painter.setClipRect(QRectF(0, 8, self.width(), self.height()))
            painter.fillPath(path, gradient)
            painter.restore()
            if key == self.selected and s["top"].alpha():
                note = (f"Closed {int(s['cfg'].get('closed_width', 160))} × "
                        f"{int(s['cfg'].get('closed_height', 8))} px · "
                        f"open {int(s['ow'])} × {int(s['oh'])} px")
            content = max(0.0, (e - 0.55) / 0.45)
            if content and s["top"].alpha():
                painter.save()
                painter.setOpacity(content)
                self._paint_content(painter, s["cfg"], visible, scale)
                painter.restore()
        self._caption(painter, note)

    def _paint_content(self, painter, cfg, rect, scale):
        """A simplified sketch of what each open island contains."""
        color = QColor(cfg.get("text_color", "#ffffff"))
        kind = cfg.get("type")
        if kind == "clock":
            face = render_face(cfg.get("clock_face", "digital"), color.name())
            fit = min(rect.width() / FACE_W, rect.height() / FACE_H)
            target = QRectF(0, 0, FACE_W * fit, FACE_H * fit)
            target.moveCenter(rect.center())
            painter.drawPixmap(target, face, QRectF(face.rect()))
            return
        area = rect.adjusted(16 * scale, 14 * scale, -16 * scale, -14 * scale)
        painter.setPen(color)
        painter.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        painter.drawText(area, Qt.AlignTop | Qt.AlignHCenter, kind.title())
        painter.setPen(Qt.NoPen)
        soft = QColor(color)
        soft.setAlpha(60)
        painter.setBrush(soft)
        if kind == "shortcuts":
            for i in range(len(cfg.get("apps", [])) + 1):
                painter.drawRoundedRect(QRectF(
                    area.left() + (i % 5) * 62 * scale,
                    area.top() + 18 + (i // 5) * 62 * scale,
                    46 * scale, 46 * scale), 3, 3)
            return
        for i in range(3):
            painter.drawRoundedRect(QRectF(
                area.left(), area.top() + 20 + i * area.height() * 0.24,
                area.width(), area.height() * 0.16), 3, 3)

    def _box_position(self):
        screen = self._screen()
        d = self.data
        w, h = d.get("box_width", 900), d.get("box_height", 140)
        x = (screen.width() - w) / 2
        mode = d.get("box_position", "bottom")
        if mode == "custom" and d.get("custom_x") is not None:
            return d["custom_x"] - screen.left(), d["custom_y"] - screen.top()
        if mode == "top":
            return x, 40
        if mode == "center":
            return x, (screen.height() - h) / 2
        return x, screen.height() - h - 20

    def _paint_lyrics(self, painter):
        d = self.data
        screen = self._screen()
        w, h = d.get("box_width", 900), d.get("box_height", 140)
        k = min(self.width() * 0.3 / screen.width(), 150 / screen.height())
        mini = QRectF(16, 24, screen.width() * k, screen.height() * k)
        draw_desktop(painter, mini, 4, max(5.0, mini.height() * 0.07))
        if not d.get("box_enabled", True):
            self._caption(painter, "Lyrics box is off")
            return
        if self.box_pos:
            painter.setBrush(QColor(COLORS["accent"]))
            painter.drawRect(QRectF(mini.left() + self.box_pos[0] * k,
                                    mini.top() + self.box_pos[1] * k, w * k, h * k))
        area = QRectF(mini.right() + 20, 16, self.width() - mini.right() - 36,
                      self.height() - 48)
        fit = min(1.0, area.width() / max(1, w), area.height() / max(1, h))
        box = QRectF(0, 0, w * fit, h * fit)
        box.moveCenter(area.center())
        solid = d.get("background_mode") == "solid"
        gradient = QLinearGradient(box.topLeft(), box.bottomRight())
        for stop, key, fallback in ((0, "solid_top", "#5b3a78"),
                                    (1, "solid_bottom", "#1d2b4f")):
            color = QColor(d.get(key, fallback) if solid else fallback)
            color.setAlpha(int(d.get("opacity", 220)))
            gradient.setColorAt(stop, color)
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(box, 20 * fit, 20 * fit)
        font = QFont(d.get("font_family", "Georgia"))
        font.setPointSizeF(max(6.0, d.get("font_size", 20) * fit))
        font.setBold(d.get("font_bold", False))
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, int(255 * self.fade)))
        rise = (1 - self.fade) * 14 * fit
        painter.drawText(box.adjusted(12, rise, -12, rise),
                         Qt.AlignCenter | Qt.TextWordWrap, SAMPLE_LINES[self.line])
        self._caption(painter, f"Lyrics box {w} × {h} px")
