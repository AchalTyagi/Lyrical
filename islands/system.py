
"""System island — compact Windows controls in a macOS-style panel."""

from PySide6.QtCore import (
    QEasingCurve, QObject, QPropertyAnimation,
    QRunnable, QRectF, QSize, Qt, QThreadPool, QTimer, Signal,
)
import threading

from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from core.logging_config import get_logger
from core.base import BaseIsland, WIDTH
from core.icons import make_icon
from core.controls import toggle_wifi, toggle_bluetooth, set_mute, get_mute, get_wifi_state, get_wifi_connection_name, get_bluetooth_state, get_volume, set_volume, get_brightness, set_brightness, get_battery_status, get_wifi_network_details
logger = get_logger(__name__)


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


def _battery_icon_appearance(status):
    if status and status.get("available") and status.get("energy_saver"):
        return "battery", "#ff9f0a"
    if status and status.get("available") and (status.get("charging") is True or status.get("ac_online") is True):
        return "battery_charging", "#34c759"
    return "battery", "#ffffff"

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
        self.content_w = max(config.get("open_width", 340), PANEL_MIN_WIDTH)
        self.show_volume = config.get("volume", True)
        self.show_brightness = config.get("brightness", True)
        self.content_h = self._content_height(config)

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
        super().tick()
        if self.is_open and not was_open:
            self._refresh_slider_values()
        elif was_open and not self.is_open and self.network_details is not None:
            self._close_wifi_details()

    @staticmethod
    def _content_height(config):
        return max(config.get("open_height", 140), PANEL_MIN_HEIGHT)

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

        self._create_controls()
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
        icon_kind, icon_color = _battery_icon_appearance(status)
        self.battery_icon.setPixmap(make_icon(icon_kind, QColor(icon_color)).pixmap(QSize(88, 88)))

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
        label = QLabel(label_text, self.content)
        label.setFont(QFont("Segoe UI", 10, QFont.DemiBold))

        slider = ControlSlider(self.content, self.text_color or "#ffffff")
        slider.setToolTip(f"Adjust {label_text.lower()}")
        slider.valueChanged.connect(lambda value, name=control_name: self._slider_changed(name, value))

        value_label = QLabel("N/A", self.content)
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
        if self.battery_card is not None:
            group_x = self._control_group_x()
            battery_x = group_x + CONTROL_TILE_WIDTH + BATTERY_GAP
            self.battery_card.setGeometry(battery_x, CONTROL_TILE_Y, BATTERY_WIDTH, BATTERY_HEIGHT,)
            card_width = self.battery_card.width()
            self.battery_icon.setGeometry((card_width - 88) // 2, 24, 88, 88)
            self.battery_percent.setGeometry(4, 93, card_width - 8, 34)
            self.battery_status.setGeometry(6, 132, card_width - 12, 18)

        if self.brightness_label is not None:
            self.brightness_label.setVisible(self.show_brightness)
            self.brightness_slider.setVisible(self.show_brightness)
            self.brightness_value.setVisible(self.show_brightness)
            slider_width = min(CONTROL_SLIDER_WIDTH, self.content_w - 48)
            slider_x = (self.content_w - slider_width) // 2
            self.brightness_label.setGeometry(slider_x, BRIGHTNESS_LABEL_Y, 110, 20)
            self.brightness_value.setGeometry(slider_x + slider_width - 48, BRIGHTNESS_LABEL_Y, 48, 20)
            self.brightness_slider.setGeometry(slider_x, BRIGHTNESS_SLIDER_Y, slider_width, 20)

        if self.volume_label is not None:
            self.volume_label.setVisible(self.show_volume)
            self.volume_slider.setVisible(self.show_volume)
            self.volume_value.setVisible(self.show_volume)
            slider_width = min(CONTROL_SLIDER_WIDTH, self.content_w - 48)
            slider_x = (self.content_w - slider_width) // 2
            self.volume_label.setGeometry(slider_x, VOLUME_LABEL_Y, 110, 20)
            self.volume_value.setGeometry(slider_x + slider_width - 48, VOLUME_LABEL_Y, 48, 20)
            self.volume_slider.setGeometry(slider_x,VOLUME_SLIDER_Y, slider_width,20)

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
            for widget in (
                self.wifi_button, self.bluetooth_button,
                self.battery_card, self.volume_label, self.volume_slider,
                self.volume_value, self.brightness_label, self.brightness_slider,
                self.brightness_value,
            ):
                if widget is not None:
                    widget.hide()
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
        for widget in (
            self.heading, self.wifi_button, self.bluetooth_button,
            self.battery_card,
        ):
            if widget is not None:
                widget.show()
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

        icon_color = QColor(self.text_color or "#ffffff")
        if enabled is not True:
            icon_color.setAlpha(170)

        if enabled is True:
            background, hover_background, pressed_background = (
                "#30000000", "#40000000", "#50000000"
            )
            border, hover_border = "#36ffffff", "#4affffff"
        else:
            background, hover_background, pressed_background = (
                "#1effffff", "#2affffff", "#36ffffff"
            )
            border, hover_border = "#2affffff", "#43ffffff"

        button.setStyleSheet(f"""
            QPushButton {{
                background-color: {background};
                border: 1px solid {border};
                border-radius: 18px;
                padding: 0px;
                text-align: left;
            }}
            QPushButton:hover {{
                background-color: {hover_background};
                border: 1px solid {hover_border};
            }}
            QPushButton:pressed {{ background-color: {pressed_background}; }}
        """)

        if button is self.wifi_button:
            kind = "wifi" if enabled is True else "wifi_off"
            state_label = self.wifi_state_label
        else:
            kind = "bluetooth" if enabled is True else "bluetooth_off"
            state_label = self.bluetooth_state_label

        icon_label = (self.wifi_icon_label if button is self.wifi_button else self.bluetooth_icon_label)
        if icon_label is not None:
            icon_label.setPixmap(make_icon(kind, icon_color, circular=False).pixmap(QSize(30, 30)))
        if state_label is not None:
            state_label.setText("On" if enabled is True else "Off" if enabled is False else "N/A")
            if button is self.wifi_button:
                state_label.setToolTip(status)
                if enabled is True and self._wifi_connection_name:
                    self._set_wifi_connection_label(self._wifi_connection_name)

    def _refresh_states(self):

        wifi_on = get_wifi_state()
        bluetooth_on = get_bluetooth_state()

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
        super().apply_settings()

        self.show_volume = self.config.get("volume", True)
        self.show_brightness = self.config.get("brightness", True)
        self.content_w = max(self.config.get("open_width", self.content_w), PANEL_MIN_WIDTH)

        self.content_h = self._content_height(self.config)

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
        tile_x = self._control_group_x()
        if self.wifi_button is not None:
            self.wifi_button.setGeometry(tile_x, CONTROL_TILE_Y,CONTROL_TILE_WIDTH, CONTROL_TILE_HEIGHT)
        if self.bluetooth_button is not None:
            self.bluetooth_button.setGeometry(tile_x, CONTROL_TILE_Y + CONTROL_TILE_HEIGHT + CONTROL_TILE_GAP, CONTROL_TILE_WIDTH, CONTROL_TILE_HEIGHT)

        if self.heading is not None:
            self.heading.setGeometry(
                0, 14, self.content_w, 28
            )
        self._reposition_sliders()
