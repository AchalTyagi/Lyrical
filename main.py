"""Application entry point for Lyrical.
This module owns the Qt UI, the Windows media-session watcher, the tray menu,
and the bridge between asynchronous media updates and Qt widgets.
"""

import asyncio
import copy
import queue
import re
import signal
import sys
import threading
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from core.logging_config import get_logger

logger = get_logger(__name__)
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QIcon, QPixmap, QColor, QFont, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication, QCheckBox, QMenu, QMessageBox, QWidget, QSystemTrayIcon
from winrt.windows.storage.streams import Buffer, InputStreamOptions
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
from lyrics import fetch_lyrics
from core.lyric_display import lyric_text
import settings
from core.manager import IslandManager
from core.child_processes import close_managed_processes, start_managed_process


def pick_session(manager, config):
    sessions = list(manager.get_sessions())
    for name in config["players"]:
        for session in sessions:
            if name.lower() in session.source_app_user_model_id.lower():
                return session
    if config["only_listed_players"]:
        return None
    return manager.get_current_session()


class Bridge(QObject):

    text = Signal(str)
    colors = Signal(object, object)
    state = Signal(object)
    cover = Signal(object)
    toggle_lyrics_box = Signal()
    lyrics_box_visibility = Signal(bool)


def parse_lrc(synced):
    """Parse LRC timestamps into (seconds, text) rows for the lyric highlighter."""
    lines = []
    for row in synced.splitlines():
        match = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", row)
        if match:
            minutes, seconds, text = match.groups()
            lines.append((int(minutes) * 60 + float(seconds), text.strip()))
    return lines


def current_position(session):
    """Calculate live playback position, including elapsed time since WinRT's update."""
    timeline = session.get_timeline_properties()
    position = timeline.position.total_seconds()
    if session.get_playback_info().playback_status == Status.PLAYING:
        age = datetime.now(timezone.utc) - timeline.last_updated_time
        position += age.total_seconds()
    return position


def cover_colors(data):
    """Sample artwork and return two subdued colors for island gradients."""
    image = QImage.fromData(data)
    if image.isNull():
        return None
    w, h = image.width(), image.height()
    image = image.copy(w * 15 // 100, h * 10 // 100, w * 70 // 100, h * 70 // 100)
    small = image.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    groups = {}
    for x in range(24):
        for y in range(24):
            c = small.pixelColor(x, y)
            key = (c.red() // 64, c.green() // 64, c.blue() // 64)
            groups.setdefault(key, []).append(c)

    colors = []
    for group in sorted(groups.values(), key=len, reverse=True)[:2]:
        r = sum(c.red() for c in group) // len(group)
        g = sum(c.green() for c in group) // len(group)
        b = sum(c.blue() for c in group) // len(group)
        h, s, v, _ = QColor(r, g, b).getHsv()
        colors.append(QColor.fromHsv(h, s, min(v, 140), 220))
    if len(colors) == 1:
        colors.append(colors[0].darker(200))
    return colors


async def read_cover_bytes(info):
    """Read one WinRT thumbnail stream; return None for missing or failed artwork."""
    if info.thumbnail is None:
        return None
    try:
        stream = await info.thumbnail.open_read_async()
        buffer = Buffer(stream.size)
        await stream.read_async(buffer, buffer.capacity, InputStreamOptions.READ_AHEAD)
        return bytes(buffer)[: buffer.length]
    except Exception:
        return None


def run_commands(session, bridge, command_queue):
    """Drain island commands: UI-only actions stay local, media actions join the WinRT queue."""
    from core.base import commands

    while True:
        try:
            name, *args = commands.get_nowait()
        except queue.Empty:
            break
        if name == "toggle_lyrics_box":
            bridge.toggle_lyrics_box.emit()
            continue
        if session is None:
            continue
        command_queue.put_nowait((session, name, args))


async def process_commands(command_queue):
    """Process media commands one at a time so WinRT calls do not race."""
    while True:
        session, name, args = await command_queue.get()
        try:
            if name == "toggle":
                result = await session.try_toggle_play_pause_async()
            elif name == "next":
                result = await session.try_skip_next_async()
            elif name == "previous":
                result = await session.try_skip_previous_async()
            elif name == "seek":
                result = await session.try_change_playback_position_async(int(args[0] * 10_000_000))
            else:
                continue
            if result is False:
                logger.warning("Media command %r was rejected by the player", name)
        except Exception:
            logger.exception("Media command %r failed", name)
        finally:
            command_queue.task_done()


async def watch(bridge):
    """Long-running bridge loop that reads Windows playback state and emits Qt updates."""
    manager = await Manager.request_async()
    config = settings.Watcher()
    language = config.data["lyrics_language"]
    lyric_request, lines, note, tick, last_cover = None, [], "", 0, None
    lyric_task = None
    lyric_task_key = None
    lyrics_loaded = False
    retry_lyrics_at = 0.0
    loop = asyncio.get_running_loop()
    command_queue = asyncio.Queue()
    asyncio.create_task(process_commands(command_queue))
    playing = False
    while True:
        await asyncio.sleep(0.1 if playing else 0.25)
        try:
            config.changed()
            if config.data["lyrics_language"] != language:
                language = config.data["lyrics_language"]

            session = pick_session(manager, config.data)
            if session is None:
                playing = False
                run_commands(None, bridge, command_queue)
                bridge.text.emit("Nothing is playing")
                bridge.state.emit(None)
                bridge.colors.emit(None, None)
                continue
            run_commands(session, bridge, command_queue)
            info = await session.try_get_media_properties_async()
            request_key = (info.artist, info.title, language)
            changed = request_key != lyric_request
            if tick % 20 == 0 or changed:
                data = await read_cover_bytes(info)
                if data:
                    colors = cover_colors(data)
                    if colors:
                        bridge.colors.emit(*colors)
                    if data != last_cover:
                        last_cover = data
                        bridge.cover.emit(data)
                elif changed:
                    last_cover = None
                    bridge.cover.emit(None)
            tick += 1

            if changed:
                if lyric_task is not None:
                    if not lyric_task.done():
                        lyric_task.cancel()
                    else:
                        try:
                            lyric_task.exception()
                        except asyncio.CancelledError:
                            pass
                lyric_task = None
                lyric_task_key = request_key
                lyrics_loaded = False
                retry_lyrics_at = 0.0
                lyric_request = request_key
                lines, note = [], ""
                bridge.text.emit(lyric_text([], 0, info.title, info.artist, note))

            if lyric_task is not None and lyric_task.done():
                try:
                    found = lyric_task.result()
                except asyncio.CancelledError:
                    pass
                except HTTPError:
                    logger.exception("Lyrics service returned an HTTP error for %s - %s", info.artist, info.title)
                    note = "Can't load lyrics right now"
                    retry_lyrics_at = loop.time() + 3
                except (URLError, TimeoutError) as error:
                    logger.warning("Lyrics unavailable because the network request failed: %s", error)
                    note = "Can't load lyrics. Check your connection."
                    retry_lyrics_at = loop.time() + 3
                except Exception:
                    logger.exception("Could not download lyrics for %s - %s", info.artist, info.title,)
                    retry_lyrics_at = loop.time() + 3
                else:
                    if lyric_task_key == request_key:
                        lines = parse_lrc(found["synced"]) if found and found["synced"] else []
                        note = "" if lines else "No lyrics available"
                        if lines and language == "english" and not found["english"]:
                            note = "No English translation found"
                        lyrics_loaded = True
                lyric_task = None

            if (not lyrics_loaded and lyric_task is None and loop.time() >= retry_lyrics_at):
                end = session.get_timeline_properties().end_time.total_seconds()
                lyric_task = asyncio.create_task(
                    asyncio.to_thread(fetch_lyrics, info.artist, info.title, end, language))
                lyric_task_key = request_key

            position = current_position(session)
            bridge.text.emit(
                lyric_text(lines, position, info.title, info.artist, note)
            )

            timeline = session.get_timeline_properties()
            playing = session.get_playback_info().playback_status == Status.PLAYING
            bridge.state.emit(
                {
                    "title": info.title,
                    "artist": info.artist,
                    "album": info.album_title,
                    "source_app_user_model_id": session.source_app_user_model_id,
                    "position": position,
                    "duration": (timeline.end_time - timeline.start_time).total_seconds(),
                    "playing": playing,
                }
            )
        except asyncio.CancelledError:
            raise
        except (OSError, ValueError) as error:
            logger.exception("Media watcher iteration failed")
            bridge.text.emit(f"Error: {error}")
            await asyncio.sleep(3)
        except Exception as error:
            logger.exception("Unexpected media watcher error")
            bridge.text.emit(f"Error: {error}")
            await asyncio.sleep(3)


class LyricsBox(QWidget):
    """Transparent, movable, and optionally resizable overlay lyrics window."""

    FONT = QFont
    visibility_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.text = "Starting..."
        self.current_lyric = self.text
        self.current_title = ""
        self.current_artist = ""
        self.is_playing = False
        self._showing_track_info = False
        self.fade = 1.0
        self.top = QColor(40, 40, 60, 220)
        self.bottom = QColor(20, 20, 30, 220)
        self.target_top, self.target_bottom = self.top, self.bottom
        self.config = settings.Watcher()
        self.cover = None
        self.opacity = 220
        self.settings_process = None
        self.expected = None
        self._resize_margin = 10
        self._resizing = False
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_size = None
        self.move_timer = QTimer(self)
        self.move_timer.setSingleShot(True)
        self.move_timer.timeout.connect(self.remember_position)
        self.apply_settings()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(16)

    def set_text(self, text):
        self.current_lyric = text
        if not self._showing_track_info:
            self._set_display_text(text)

    def _set_display_text(self, text):
        if text != self.text:
            self.text = text
            self.fade = 0.0

    def animate(self):
        if self.config.changed():
            self.apply_settings()
        before = (self.fade, self.top, self.bottom)
        self.fade = min(1.0, self.fade + 0.045)
        self.top = self.blend(self.top, self.target_top)
        self.bottom = self.blend(self.bottom, self.target_bottom)
        # Repaint only while something is changing, and check less often when idle.
        busy = (self.fade, self.top, self.bottom) != before
        if busy:
            self.update()
        interval = 16 if busy else 100
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def blend(self, now, target):
        def step(a, b):
            move = int((b - a) * 0.05)
            return a + (move or (b > a) - (b < a))

        return QColor(
            step(now.red(), target.red()),
            step(now.green(), target.green()),
            step(now.blue(), target.blue()),
            self.opacity,
        )

    def set_playback_state(self, state):
        """Show track details only while playback is stopped."""
        if state is None:
            self.current_title = ""
            self.current_artist = ""
            self.is_playing = False
            self._restore_current_lyric()
            return

        was_playing = self.is_playing
        self.current_title = state["title"]
        self.current_artist = state["artist"]
        self.is_playing = state["playing"]

        if not self.isVisible():
            if self._showing_track_info:
                self._restore_current_lyric()
            return

        if not self.is_playing:
            self._show_track_info()
        elif not was_playing and self._showing_track_info:
            self._restore_current_lyric()

    def _track_info_text(self):
        if not self.current_artist and not self.current_title:
            return ""
        return f"{self.current_artist} - {self.current_title}"

    def _show_track_info(self):
        if not self.isVisible():
            return
        text = self._track_info_text()
        if not text:
            return
        self._showing_track_info = True
        self._set_display_text(text)

    def _restore_current_lyric(self):
        self._showing_track_info = False
        self._set_display_text(self.current_lyric)

    def apply_settings(self):
        """Reload box appearance and placement after a settings change."""
        data = self.config.data
        self.opacity = round(data["opacity"])
        if data["background_mode"] == "solid":
            self.target_top = QColor(data["solid_top"])
            self.target_bottom = QColor(data["solid_bottom"])
        elif self.cover is not None:
            self.target_top, self.target_bottom = self.cover
        else:
            self.target_top = QColor("#000000")
            self.target_bottom = QColor("#ffffff")

        font = QFont(data["font_family"], data["font_size"])
        font.setBold(data["font_bold"])
        self.lyrics_font = font

        self.resize(data["box_width"], data["box_height"])
        self.apply_click_through(data["click_through"])
        self.place()
        self.update()

        if not data["box_enabled"]:
            self._set_visibility(False)

    def _set_visibility(self, visible):
        was_visible = self.isVisible()
        if visible:
            self.show()
            self.raise_()
        else:
            self.hide()
        if was_visible != self.isVisible():
            self.visibility_changed.emit(self.isVisible())

    def apply_click_through(self, enabled):
        if bool(self.windowFlags() & Qt.WindowTransparentForInput) == enabled:
            return
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowTransparentForInput, enabled)
        if was_visible:
            self.show()

    def place(self):
        """Place the box at a named screen position or a saved custom position."""
        data = self.config.data
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.center().x() - self.width() // 2
        mode = data["box_position"]
        if mode == "custom" and data["custom_x"] is not None:
            x, y = data["custom_x"], data["custom_y"]
        elif mode == "top":
            y = screen.top() + 40
        elif mode == "center":
            y = screen.center().y() - self.height() // 2
        else:
            y = screen.bottom() - self.height() - 20
        self.expected = (x, y)
        self.move(x, y)

    def moveEvent(self, event):
        self.move_timer.start(400)

    def remember_position(self):
        if (self.x(), self.y()) == self.expected:
            return
        data = settings.load()
        data.update(box_position="custom", custom_x=self.x(), custom_y=self.y())
        settings.save(data)


    def _edge_at(self, pos):
        """Return which edge/corner ``pos`` is near, or None."""
        w, h = self.width(), self.height()
        m = self._resize_margin
        left = pos.x() < m
        right = pos.x() > w - m
        top = pos.y() < m
        bottom = pos.y() > h - m
        if left and top:
            return "top-left"
        if right and top:
            return "top-right"
        if left and bottom:
            return "bottom-left"
        if right and bottom:
            return "bottom-right"
        if left:
            return "left"
        if right:
            return "right"
        if top:
            return "top"
        if bottom:
            return "bottom"
        return None

    def _cursor_for_edge(self, edge):
        if edge in ("top-left", "bottom-right"):
            return Qt.SizeFDiagCursor
        if edge in ("top-right", "bottom-left"):
            return Qt.SizeBDiagCursor
        if edge in ("left", "right"):
            return Qt.SizeHorCursor
        if edge in ("top", "bottom"):
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def _resize(self, global_pos):
        """Resize around the selected edge/corner without exceeding minimum size."""
        dx = global_pos.x() - self._resize_start_pos.x()
        dy = global_pos.y() - self._resize_start_pos.y()
        w, h = self._resize_start_size.width(), self._resize_start_size.height()
        min_w, min_h = 300, 120
        new_w, new_h = w, h
        edge = self._resize_edge
        if "left" in edge:
            new_w = max(min_w, w - dx)
        if "right" in edge:
            new_w = max(min_w, w + dx)
        if "top" in edge:
            new_h = max(min_h, h - dy)
        if "bottom" in edge:
            new_h = max(min_h, h + dy)
        x, y = self.x(), self.y()
        if "left" in edge:
            x += w - new_w
        if "top" in edge:
            y += h - new_h
        self.setGeometry(x, y, new_w, new_h)

    def set_colors(self, top, bottom):
        self.cover = (top, bottom) if top is not None and bottom is not None else None
        if self.config.data["background_mode"] == "cover":
            if self.cover is not None:
                self.target_top, self.target_bottom = self.cover
            else:
                self.target_top = QColor("#000000")
                self.target_bottom = QColor("#ffffff")

    def open_settings(self):
        if self.settings_process and self.settings_process.poll() is None:
            return
        self.settings_process = start_managed_process("settings")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            edge = self._edge_at(event.pos())
            if edge:
                self._resizing = True
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_size = self.size()
                event.accept()
                return
            self.windowHandle().startSystemMove()
        elif event.button() == Qt.RightButton:
            menu = QMenu(self)
            menu.addAction("Settings", self.open_settings)
            menu.addAction("Quit", self.close_app)
            menu.exec(event.globalPosition().toPoint())

    def close_app(self):
        data = settings.load()
        if not data.get("ask_on_close", True):
            QApplication.instance().quit()
            return
        dialog = QMessageBox()
        dialog.setWindowTitle("Lyrical")
        dialog.setText("Do you want to close Lyrical?")
        dialog.setIcon(QMessageBox.Question)
        dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        dont_ask = QCheckBox("Don't ask again")
        dialog.setCheckBox(dont_ask)
        reply = dialog.exec()
        if reply == QMessageBox.Yes:
            data["ask_on_close"] = not dont_ask.isChecked()
            settings.save(data)
            QApplication.instance().quit()

    def mouseMoveEvent(self, event):
        if self._resizing:
            self._resize(event.globalPosition().toPoint())
            event.accept()
            return
        edge = self._edge_at(event.pos())
        self.setCursor(self._cursor_for_edge(edge))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._resizing:
            self._resizing = False
            self._resize_edge = None
            self._resize_start_pos = None
            self._resize_start_size = None
            data = settings.load()
            data.update(box_width=self.width(), box_height=self.height())
            settings.save(data)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        """Paint the rounded gradient background and fade in the current lyric."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        radius = 20
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, self.top)
        gradient.setColorAt(1, self.bottom)
        painter.setBrush(gradient)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(self.rect(), radius, radius)

        rise = int((1 - self.fade) * 14)
        area = self.rect().adjusted(24, 8 + rise, -24, -8 + rise)
        flags = Qt.AlignCenter | Qt.TextWordWrap
        color = QColor(255, 255, 255, int(255 * self.fade))

        text, _, note = self.text.partition("\n")
        small = QFont(self.lyrics_font)
        small.setBold(False)
        small.setPointSizeF(max(8.0, self.lyrics_font.pointSizeF() * 0.6))
        note_height = QFontMetrics(small).height() if note else 0

        font = QFont(self.lyrics_font)
        while True:
            needed = QFontMetrics(font).boundingRect(area, flags, text)
            if needed.height() + note_height <= area.height() or font.pointSizeF() <= 8:
                break
            font.setPointSizeF(font.pointSizeF() - 1)

        # Center the title and its note together.
        top = area.top() + max(0, (area.height() - needed.height() - note_height) // 2)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(area.left(), top, area.width(), needed.height(), flags, text)
        if note:
            color.setAlpha(int(170 * self.fade))
            painter.setFont(small)
            painter.setPen(color)
            painter.drawText(area.left(), top + needed.height(), area.width(),
                             note_height, Qt.AlignCenter, note)

    def toggle_visibility(self):
        if self.isVisible():
            self._restore_current_lyric()
            self._set_visibility(False)
        else:
            self._set_visibility(True)
            if not self.is_playing:
                self._show_track_info()
            self.activateWindow()
        self._remember_open()

    def _remember_open(self):
        """Save whether the user left the box open, for the next start."""
        try:
            data = settings.load()
            data["box_open"] = self.isVisible()
            settings.save(data)
        except OSError:
            logger.exception("Could not save the lyrics box state")

    def restore_visibility(self):
        """Reopen the box if it was open last time."""
        data = self.config.data
        if data.get("box_open") and data["box_enabled"]:
            self._set_visibility(True)


def toggle_click_through():
    data = settings.load()
    data["click_through"] = not data["click_through"]
    settings.save(data)


def make_tray(box):
    """Create the system tray icon and its settings/visibility controls."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(90, 70, 200))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QColor("white"))
    painter.setFont(QFont("Georgia", 30, QFont.Bold))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "♪")
    painter.end()

    tray = QSystemTrayIcon(QIcon(pixmap))
    tray.setToolTip("Lyrics")
    tray.menu = QMenu()
    tray.menu.addAction("Settings", box.open_settings)
    tray.menu.addAction("Turn click-through on/off", toggle_click_through)
    tray.menu.addAction("Quit", box.close_app)
    tray.setContextMenu(tray.menu)
    tray.show()
    return tray


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.aboutToQuit.connect(close_managed_processes)
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    box = LyricsBox()
    tray = make_tray(box)

    bridge = Bridge()
    bridge.text.connect(box.set_text)
    bridge.colors.connect(box.set_colors)
    bridge.toggle_lyrics_box.connect(box.toggle_visibility)
    bridge.state.connect(box.set_playback_state)
    box.visibility_changed.connect(bridge.lyrics_box_visibility.emit)

    manager = IslandManager(bridge)
    box.restore_visibility()  # after the islands, so their button matches

    _last_islands = None

    def _sync_islands():
        """Poll settings.json and rebuild or update islands only when config changes."""
        nonlocal _last_islands
        try:
            islands = settings.load().get("islands", [])
        except Exception:
            logger.exception("Could not load island settings during synchronization")
            return
        if _last_islands is None:
            _last_islands = copy.deepcopy(islands)
            return
        if len(islands) != len(_last_islands) or [i.get("id") for i in islands] != [i.get("id") for i in _last_islands]:
            _last_islands = copy.deepcopy(islands)
            manager.update_all(islands)
            return
        for new_cfg, old_cfg in zip(islands, _last_islands):
            if new_cfg != old_cfg:
                iid = new_cfg.get("id")
                try:
                    manager.update_island_config(iid, new_cfg)
                except Exception:
                    logger.exception("Could not update island config %s", iid)
        _last_islands = copy.deepcopy(islands)

    island_watch = QTimer()
    island_watch.timeout.connect(_sync_islands)
    island_watch.start(1000)

    threading.Thread(target=lambda: asyncio.run(watch(bridge)), daemon=True).start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
