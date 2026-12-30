"""Music island — the main Dynamic Island showing playback state, album art,
seek bar and media controls."""

import os
import time

from core.logging_config import get_logger

logger = get_logger(__name__)

from PySide6.QtCore import Qt, QSize, QRect, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from core import favorites
from core.base import BaseIsland, commands, COVER, WIDTH, HEIGHT, clock_str
from core.child_processes import start_managed_process
from core.icons import make_icon, rounded
from widgets.elided_label import ElidedLabel
from widgets.heart_overlay import album_color, show_heart
from widgets.seek_bar import SeekBar
from widgets.sound_bars import SoundBars


class ClickableCover(QLabel):
    clicked = Signal()
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class MusicIsland(BaseIsland):
    def __init__(self, island_id, config):
        self.content_w = WIDTH
        self.content_h = HEIGHT
        self.show_album = config.get("show_album", True)
        self.show_lyrics = config.get("show_lyrics", False)
        self.lyric_width = config.get("lyric_width", 380)
        self.playing = False
        self.duration = 0.0
        self._has_active_session = False
        self.source_app_user_model_id = None
        self._current_lyric = ""
        self.lyrics_box_visible = False
        self.song = None  # key of the current track
        self.song_names = ("", "")  # title and artist as the player gives them
        self._liked = None  # what the heart button currently shows
        self._greeted = None  # last song checked for the heart animation
        super().__init__(island_id, "music", config)

    def apply_settings(self):
        super().apply_settings()
        self.show_album = self.config.get("show_album", True)
        self.show_lyrics = self.config.get("show_lyrics", False)

    def build(self):
        super().build()
        self.content.setGeometry(0, 0, WIDTH, HEIGHT)

        self.cover = ClickableCover(self.content)
        self.cover.setGeometry(22, 20, COVER, COVER)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setCursor(Qt.PointingHandCursor)
        self.cover.setToolTip("Click to open the music app")
        self.cover.clicked.connect(self.open_music_service)
        self.cover.setStyleSheet("background: rgba(255, 255, 255, 25); border-radius: 12px;")

        self.title = self._label(96, 22, 268, 26, QFont("Segoe UI", 12, QFont.Bold))
        self.artist = self._label(96, 48, 268, 22, QFont("Segoe UI", 10))

        self.sound = SoundBars(self.content)
        self.sound.setGeometry(WIDTH - 22 - 23, 26, 23, 22)

        small = QFont("Segoe UI", 8)
        self.elapsed = self._label(22, 92, 46, 20, small)
        self.remaining = self._label(WIDTH - 22 - 46, 92, 46, 20, small)
        self.remaining.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.elapsed.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.bar = SeekBar(self.content)
        self.bar.setGeometry(70, 92, WIDTH - 140, 20)
        self.bar.seeked.connect(self.seek)

        middle = WIDTH // 2
        self.power_button = QPushButton(self.content)
        self.power_button.setGeometry(middle - 206, 121, 48, 48)
        self.power_button.setIconSize(QSize(24, 24))
        self.power_button.setCursor(Qt.PointingHandCursor)
        self.power_button.setFocusPolicy(Qt.NoFocus)
        self.power_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 40); border-radius: 24px; }"
        )
        self.power_button.clicked.connect(self.exit_app)

        self.settings_island = QPushButton(self.content)
        self.settings_island.setGeometry(middle - 156, 121, 48, 48)
        self.settings_island.setIconSize(QSize(24, 24))
        self.settings_island.setCursor(Qt.PointingHandCursor)
        self.settings_island.setFocusPolicy(Qt.NoFocus)
        self.settings_island.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 40); border-radius: 24px; }"
        )
        self.settings_island.clicked.connect(self.open_settings)

        self.previous = self._button(middle - 96, "previous", 48, 28)
        self.play = self._button(middle - 32, "toggle", 48, 34)
        self.next = self._button(middle + 32, "next", 48, 28)

        self.lyrics_button = QPushButton(self.content)
        self.lyrics_button.setGeometry(middle + 96, 121, 48, 48)
        self.lyrics_button.setIconSize(QSize(28, 28))
        self.lyrics_button.setCursor(Qt.PointingHandCursor)
        self.lyrics_button.setFocusPolicy(Qt.NoFocus)
        self.lyrics_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 40); border-radius: 24px; }"
        )
        self.lyrics_button.clicked.connect(self._on_lyrics_clicked)

        self.heart_button = QPushButton(self.content)
        self.heart_button.setGeometry(middle + 146, 121, 48, 48)
        self.heart_button.setIconSize(QSize(28, 28))
        self.heart_button.setCursor(Qt.PointingHandCursor)
        self.heart_button.setFocusPolicy(Qt.NoFocus)
        self.heart_button.setToolTip("Heart this song")
        self.heart_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 40); border-radius: 24px; }"
        )
        self.heart_button.clicked.connect(self._on_heart_clicked)

        self.lyric_label = self._label(22, 170, WIDTH - 44, 28, QFont("Segoe UI", 11))
        self.lyric_label.setAlignment(Qt.AlignCenter)


    def _label(self, x, y, w, h, font):
        label = ElidedLabel(self.content)
        label.setGeometry(x, y, w, h)
        label.setFont(font)
        return label

    def _button(self, x, command, width, icon_size):
        button = QPushButton(self.content)
        button.setGeometry(x, 121, 48, 48)
        button.setIconSize(QSize(icon_size, icon_size))
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 40); border-radius: 24px; }"
        )
        button.clicked.connect(lambda: commands.put((command,)))
        return button

    def open_settings(self):
        start_managed_process("settings")

    def exit_app(self):
        QApplication.instance().quit()

    def open_music_service(self):
        app_id = self.source_app_user_model_id
        if not app_id:
            return
        try:
            os.startfile(f"shell:AppsFolder\\{app_id}")
        except OSError:
            logger.exception("Unable to open music app %r", app_id)

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name
        c = QColor(name)

        def rgba(alpha):
            return f"color: rgba({c.red()}, {c.green()}, {c.blue()}, {alpha});"

        self.title.setStyleSheet(rgba(255))
        self.artist.setStyleSheet(rgba(200))
        self.elapsed.setStyleSheet(rgba(170))
        self.remaining.setStyleSheet(rgba(170))
        self.lyric_label.setStyleSheet(rgba(235))
        self.bar.color = c
        self.bar.update()
        self.sound.color = c
        self.icons = {
            k: make_icon(k, c)
            for k in (
                "play",
                "pause",
                "next",
                "previous",
                "settings",
                "lyrics",
                "lyrics_off",
                "power",
            )
        }
        self.previous.setIcon(self.icons["previous"])
        self.next.setIcon(self.icons["next"])
        self.settings_island.setIcon(self.icons["settings"])
        self.lyrics_button.setIcon(self.icons["lyrics" if self.lyrics_box_visible else "lyrics_off"])
        self.power_button.setIcon(self.icons["power"])
        self.icons["heart"] = make_icon("heart", c)
        self.icons["heart_off"] = make_icon("heart_off", c)
        self._show_heart_icon()
        self.show_play_icon()

    def show_play_icon(self):
        if hasattr(self, "play") and self.play:
            self.play.setIcon(self.icons["pause" if self.playing else "play"])

    def _on_lyrics_clicked(self):
        commands.put(("toggle_lyrics_box",))

    def set_lyrics_box_visible(self, visible):
        self.lyrics_box_visible = visible
        self.lyrics_button.setIcon(self.icons["lyrics" if visible else "lyrics_off"])


    def _show_heart_icon(self):
        liked = self.song is not None and favorites.is_favorite(self.song)
        self._liked = liked
        self.heart_button.setIcon(self.icons["heart" if liked else "heart_off"])
        self.heart_button.setEnabled(self.song is not None)

    def _on_heart_clicked(self):
        if favorites.toggle(self.song, *self.song_names):
            self._play_heart()
        self._show_heart_icon()

    def _play_heart(self):
        color = "#ffffff"
        colors = getattr(self, "cover_colors", None)
        if self.config.get("heart_album_color", False) and colors:
            color = album_color(colors[0])
        show_heart(self.config.get("heart_animation", "ripple"), color)

    def _greet(self, song):
        if song == self.song:  # still the same track
            self._play_heart()

    def _update_song(self, state):
        song = favorites.song_key(state["title"], state["artist"])
        self.song_names = (state["title"], state["artist"])
        # Settings can remove a favourite, so check the icon as well as the song.
        if song != self.song or favorites.is_favorite(song) != self._liked:
            self.song = song
            self._show_heart_icon()
        # Celebrate a favourite once each time it starts playing.
        if state["playing"] and song != self._greeted:
            self._greeted = song
            if song is not None and favorites.is_favorite(song):
                # A short wait, so the new album cover has arrived.
                QTimer.singleShot(900, lambda: self._greet(song))

    def set_state(self, state):
        if state is None:
            self.song = None
            self._show_heart_icon()
            self.source_app_user_model_id = None
            if self._has_active_session:
                self._has_active_session = False
                self.pick_background()
            self.title.set_full_text("Nothing playing")
            self.artist.set_full_text("")
            self.elapsed.set_full_text("0:00")
            self.remaining.set_full_text("-0:00")
            self.duration = 0.0
            self.sound.active = False
            self.bar.fraction = 0.0
            self.bar.update()
            return

        if not self._has_active_session:
            self._has_active_session = True
            self.pick_background()
        self.source_app_user_model_id = state.get("source_app_user_model_id")
        details = state["artist"]
        if state["album"] and self.show_album:
            details += "  ·  " + state["album"]
        self.title.set_full_text(state["title"])
        self.artist.set_full_text(details)

        self.duration = state["duration"]
        position = state["position"]
        if self.duration:
            position = min(position, self.duration)
        self.elapsed.set_full_text(clock_str(position))
        self.remaining.set_full_text("-" + clock_str(self.duration - position))
        if not self.bar.dragging and time.monotonic() > self.hold_until:
            self.bar.fraction = position / self.duration if self.duration else 0.0
            self.bar.update()
        self.playing = state["playing"]
        self._update_song(state)
        self.sound.active = self.playing
        self.show_play_icon()

    def set_lyric(self, text):
        if not self.show_lyrics:
            return
        line = text.splitlines()[0] if text else ""
        if line != self._current_lyric:
            self._current_lyric = line
            self.lyric_label.set_full_text(line)

    def set_cover(self, data):
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            pixmap = pixmap.scaled(COVER, COVER, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = (pixmap.width() - COVER) // 2
            y = (pixmap.height() - COVER) // 2
            self.cover.setPixmap(rounded(pixmap.copy(x, y, COVER, COVER), 12))
        else:
            self.cover.clear()

    def set_colors(self, top, bottom):
        self.cover_colors = (top, bottom) if top and bottom else None
        self.pick_background()

    def seek(self, fraction):
        self.hold_until = time.monotonic() + 1.0
        if self.duration:
            commands.put(("seek", fraction * self.duration))

    def pick_background(self):
        self._apply_background_mode(self._has_active_session)

    def closed_goal(self):
        return self.closed_w, self.closed_h

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.show_lyrics and self._current_lyric and self.expand < 0.5:
            color = QColor(self.text_color or "#ffffff")
            color.setAlpha(int(255 * (1 - self.expand / 0.5)))
            area = QRect(self.pill.x() + 14, 0, self.pill.width() - 28, self.pill.height())
            text = QFontMetrics(QFont("Segoe UI", 11)).elidedText(self._current_lyric, Qt.ElideRight, area.width())
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(QFont("Segoe UI", 11))
            p.setPen(color)
            p.drawText(area, Qt.AlignCenter, text)
