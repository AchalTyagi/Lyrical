"""Core island framework: BaseIsland, shared constants, animation, positioning.

This module defines the foundation every island type builds on:
* Frameless always-on-top pill window
* Expand/collapse animation driven by cursor hover
* Z-order management relative to the music island
* Positioning measured from the *closed* pill of the music island
"""

import queue

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QRegion,
)
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QWidget


commands = queue.Queue()

WIDTH, HEIGHT = 420, 206
OPEN_HEIGHT, OPEN_HEIGHT_LYRICS = 176, 206
LYRIC_HEIGHT = 34
COVER = 60
SPEEDS = {"slow": 0.12, "normal": 0.22, "fast": 0.4}


def blend(now, target, alpha):
    """Linear-interpolate one color channel toward another with a minimum step."""
    def step(a, b):
        move = int((b - a) * 0.08)
        return a + (move or (b > a) - (b < a))
    return QColor(
        step(now.red(), target.red()),
        step(now.green(), target.green()),
        step(now.blue(), target.blue()),
        alpha,
    )


def clock_str(seconds):
    """Format seconds as M:SS or H:MM:SS."""
    minutes, seconds = divmod(int(max(0, seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02}:{seconds:02}"
    return f"{minutes}:{seconds:02}"


class BaseIsland(QWidget):
    """Frameless, always-on-top pill window with animation.

    Subclasses implement :meth:`build` to populate ``self.content`` and may
    override :meth:`tick` for custom per-frame logic.
    """

    def __init__(self, island_id, island_type, config):
        super().__init__()
        self.island_id = island_id
        self.island_type = island_type
        self.config = config

        self.resize(getattr(self, 'content_w', WIDTH), getattr(self, 'content_h', HEIGHT))

        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        self.expand = 0.0
        self.is_open = False
        self._was_open = False
        self.manager = None
        self.away = 0
        self.duration = 0.0
        self.hold_until = 0.0
        self.pill = QRect()
        self.text_color = None
        self.cover_colors = None
        self._has_media_session = False
        self.top = self.bottom = QColor(10, 10, 12, 250)
        self.target_top = self.target_bottom = QColor(10, 10, 12)
        self.screen_top = 0
        self.bar_ticks = 0
        self.cur_w, self.cur_h = config.get("closed_width", 160.0), config.get("closed_height", 8.0)
        self.layout_closed_width = None

        self.build()
        self.apply_settings()
        self.cur_w, self.cur_h = self.closed_goal()
        self.apply_shape()

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)


    def build(self):
        """Create the content widget and opacity effect.  Override in subclasses."""
        self.content = QWidget(self)
        self.content.setGeometry(0, 0, self.width(), self.height())
        self.fade = QGraphicsOpacityEffect(self.content)
        self.content.setGraphicsEffect(self.fade)

    def apply_settings(self):
        """Refresh appearance, size limits, placement, and visibility from config."""
        data = self.config
        self.alpha = round(data.get("opacity", 98) * 2.55)
        self.radius = data.get("radius", 36)
        self.closed_w = data.get("closed_width", 160)
        self.closed_h = data.get("closed_height", 8)
        self.gap = data.get("top_gap", 0)
        self.speed = SPEEDS.get(data.get("speed", "normal"), 0.22)
        self.delay = data.get("delay", 330)
        self.open_h = data.get("open_height", HEIGHT)

        self.apply_text_color(data.get("text_color", "#ffffff"))
        self.pick_background()
        self.place()
        self.apply_shape()

        if data.get("enabled", True):
            if not self.isVisible():
                self.show()
        else:
            self.hide()

    def set_colors(self, top, bottom):
        """Set album cover colors from the now-playing song.

        Passing ``None`` clears the cover colors so the island falls back to
        its configured background.
        """
        self.cover_colors = (top, bottom) if top and bottom else None
        self.pick_background()

    def set_media_active(self, state):
        """Apply the shared no-media fallback consistently across islands."""
        self._has_media_session = state is not None
        self.pick_background()

    def pick_background(self):
        """Choose between a cover gradient and the configured solid background."""
        self._apply_background_mode(self._has_media_session)

    def _apply_background_mode(self, has_media):
        data = self.config
        mode = data.get("background_mode", "black")
        if mode == "cover" and has_media and self.cover_colors:
            self.target_top, self.target_bottom = self.cover_colors
        elif mode == "solid":
            color = QColor(data.get("color", "#0a0a0c"))
            self.target_top = self.target_bottom = color
        elif mode == "gradient":
            self.target_top = QColor(data.get("color_top", "#0a0a0c"))
            self.target_bottom = QColor(data.get("color_bottom", "#0a0a0c"))
        else:
            self.target_top = self.target_bottom = QColor("#0a0a0c")


    def place(self):
        """Place the island on the left, right, or center of the top screen edge."""
        screen = QApplication.primaryScreen().availableGeometry()
        self.screen_top = screen.top()
        position = self.config.get("position", "center")
        w = self.width()
        if position == "left":
            x = screen.left() + 40
        elif position == "right":
            x = screen.right() - w + 1 - 40
        else:
            x = screen.left() + (screen.width() - w) // 2
        x = self._clamp_x_to_screen(x, screen, w)
        self.move(x, screen.top() + self.gap)

    @staticmethod
    def _clamp_x_to_screen(x, screen, width):
        """Keep the full island window within the available screen bounds."""
        left = screen.left()
        right = screen.right() - width + 1
        if right < left:
            return left
        return max(left, min(x, right))

    def place_left_of(self, other, gap=10):
        """Position this island just left of another island.

        The gap is measured between the *closed pill edges* of both islands,
        so opening/closing the music island never shifts this island, and the
        left/right distances are symmetric regardless of content width.
        """
        screen = QApplication.primaryScreen().availableGeometry()
        self.screen_top = screen.top()
        other_cw = getattr(other, 'content_w', WIDTH)
        closed_pill_left = other.x() + (other_cw - other.closed_w) // 2
        cw = getattr(self, 'content_w', WIDTH)
        x = closed_pill_left - gap - (cw + self.closed_w) // 2
        x = self._clamp_x_to_screen(x, screen, self.width())
        self.move(x, screen.top() + self.gap)

    def place_right_of(self, other, gap=10):
        """Position this island just right of another island.

        The gap is measured between the *closed pill edges* of both islands,
        so opening/closing the music island never shifts this island, and the
        left/right distances are symmetric regardless of content width.
        """
        screen = QApplication.primaryScreen().availableGeometry()
        self.screen_top = screen.top()
        other_cw = getattr(other, 'content_w', WIDTH)
        closed_pill_right = other.x() + (other_cw + other.closed_w) // 2
        cw = getattr(self, 'content_w', WIDTH)
        x = closed_pill_right + gap - (cw - self.closed_w) // 2
        x = self._clamp_x_to_screen(x, screen, self.width())
        self.move(x, screen.top() + self.gap)


    def closed_goal(self):
        width = (
            self.closed_w
            if self.layout_closed_width is None
            else self.layout_closed_width
        )
        return width, self.closed_h

    def shape(self):
        """Return the visible rounded rectangle and corner radius."""
        radius = getattr(self, "radius", self.config.get("radius", 36))
        if (
            self.manager is not None
            and self.island_type != "music"
            and (self.is_open or self.expand > 0.005)
        ):
            music = next(
                (
                    island
                    for island in self.manager.islands
                    if island.island_type == "music"
                ),
                None,
            )
            if music is not None:
                radius = getattr(music, "radius", music.config.get("radius", radius))
        gap = getattr(self, "gap", self.config.get("top_gap", 0))
        r = min(radius, self.pill.height(), self.pill.width() // 2)
        rect = QRect(self.pill)
        if gap == 0:
            rect = QRect(self.pill.x(), -r, self.pill.width(), self.pill.height() + r)
        return rect, r

    def apply_shape(self):
        """Interpolate closed size to open size and create the Qt window mask."""
        e = self.expand
        cw = getattr(self, 'content_w', WIDTH)
        ch = getattr(self, 'content_h', HEIGHT)
        w = int(self.cur_w + (cw - self.cur_w) * e)
        h = int(self.cur_h + (ch - self.cur_h) * e)
        self.pill = QRect((cw - w) // 2, 0, w, h)
        rect, radius = self.shape()
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), radius, radius)
        self.content.setMask(QRegion(path.toFillPolygon().toPolygon()))
        self.fade.setOpacity(max(0.0, (e - 0.55) / 0.45))
        self.update()

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name


    def tick(self):
        """Per-frame update: color blending, size animation, hover open/close.

        Secondary islands (clock / system) stay closed while the music island
        is open so the expanding music pill draws over them cleanly.
        """
        if not self.isVisible():
            return
        redraw = False

        top = blend(self.top, self.target_top, self.alpha)
        bottom = blend(self.bottom, self.target_bottom, self.alpha)
        if top != self.top or bottom != self.bottom:
            self.top, self.bottom = top, bottom
            redraw = True

        goal_w, goal_h = self.closed_goal()
        if abs(goal_w - self.cur_w) > 0.5 or abs(goal_h - self.cur_h) > 0.5:
            self.cur_w += (goal_w - self.cur_w) * 0.25
            self.cur_h += (goal_h - self.cur_h) * 0.25
            self.apply_shape()
        elif (self.cur_w, self.cur_h) != (goal_w, goal_h):
            self.cur_w, self.cur_h = goal_w, goal_h
            self.apply_shape()

        cursor = QCursor.pos()
        cw = getattr(self, 'content_w', WIDTH)
        ch = getattr(self, 'content_h', HEIGHT)

        other_islands = []
        if self.manager is not None:
            other_islands = [
                other for other in self.manager.islands
                if other is not self and other.isVisible()
            ]
        another_open = any(
            other.is_open or other.expand > 0.005
            for other in other_islands
        )
        music_open = any(
            other.island_type == "music"
            and (other.is_open or other.expand > 0.005)
            for other in other_islands
        )

        if (self.island_type != "music" and music_open) or another_open:
            if self.is_open:
                self.is_open = False
                self.away = 0
        else:
            if self.is_open:
                area = QRect(self.x() - 20, self.screen_top, cw + 40, self.gap + ch + 20)
            else:
                left = self.x() + (cw - int(self.cur_w)) // 2 - 40
                area = QRect(left, self.screen_top, int(self.cur_w) + 80,
                             self.gap + int(self.cur_h) + 6)

            if area.contains(cursor):
                if self.is_open or QApplication.mouseButtons() == Qt.NoButton:
                    self.is_open = True
                    self.away = 0
            elif self.is_open:
                self.away += 1
                if self.away * 16 > self.delay:
                    self.is_open = False

        if self.is_open != self._was_open:
            self._was_open = self.is_open
            if self.is_open:
                self.raise_()
            else:
                self.lower()
            if self.manager is not None:
                self.manager.on_island_open_changed(self)

        target = 1.0 if self.is_open else 0.0
        if self.expand != target:
            self.expand += (target - self.expand) * self.speed
            if abs(target - self.expand) < 0.005:
                self.expand = target
            self.apply_shape()
        elif redraw:
            self.update()

        sound = getattr(self, 'sound', None)
        if sound is not None:
            sound.step()

        # 60 fps only while animating; slower when the island is just waiting.
        if redraw or self.is_open or self.expand != target or (
            (self.cur_w, self.cur_h) != (goal_w, goal_h)
        ):
            interval = 16
        elif sound is not None and sound.active:
            interval = 16
        else:
            interval = 50
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def paintEvent(self, event):
        """Draw the island's translucent rounded gradient pill."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        gradient = QLinearGradient(self.pill.x(), 0, self.pill.right(), self.pill.height())
        top = self.top
        bottom = self.bottom
        if self.config.get("translucent"):
            top = QColor(self.top)
            top.setAlpha(max(60, self.top.alpha() // 2))
            bottom = QColor(self.bottom)
            bottom.setAlpha(max(60, self.bottom.alpha() // 2))
        gradient.setColorAt(0, top)
        gradient.setColorAt(1, bottom)
        painter.setBrush(gradient)

        rect, r = self.shape()
        painter.drawRoundedRect(rect, r, r)
