
"""System island — compact Windows controls in a macOS-style panel."""

from PySide6.QtCore import (
    QEasingCurve, QObject, QPropertyAnimation,
    QRunnable, QRectF, QSize, Qt, QThreadPool, QTimer, Signal,
)
import threading

from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from core import quick_actions
from core.logging_config import get_logger
from islands import control_grid as grid
from settings import settings
from widgets.battery_cells import cells_pixmap
from core.base import BaseIsland, WIDTH
from core.icons import make_icon
from core.controls import toggle_wifi, toggle_bluetooth, set_mute, get_mute, get_wifi_state, get_wifi_connection_name, get_bluetooth_state, get_volume, set_volume, get_brightness, set_brightness, get_battery_status, get_wifi_network_details
logger = get_logger(__name__)

TOGGLES = {  # tile name: (read state, change it)
    "mic": (lambda: quick_actions.mic_muted(), quick_actions.toggle_mic),
    "awake": (quick_actions.keep_awake, quick_actions.toggle_keep_awake),
    "dark": (quick_actions.dark_mode, quick_actions.toggle_dark_mode),
}
ONE_SHOT = {
    "screenshot": quick_actions.screenshot,
    "lock": quick_actions.lock,
    "project": quick_actions.project,
    "tasks": quick_actions.task_manager,
    "winsettings": quick_actions.windows_settings,
}


PANEL_MIN_WIDTH = 360
PANEL_MIN_HEIGHT = 350
CONTROL_TILE_X = 20
CONTROL_TILE_Y = 54
CONTROL_TILE_WIDTH = 130
CONTROL_TILE_HEIGHT = 72
CONTROL_TILE_GAP = 12
BATTERY_GAP = 14
BATTERY_WIDTH = 162
BATTERY_HEIGHT = 162
CONTROL_SLIDER_WIDTH = WIDTH - 140
BRIGHTNESS_LABEL_Y = 224
BRIGHTNESS_SLIDER_Y = 246
VOLUME_LABEL_Y = 278
VOLUME_SLIDER_Y = 300


class _SliderRefreshSignals(QObject):
    completed = Signal(int, bool, object, bool, object)


class _SliderRefreshTask(QRunnable):
    def __init__(self, generation, refresh_volume, refresh_brightness, signals):
        super().__init__()
        self.generation = generation
        self.refresh_volume = refresh_volume
        self.refresh_brightness = refresh_brightness
        self.signals = signals

    def run(self):
        try:
            volume = get_volume() if self.refresh_volume else None
            brightness = (get_brightness() if self.refresh_brightness else None)
        except Exception:
            logger.exception("Could not refresh system island sliders")
            return

        self.signals.completed.emit(self.generation, self.refresh_volume, volume, self.refresh_brightness, brightness)


class _LoadingSpinner(QWidget):
    """Small native Qt spinner used while Wi-Fi details are being retrieved."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._advance)
        self.setFixedSize(30, 30)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def start(self):
        self.show()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _advance(self):
        self._angle = (self._angle + 10) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#e8ffffff"), 2.4)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        arc_rect = self.rect().adjusted(4, 4, -4, -4)
        painter.drawArc(arc_rect, self._angle * 16, 245 * 16)


class _NetworkDetailsSignals(QObject):
    completed = Signal(object)


class _NetworkDetailsTask(QRunnable):
    def __init__(self, signals):
        super().__init__()
        self.signals = signals

    def run(self):
        try:
            details = get_wifi_network_details()
        except Exception:
            logger.exception("Could not refresh Wi-Fi network details")
            details = None
        self.signals.completed.emit(details)


class _WifiNameSignals(QObject):
    completed = Signal(int, object)


class _BrightnessApplyTask(QRunnable):
    """Apply only the newest brightness request outside the UI thread."""

    def __init__(self, owner, generation, value):
        super().__init__()
        self.owner = owner
        self.generation = generation
        self.value = value

    def run(self):
        # Serialise WMI writes. Older queued requests are discarded so a slow
        # earlier update cannot overwrite the value selected most recently.
        with self.owner._brightness_apply_lock:
            if self.generation != self.owner._brightness_apply_generation:
                return
            try:
                if not set_brightness(self.value):
                    logger.warning("Windows did not apply brightness %s%%", self.value)
            except Exception:
                logger.exception("Could not apply brightness")


class _WifiNameTask(QRunnable):
    def __init__(self, generation, signals):
        super().__init__()
        self.generation = generation
        self.signals = signals

    def run(self):
        try:
            name = get_wifi_connection_name()
        except Exception:
            logger.exception("Could not read connected Wi-Fi network name")
            name = None
        self.signals.completed.emit(self.generation, name)


class ControlSlider(QWidget):

    valueChanged = Signal(int)

    def __init__(self, parent, color):
        super().__init__(parent)
        self.value = 0
        self.color = QColor(color)
        self.hover = False
        self.dragging = False
        self.setCursor(Qt.PointingHandCursor)

    def set_value(self, value):
        self.value = max(0, min(100, int(value)))
        self.update()

    def _value_at(self, x):
        usable = max(1, self.width() - 12)
        fraction = min(1.0, max(0.0, (x - 6) / usable))
        return round(fraction * 100)

    def _set_from_x(self, x):
        value = self._value_at(x)
        if value != self.value:
            self.value = value
            self.update()
            self.valueChanged.emit(value)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)

        center_y = self.height() / 2
        thickness = 6 if self.hover or self.dragging else 4
        track = QColor(self.color)
        track.setAlpha(60)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(6, center_y - thickness / 2, self.width() - 12, thickness), thickness / 2, thickness / 2)

        filled = (self.width() - 12) * self.value / 100
        painter.setBrush(self.color)
        painter.drawRoundedRect(QRectF(6, center_y - thickness / 2, filled, thickness), thickness / 2, thickness / 2)
        if self.hover or self.dragging:
            painter.drawEllipse(QRectF(6 + filled - 6, center_y - 6, 12, 12))

    def enterEvent(self, event):
        self.hover = True
        self.update()

    def leaveEvent(self, event):
        self.hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self._set_from_x(event.position().x())

    def mouseMoveEvent(self, event):
        if self.dragging:
            self._set_from_x(event.position().x())

    def mouseReleaseEvent(self, event):
        if self.dragging:
            self.dragging = False
            self._set_from_x(event.position().x())
            self.update()


class SystemIsland(BaseIsland):

    def __init__(self, island_id, config):
        self.content_w = grid.PANEL_WIDTH
        self._rings = {}  # name: StateRing
        self._accent_source = None
        self.show_volume = config.get("volume", True)
        self.show_brightness = config.get("brightness", True)
        self.tile_layout = grid.arrange(config.get(grid.LAYOUT_KEY), grid.visible_tiles(config))
        self.content_h = grid.panel_height(self.content_w, self.tile_layout)
        self.tiles = {}
        self.actions = {}  # name: (button, icon label, title, state)
        self._shapes = {}  # name: (columns, rows)
        self._states = {}  # name: True, False or None
        self.handles = []
        self.editing = False
        self.dragging_tile = False
        self._drag_layout = None
        self._tile_animations = {}
        self._applied = None

        self.wifi_button = None
        self.bluetooth_button = None
        self.wifi_icon_label = None
        self.wifi_name_label = None
        self.wifi_state_label = None
        self.bluetooth_icon_label = None
        self.bluetooth_name_label = None
        self.bluetooth_state_label = None
        self.volume_label = None
        self.volume_slider = None
        self.volume_value = None
        self.brightness_label = None
        self.brightness_slider = None
        self.brightness_value = None
        self.battery_card = None
        self.battery_title = None
        self.battery_icon = None
        self.battery_percent = None
        self.battery_status = None
        self.volume_apply_timer = None
        self.brightness_apply_timer = None
        self.battery_timer = None
        self._slider_refresh_generation = 0
        self._slider_refresh_signals = _SliderRefreshSignals()
        self._brightness_apply_generation = 0
        self._brightness_apply_lock = threading.Lock()
        self._slider_refresh_signals.completed.connect(self._apply_slider_refresh)
        self.network_details = None
        self.network_detail_labels = {}
        self.network_loading_spinner = None
        self.network_loading_label = None
        self.network_details_signals = _NetworkDetailsSignals()
        self.network_details_signals.completed.connect(self._apply_network_details)
        self.network_details_loading = False
        self._wifi_name_generation = 0
        self._wifi_connection_name = None
        self._wifi_name_signals = _WifiNameSignals()
        self._wifi_name_signals.completed.connect(self._apply_wifi_connection_name)

        self.heading = None
        mute_state = get_mute()
        self.muted = bool(mute_state) if mute_state is not None else False
        self._muted_by_zero_volume = False
        self.content = None

        super().__init__(island_id, "system", config)

    def tick(self):
        was_open = self.is_open
        if self.dragging_tile:
            self.away = 0  # do not close while a tile is being dragged
        super().tick()
        if self.is_open and self.target_top.name() != self._accent_source:
            self._accent_source = self.target_top.name()
            for name in list(self._shapes):
                self._paint_tile(name)
        if was_open and not self.is_open and self.editing:
            self._set_editing(False)
        if self.is_open and not was_open:
            self._refresh_slider_values()
            self._refresh_actions()
        elif was_open and not self.is_open and self.network_details is not None:
            self._close_wifi_details()

    def build(self):

        if self.content is None:
            super().build()

        self.content.setGeometry(0, 0, self.content_w, self.content_h)

        if self.wifi_button is not None:
            self._refresh_states()
            return

        self.heading = QLabel("Control Center", self.content)
        self.heading.setGeometry(0, 14, self.content_w, 28)
        self.heading.setAlignment(Qt.AlignCenter)
        self.heading.setFont(QFont("Segoe UI", 13, QFont.DemiBold))
        self.heading.setStyleSheet("""
            QLabel {
                color: #dcffffff;
                background: transparent;
                border: none;
            }
        """)

        self.edit_button = QPushButton("Edit", self.content)
        self.edit_button.setCursor(Qt.PointingHandCursor)
        self.edit_button.setFocusPolicy(Qt.NoFocus)
        self.edit_button.clicked.connect(lambda: self._set_editing(not self.editing))
        self.edit_button.setStyleSheet(
            "QPushButton { color: #ffffff; background: #1effffff; border: none; "
            "border-radius: 11px; } QPushButton:hover { background: #36ffffff; }"
        )

        self._create_controls()
        self._create_actions()
        self._create_sliders()
        self._create_network_details()
        self._refresh_states()

    def _create_controls(self):
        tile_x = self._control_group_x()
        self.wifi_button = self._control_button(tile_x, CONTROL_TILE_Y, CONTROL_TILE_WIDTH, CONTROL_TILE_HEIGHT, "wifi", self._toggle_wifi, "Wi-Fi")

        self.bluetooth_button = self._control_button(tile_x, CONTROL_TILE_Y + CONTROL_TILE_HEIGHT + CONTROL_TILE_GAP, CONTROL_TILE_WIDTH, CONTROL_TILE_HEIGHT, "bluetooth", self._toggle_bluetooth, "Bluetooth")

    def _control_group_x(self):
        group_width = CONTROL_TILE_WIDTH + BATTERY_GAP + BATTERY_WIDTH
        return max(CONTROL_TILE_X, (self.content_w - group_width) // 2)

    def _create_sliders(self):
        # Do not query Windows from the UI thread during island construction.
        # Values are loaded asynchronously when the Control Center opens.
        self.volume_label, self.volume_slider, self.volume_value = (self._create_slider_row("Volume", "volume"))
        self.brightness_label, self.brightness_slider, self.brightness_value = (self._create_slider_row("Brightness", "brightness"))
        self._create_battery_card()

        self.volume_apply_timer = QTimer(self)
        self.volume_apply_timer.setSingleShot(True)
        self.volume_apply_timer.timeout.connect(self._apply_volume)

        self.brightness_apply_timer = QTimer(self)
        self.brightness_apply_timer.setSingleShot(True)
        self.brightness_apply_timer.timeout.connect(self._apply_brightness)

        self.battery_timer = QTimer(self)
        self.battery_timer.timeout.connect(self._refresh_battery)
        self.battery_timer.start(1_000)

        self._reposition_sliders()
        self._refresh_battery()
        if self.volume_slider.isEnabled() and self.volume_slider.value == 0:
            self._sync_mute_with_volume(0)

    def _create_battery_card(self):
        self.battery_card = QWidget(self.content)
        self.battery_card.setObjectName("battery_card")
        self.battery_card.setStyleSheet("""
            QWidget#battery_card {
                background-color: #1effffff;
                border: 1px solid #2affffff;
                border-radius: 18px;
            }
        """)

        self.battery_title = QLabel("Battery", self.battery_card)
        self.battery_title.setGeometry(6, 8, BATTERY_WIDTH - 12, 20)
        self.battery_title.setAlignment(Qt.AlignCenter)
        self.battery_title.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        self.battery_title.setStyleSheet("background: transparent; border: none;")

        self.battery_icon = QLabel(self.battery_card)
        self.battery_icon.setAlignment(Qt.AlignCenter)
        self.battery_icon.setStyleSheet("background: transparent; border: none;")

        self.battery_percent = QLabel("N/A", self.battery_card)
        self.battery_percent.setAlignment(Qt.AlignCenter)
        self.battery_percent.setFont(QFont("Segoe UI", 23, QFont.Bold))
        self.battery_percent.setStyleSheet("background: transparent; border: none;")

        self.battery_status = QLabel("Battery status unavailable", self.battery_card)
        self.battery_status.setAlignment(Qt.AlignCenter)
        self.battery_status.setFont(QFont("Segoe UI", 8))
        self.battery_status.setStyleSheet("background: transparent; border: none;")

    def _refresh_battery(self):
        if self.battery_icon is None:
            return

        status = get_battery_status()
        charging = status is not None and status["charging"] is True
        self.battery_icon.setPixmap(cells_pixmap(status))

        if status is None:
            self.battery_percent.setText("N/A")
            self.battery_status.setText("Battery status unavailable")
        elif not status["available"]:
            self.battery_percent.setText("No battery")
            self.battery_status.setText("Battery not detected")
        elif status["percent"] is None:
            self.battery_percent.setText("N/A")
            self.battery_status.setText("Battery percentage unavailable")
        else:
            percent = status["percent"]
            self.battery_percent.setText(f"{percent}%")
            if status.get("energy_saver"):
                details = "Energy saver"
            elif charging:
                details = "Charging"
            elif status["ac_online"] is True:
                details = "Fully charged" if percent == 100 else "Plugged in"
            elif status["ac_online"] is False:
                details = "On battery"
            else:
                details = "Power status unavailable"
            self.battery_status.setText(details)

    def _create_slider_row(self, label_text, control_name):
        card = QWidget(self.content)
        card.setObjectName("slider_card")
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setStyleSheet(
            "QWidget#slider_card { background-color: #1effffff; "
            "border: 1px solid #2affffff; border-radius: 18px; }"
        )
        self.tiles[control_name] = card
        label = QLabel(label_text, card)
        label.setFont(QFont("Segoe UI", 10, QFont.DemiBold))

        slider = ControlSlider(card, self.text_color or "#ffffff")
        slider.setToolTip(f"Adjust {label_text.lower()}")
        slider.valueChanged.connect(lambda value, name=control_name: self._slider_changed(name, value))

        value_label = QLabel("N/A", card)
        value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        value_label.setFont(QFont("Segoe UI", 10))

        slider.setEnabled(False)
        slider.setToolTip(f"Loading {label_text.lower()}…")

        return label, slider, value_label

    def _refresh_slider_values(self):
        refresh_volume = (self.volume_slider is not None and not self.volume_slider.dragging)
        refresh_brightness = (self.brightness_slider is not None and not self.brightness_slider.dragging)
        if not refresh_volume and not refresh_brightness:
            return

        self._slider_refresh_generation += 1
        task = _SliderRefreshTask(self._slider_refresh_generation, refresh_volume, refresh_brightness, self._slider_refresh_signals,)
        QThreadPool.globalInstance().start(task)

    def _apply_slider_refresh(self, generation, refresh_volume, volume, refresh_brightness, brightness):
        if generation != self._slider_refresh_generation or not self.is_open:
            return
        if refresh_volume:
            self._apply_slider_value(self.volume_slider, self.volume_value, volume)
            if volume == 0:
                self._sync_mute_with_volume(0)
        if refresh_brightness:
            self._apply_slider_value(self.brightness_slider, self.brightness_value, brightness)

    @staticmethod
    def _apply_slider_value(slider, value_label, value):
        if slider is None or value_label is None or slider.dragging:
            return
        slider.setEnabled(value is not None)
        if value is None:
            value_label.setText("N/A")
        else:
            slider.set_value(value)
            value_label.setText(f"{value}%")

    def _slider_changed(self, control_name, value):
        value_label = (self.volume_value if control_name == "volume" else self.brightness_value)
        timer = (self.volume_apply_timer if control_name == "volume" else self.brightness_apply_timer)
        if value_label is not None:
            value_label.setText(f"{value}%")
        if timer is not None:
            timer.start(120)

    def _apply_volume(self):
        if self.volume_slider is not None and self.volume_slider.isEnabled():
            value = self.volume_slider.value
            set_volume(value)
            self._sync_mute_with_volume(value)

    def _sync_mute_with_volume(self, volume):
        if volume == 0 and not self.muted:
            if set_mute(True):
                self._muted_by_zero_volume = True
        elif volume > 0 and self._muted_by_zero_volume:
            if set_mute(False):
                self._muted_by_zero_volume = False

        actual = get_mute()
        if actual is not None:
            self.muted = actual

    def _apply_brightness(self):
        if self.brightness_slider is None or not self.brightness_slider.isEnabled():
            return

        self._brightness_apply_generation += 1
        task = _BrightnessApplyTask(
            self,
            self._brightness_apply_generation,
            self.brightness_slider.value,
        )
        QThreadPool.globalInstance().start(task)

    def _reposition_sliders(self):
        """Place every tile on the grid and fit its contents to its size."""
        if self.wifi_button is None or self.battery_card is None:
            return
        self.tiles.update(wifi=self.wifi_button, bluetooth=self.bluetooth_button,
                          battery=self.battery_card,
                          **{name: parts[0] for name, parts in self.actions.items()})
        self.tile_layout = grid.arrange(
            self.config.get(grid.LAYOUT_KEY), grid.visible_tiles(self.config)
        )
        for name, tile in self.tiles.items():
            tile.setVisible(name in self.tile_layout)
        for name, place in self.tile_layout.items():
            rect = grid.tile_rect(self.content_w, *place)
            self.tiles[name].setGeometry(rect)
            self._fit_tile(name, rect.width(), rect.height(), place[2], place[3])

        self._set_height(grid.panel_height(self.content_w, self.tile_layout))
        for handle in self.handles:
            handle.setGeometry(self.tiles[handle.name].geometry())
            handle.raise_()
        self.heading.setGeometry(0, 12, self.content_w, 28)
        self.edit_button.setGeometry(self.content_w - grid.MARGIN - 52, 15, 52, 22)
        self.edit_button.show()

    def _fit_tile(self, name, width, height, columns, rows):
        if name in ("volume", "brightness"):
            label, slider, value = (
                (self.volume_label, self.volume_slider, self.volume_value)
                if name == "volume" else
                (self.brightness_label, self.brightness_slider, self.brightness_value)
            )
            top = height // 2 - 24
            label.setGeometry(12, top + 4, width - 54, 20)
            value.setGeometry(width - 48, top + 4, 36, 20)
            slider.setGeometry(12, top + 27, width - 24, 20)
            for widget in (label, slider, value):
                widget.show()
        elif name == "battery":
            icon, percent, status = self.battery_icon, self.battery_percent, self.battery_status
            self.battery_icon.setScaledContents(True)
            self.battery_title.setVisible(rows > 1)
            status.setVisible(rows > 1)
            icon.setVisible(True)
            percent.setFont(QFont("Segoe UI", 20 if rows > 1 else 11, QFont.Bold))
            if rows > 1:
                self.battery_title.setGeometry(4, 6, width - 8, 18)
                icon.setGeometry((width - 90) // 2, 30, 90, 45)
                percent.setGeometry(4, height - 56, width - 8, 32)
                status.setGeometry(4, height - 24, width - 8, 18)
            elif columns > 1:
                icon.setGeometry(10, (height - 26) // 2, 52, 26)
                percent.setGeometry(64, 0, width - 70, height)
            else:  # a circle: cells above the number
                icon.setGeometry((width - 44) // 2, height // 2 - 22, 44, 22)
                percent.setGeometry(0, height // 2 + 2, width, 20)
        else:
            icon, title, state = self._tile_parts(name)
            self._shapes[name] = (columns, rows)
            title.setVisible(columns > 1)
            state.setVisible(columns > 1)
            if columns == 1:  # a circle
                icon.setGeometry(0, 0, width, height)
            elif rows == 1:  # a pill with a round icon chip
                chip = height - 16
                icon.setGeometry(8, 8, chip, chip)
                title.setGeometry(chip + 16, height // 2 - 19, width - chip - 26, 20)
                state.setGeometry(chip + 16, height // 2 + 1, width - chip - 26, 18)
            else:  # a soft square
                icon.setGeometry(14, 14, 52, 52)
                title.setGeometry(18, height - 50, width - 28, 20)
                state.setGeometry(18, height - 30, width - 28, 18)
            self._paint_tile(name)
            if self._wifi_connection_name and name == "wifi":
                self._set_wifi_connection_label(self._wifi_connection_name)

    def _create_actions(self):
        for name, (label, _, _) in grid.ACTIONS.items():
            button = QPushButton(self.content)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)
            button.setToolTip(label)
            icon, title, state = QLabel(button), QLabel(label, button), QLabel(button)
            icon.setAlignment(Qt.AlignCenter)
            title.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            state.setFont(QFont("Segoe UI", 8))
            for part in (icon, title, state):
                part.setAttribute(Qt.WA_TransparentForMouseEvents)
            button.clicked.connect(lambda _=False, n=name: self._run_action(n))
            self.actions[name] = (button, icon, title, state)

    def _run_action(self, name):
        if name in ONE_SHOT:
            self.is_open = False  # get out of the way of what opens next
            ONE_SHOT[name]()
            return
        TOGGLES[name][1]()
        self._refresh_actions()

    def _refresh_actions(self):
        for name in self.actions:
            self._states[name] = TOGGLES[name][0]() if name in TOGGLES else False
            state = self._states[name]
            if name == "mic":
                text = "Muted" if state else "On" if state is False else "N/A"
            elif name in TOGGLES:
                text = "On" if state else "Off" if state is False else "N/A"
            else:
                text = "Open"
            self.actions[name][3].setText(text)
            self._paint_tile(name)

    def _tile_parts(self, name):
        if name in self.actions:
            return self.actions[name][1:]
        if name == "wifi":
            return self.wifi_icon_label, self.wifi_name_label, self.wifi_state_label
        return (self.bluetooth_icon_label, self.bluetooth_name_label,
                self.bluetooth_state_label)

    def _paint_tile(self, name):
        """Colour one tile: circle, pill or square depending on its size."""
        button = (self.actions[name][0] if name in self.actions else
                  self.wifi_button if name == "wifi" else self.bluetooth_button)
        if button is None or name not in self._shapes:
            return
        columns, rows = self._shapes[name]
        on = self._states.get(name) is True
        height = self.tiles[name].height() if name in self.tiles else 0
        radius = 22 if rows > 1 else max(1, height // 2)
        accent = self._accent()
        tint = f"{accent.red()}, {accent.green()}, {accent.blue()}"
        fill, hover = (
            (f"rgba({tint}, 55)", f"rgba({tint}, 80)") if on
            else ("#16ffffff", "#2affffff")
        )
        button.setStyleSheet(
            f"QPushButton {{ background: {fill}; border: none; "
            f"border-radius: {radius}px; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
        )
        icon, title, state = self._tile_parts(name)
        ink = QColor(accent if on else self.text_color or "#ffffff")
        for label in (title, state):
            label.setStyleSheet(
                f"color: {self.text_color or '#ffffff'}; background: transparent;"
            )
        ring = self._rings.get(name)
        if ring is None:
            ring = self._rings[name] = grid.StateRing(button)
            ring.show()
        ring.setGeometry(button.rect())
        ring.radius, ring.color = radius, accent
        ring.set_on(on)
        ring.update()
        chip = "transparent" if columns == 1 else f"rgba({tint}, 60)" if on else "#1cffffff"
        icon.setStyleSheet(
            f"color: {ink.name()}; background: {chip}; "
            f"border-radius: {icon.height() // 2}px;"
        )
        if name in self.actions:
            _, code, fallback = grid.ACTIONS[name]
            if name == "mic" and on:
                code = 0xEC54  # crossed-out microphone while muted
            elif name == "dark" and not on:
                code = 0xE706  # sun in light mode, moon in dark mode
            families = QFontDatabase.families()
            family = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets")
                           if f in families), None)
            icon.setFont(QFont(family, 13) if family else QFont("Segoe UI", 9))
            icon.setText(chr(code) if family else fallback)
        else:
            kind = name if on else f"{name}_off"
            icon.setPixmap(make_icon(kind, ink, circular=False).pixmap(QSize(24, 24)))

    def _accent(self):
        """A bright shade of the island's own background colour."""
        base = self.target_top
        if base.hsvSaturation() < 40:  # black or grey backgrounds
            return QColor("#8ee6c4")
        return QColor.fromHsv(base.hsvHue(), 110, 255)

    def _set_height(self, height):
        if height == self.content_h and self.height() == height:
            return
        self.content_h = height
        self.resize(self.content_w, height)
        self.content.setGeometry(0, 0, self.content_w, height)
        self.apply_shape()

    # -- editing the grid ---------------------------------------------------

    def _set_editing(self, editing):
        self.editing = editing
        self.dragging_tile = False
        self.edit_button.setText("Done" if editing else "Edit")
        self._reposition_sliders()
        self._show_handles()

    def _show_handles(self):
        for handle in self.handles:
            handle.hide()
            handle.deleteLater()
        self.handles = []
        if not self.editing:
            return
        for name in self.tile_layout:
            handle = grid.EditHandle(self.content, name, self)
            handle.setGeometry(self.tiles[name].geometry())
            handle.show()
            self.handles.append(handle)

    def start_drag(self, name):
        self._stop_tile_animations()
        self.dragging_tile = True
        self._drag_layout = dict(self.tile_layout)
        self.tiles[name].raise_()
        next(h for h in self.handles if h.name == name).raise_()
        # One spare row, so a tile dragged downwards is not clipped.
        self._set_height(self.content_h + grid.cell_size(self.content_w) + grid.GAP)

    def _layout_at(self, name, position):
        """The layout that results from dropping ``name`` at ``position``."""
        _, _, w, h = self.tile_layout[name]
        step = grid.cell_size(self.content_w) + grid.GAP
        origin = grid.tile_rect(self.content_w, 0, 0, 1, 1).topLeft()
        x = max(0, min(round((position.x() - origin.x()) / step), grid.COLUMNS - w))
        y = max(0, min(round((position.y() - origin.y()) / step), 20))
        wanted = dict(self.tile_layout)
        wanted[name] = (x, y, w, h)
        return grid.arrange(wanted, list(wanted), first=name)

    def drag_tile(self, name, position):
        """Carry the tile with the pointer and let the others make room."""
        self.tiles[name].move(position)
        layout = self._layout_at(name, position)
        if layout != self._drag_layout:
            self._drag_layout = layout
            for other, place in layout.items():
                if other != name:
                    self._glide(other, grid.tile_rect(self.content_w, *place))

    def drop_tile(self, name, position):
        layout = self._layout_at(name, position)
        self.dragging_tile = False
        for other, place in layout.items():
            self._glide(other, grid.tile_rect(self.content_w, *place))
        self._store(layout)
        QTimer.singleShot(180, self._finish_move)

    def _glide(self, name, rect):
        """Slide a tile and its edit handle to ``rect``."""
        widgets = [self.tiles[name]] + [h for h in self.handles if h.name == name]
        for index, widget in enumerate(widgets):
            key = (name, index)
            animation = self._tile_animations.get(key)
            if animation is not None:
                animation.stop()
            animation = QPropertyAnimation(widget, b"geometry", self)
            animation.setDuration(160)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            animation.setStartValue(widget.geometry())
            animation.setEndValue(rect)
            animation.start()
            self._tile_animations[key] = animation

    def _stop_tile_animations(self):
        for animation in self._tile_animations.values():
            animation.stop()
        self._tile_animations = {}

    def _finish_move(self):
        if not self.dragging_tile:
            self._stop_tile_animations()
            self._reposition_sliders()

    def resize_tile(self, name):
        x, y, w, h = self.tile_layout[name]
        sizes = grid.SIZES[name]
        w, h = sizes[(sizes.index((w, h)) + 1) % len(sizes)]
        self._save_layout(name, (min(x, grid.COLUMNS - w), y, w, h))

    def _save_layout(self, name, place):
        wanted = dict(self.tile_layout)
        wanted[name] = place
        self._store(grid.arrange(wanted, list(wanted), first=name))
        # Deferred: this runs inside a handle's own mouse event.
        QTimer.singleShot(0, self._reposition_sliders)

    def _store(self, layout):
        self.tile_layout = layout
        tiles = {key: list(value) for key, value in layout.items()}
        self.config[grid.LAYOUT_KEY] = tiles
        try:
            data = settings.load()
            for island in data.get("islands", []):
                if island.get("id") == self.island_id:
                    island[grid.LAYOUT_KEY] = tiles
            settings.save(data)
        except OSError:
            logger.exception("Could not save the Control Center layout")

    def _control_button(self, x, y, width, height, kind, callback, tooltip):
        button = QPushButton(self.content)
        button.setGeometry(x, y, width, height)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setToolTip(tooltip)
        if kind == "wifi":
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(self._open_wifi_details)

        icon_label = QLabel(button)
        icon_label.setGeometry(14, (height - 32) // 2, 32, 32)
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        name_label = QLabel(tooltip, button)
        name_label.setGeometry(56, 16, width - 68, 20)
        name_label.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        state_label = QLabel("On", button)
        state_label.setGeometry(56, 37, width - 68, 18)
        state_label.setFont(QFont("Segoe UI", 8))
        state_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        if kind == "wifi":
            self.wifi_icon_label = icon_label
            self.wifi_name_label = name_label
            self.wifi_state_label = state_label
        else:
            self.bluetooth_icon_label = icon_label
            self.bluetooth_name_label = name_label
            self.bluetooth_state_label = state_label

        button.clicked.connect(callback)
        return button

    def _create_network_details(self):
        card = QWidget(self.content)
        card.setGeometry(20, 54, self.content_w - 40, self.content_h - 68)
        card.setStyleSheet("""
            QWidget {
                background-color: #1effffff;
                border: 1px solid #2affffff;
                border-radius: 18px;
            }
        """)
        card.hide()
        self.network_details = card
        self.network_details_animation = QPropertyAnimation(
            card, b"geometry", self
        )
        self.network_details_animation.setDuration(260)
        self.network_details_animation.setEasingCurve(QEasingCurve.OutCubic)

        self.network_loading_spinner = _LoadingSpinner(card)
        self.network_loading_spinner.move(
            (card.width() - self.network_loading_spinner.width()) // 2,
            max(72, card.height() // 2 - 25),
        )

        self.network_loading_label = QLabel(
            "Loading Wi-Fi details...", card
        )
        self.network_loading_label.setGeometry(
            18,
            self.network_loading_spinner.y() + 34,
            card.width() - 36,
            22,
        )
        self.network_loading_label.setAlignment(Qt.AlignCenter)
        self.network_loading_label.setFont(QFont("Segoe UI", 9))
        self.network_loading_label.setStyleSheet(
            "background: transparent; border: none; color: #d8ffffff;"
        )
        self.network_loading_label.hide()

        close = QPushButton(card)
        close.setGeometry(card.width() - 38, 12, 26, 26)
        close.setIcon(make_icon("close", QColor("#ffffff")))
        close.setIconSize(QSize(16, 16))
        close.setCursor(Qt.PointingHandCursor)
        close.setFocusPolicy(Qt.NoFocus)
        close.setStyleSheet("""
            QPushButton {
                background: #22ffffff;
                border: none;
                border-radius: 13px;
            }
            QPushButton:hover { background: #36ffffff; }
        """)
        close.clicked.connect(self._close_wifi_details)

        fields = (
            ("network", "Network"),
            ("status", "Status"),
            ("signal", "Signal"),
            ("protocol", "Protocol"),
            ("channel", "Channel"),
            ("security", "Security"),
            ("ip", "IP address"),
            ("gateway", "Gateway"),
            ("dns", "DNS"),
            ("speed", "Speed"),
        )
        row_height = 38
        card_height = card.height()
        available_height = card_height - 48
        columns = 2
        rows = (len(fields) + columns - 1) // columns
        row_height = min(row_height, max(24, available_height // rows))
        column_width = (card.width() - 36) // columns

        for index, (key, label_text) in enumerate(fields):
            column = index % columns
            row = index // columns
            x = 18 + column * column_width
            y = 46 + row * row_height

            label = QLabel(label_text, card)
            label.setGeometry(x, y, column_width - 12, 16)
            label.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            label.setStyleSheet("background: transparent; border: none; color: #aaffffff;")

            value = QLabel("Loading...", card)
            value.setGeometry(x, y + 14, column_width - 12, row_height - 14)
            value.setFont(QFont("Segoe UI", 9))
            value.setStyleSheet("background: transparent; border: none;")
            value.setWordWrap(True)
            label.hide()
            value.hide()
            self.network_detail_labels[key] = (label, value)

    def _set_network_details_loading(self, loading):
        """Show the spinner until the complete details request has finished."""
        if self.network_loading_spinner is not None:
            if loading:
                self.network_loading_spinner.start()
            else:
                self.network_loading_spinner.stop()

        if self.network_loading_label is not None:
            self.network_loading_label.setVisible(loading)

        for label, value in self.network_detail_labels.values():
            label.setVisible(not loading)
            value.setVisible(not loading)

    def _open_wifi_details(self, _pos=None):
        if self.network_details is None:
            return

        if not self.network_details.isVisible():
            self._set_editing(False)
            for widget in (*self.tiles.values(), self.edit_button):
                widget.hide()
            self._set_height(PANEL_MIN_HEIGHT)
            self.network_details.setGeometry(
                20, 54, self.content_w - 40, self.content_h - 68
            )
            self.heading.setText("Wi-Fi Details")
            self.heading.show()
            target_geometry = self.network_details.geometry()
            self.network_details_animation.stop()
            start_geometry = target_geometry.translated(0, 16)
            self.network_details.setGeometry(
                start_geometry
            )
            self.network_details.show()
            self.network_details.raise_()
            self.network_details_animation.setStartValue(start_geometry)
            self.network_details_animation.setEndValue(target_geometry)
            self.network_details_animation.start()

        self._set_network_details_loading(True)

        if not self.network_details_loading:
            self.network_details_loading = True
            task = _NetworkDetailsTask(self.network_details_signals)
            QThreadPool.globalInstance().start(task)

    def _close_wifi_details(self):
        if self.network_loading_spinner is not None:
            self.network_loading_spinner.stop()
        if self.network_loading_label is not None:
            self.network_loading_label.hide()
        if self.network_details_animation is not None:
            self.network_details_animation.stop()
        if self.network_details is not None:
            self.network_details.hide()
            self.network_details.setGeometry(
                20, 54, self.content_w - 40, self.content_h - 68
            )
        if self.heading is not None:
            self.heading.setText("Control Center")
        self.heading.show()
        self._reposition_sliders()

    def _apply_network_details(self, details):
        self.network_details_loading = False
        if details is None:
            details = {"network": "Unavailable", "status": "Unavailable", "signal": "N/A",
                       "protocol": "N/A", "channel": "N/A", "security": "N/A",
                       "ip": "N/A", "gateway": "N/A", "dns": "N/A", "speed": "N/A"}
        for key, (_label, value) in self.network_detail_labels.items():
            if key == "network":
                value_text = details.get("network", details.get("ssid", "N/A"))
            else:
                value_text = details.get(key, "N/A")
            value.setText(str(value_text))
        self._set_network_details_loading(False)

    def _style_tile(self, button, enabled, status):
        if button is None:
            return

        button.setToolTip(status)
        name = "wifi" if button is self.wifi_button else "bluetooth"
        self._states[name] = enabled
        _, _, state_label = self._tile_parts(name)
        if state_label is not None:
            state_label.setText("On" if enabled is True else "Off" if enabled is False else "N/A")
        self._paint_tile(name)
        if name == "wifi" and state_label is not None:
            state_label.setToolTip(status)
            if enabled is True and self._wifi_connection_name:
                self._set_wifi_connection_label(self._wifi_connection_name)

    def _refresh_states(self):

        wifi_on = get_wifi_state()
        bluetooth_on = get_bluetooth_state()
        self._refresh_actions()

        if self.wifi_button:
            if wifi_on is not True:
                self._wifi_connection_name = None
            self._style_tile(self.wifi_button, wifi_on, ("Wi-Fi is on" if wifi_on is True else "Wi-Fi is off" if wifi_on is False else "Wi-Fi state unavailable"))
            self._wifi_name_generation += 1
            if wifi_on is True:
                if not self._wifi_connection_name and self.wifi_state_label is not None:
                    self.wifi_state_label.setText("Loading...")
                    self.wifi_state_label.setToolTip(
                        "Reading connected Wi-Fi network name"
                    )
                    self.wifi_button.setToolTip(
                        "Reading connected Wi-Fi network name"
                    )
                task = _WifiNameTask(
                    self._wifi_name_generation, self._wifi_name_signals
                )
                QThreadPool.globalInstance().start(task)

        if self.bluetooth_button:
            self._style_tile(self.bluetooth_button, bluetooth_on, ("Bluetooth is on" if bluetooth_on is True else "Bluetooth is off" if bluetooth_on is False else "Bluetooth state unavailable"))

    def _apply_wifi_connection_name(self, generation, name):
        if generation != self._wifi_name_generation:
            return
        if self.wifi_state_label is None or self.wifi_button is None:
            return
        self._wifi_connection_name = name or None
        if not self._wifi_connection_name:
            self.wifi_state_label.setText("Not connected")
            self.wifi_state_label.setToolTip(
                "Wi-Fi is on, but no connected network was detected"
            )
            self.wifi_button.setToolTip(
                "Wi-Fi is on, but no connected network was detected"
            )
            return
        self._set_wifi_connection_label(self._wifi_connection_name)

    def _set_wifi_connection_label(self, name):
        if self.wifi_state_label is None or self.wifi_button is None:
            return
        text = QFontMetrics(self.wifi_state_label.font()).elidedText(
            name, Qt.ElideRight, self.wifi_state_label.width()
        )
        self.wifi_state_label.setText(text)
        self.wifi_state_label.setToolTip(name)
        self.wifi_button.setToolTip(f"Connected to {name}")

    def _toggle_wifi(self):
        if not toggle_wifi():
            self._style_tile(self.wifi_button, None, "Unable to change Wi-Fi state")
            return

        QTimer.singleShot(650, self._refresh_states)

    def _toggle_bluetooth(self):
        if not toggle_bluetooth():
            self._style_tile(self.bluetooth_button, None, "Unable to change Bluetooth state")
            return
        QTimer.singleShot(900, self._refresh_states)

    def closed_goal(self):
        return self.closed_w, self.closed_h

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name
        color = QColor(name).name()
        for label in (self.heading, self.wifi_name_label, self.wifi_state_label, self.bluetooth_name_label, self.bluetooth_state_label, self.volume_label, self.volume_value, self.brightness_label, self.brightness_value, self.battery_title, self.battery_percent, self.battery_status,):
            if label is not None:
                label.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        for slider in (self.volume_slider, self.brightness_slider):
            if slider is not None:
                slider.color = QColor(name)
                slider.update()
        self._refresh_states()
        self._refresh_battery()

    def apply_settings(self):
        # Saving a tile position also reloads the settings. Redrawing the whole
        # panel for that caused flicker, so skip it when nothing else changed.
        others = {k: v for k, v in self.config.items() if k != grid.LAYOUT_KEY}
        if others == self._applied:
            if not self.dragging_tile and not (
                self.network_details is not None and self.network_details.isVisible()
            ):
                self._reposition_sliders()
            return
        self._applied = others
        super().apply_settings()

        self.show_volume = self.config.get("volume", True)
        self.show_brightness = self.config.get("brightness", True)
        self.content_w = grid.PANEL_WIDTH

        if self.content is not None:
            self.resize(self.content_w, self.content_h)
            self.content.setGeometry(0, 0, self.content_w, self.content_h)

            if self.wifi_button is not None:
                self._reposition_controls()
            if self.network_details is not None:
                self.network_details.setGeometry(
                    20, 54, self.content_w - 40, self.content_h - 68
                )
                if self.network_loading_spinner is not None:
                    self.network_loading_spinner.move(
                        (self.network_details.width() - self.network_loading_spinner.width()) // 2,
                        max(72, self.network_details.height() // 2 - 25),
                    )
                if self.network_loading_label is not None:
                    self.network_loading_label.setGeometry(
                        18,
                        self.network_loading_spinner.y() + 34,
                        self.network_details.width() - 36,
                        22,
                    )
            self.place()
            self.apply_shape()

        self._refresh_states()

    def _reposition_controls(self):
        self._reposition_sliders()
