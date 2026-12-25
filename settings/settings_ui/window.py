"""Settings editor window for Lyrical.

Standalone PySide6 window launched from the tray menu (LyricsBox) or the
music island button. Loads settings.json via settings.load(), renders editable
forms per category inside scrollable pages, and writes changes back atomically
with settings.save().
"""

import copy
import os
import sys

from core.logging_config import get_logger
from core.child_processes import close_managed_processes, start_managed_process

logger = get_logger(__name__)

import ctypes

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QSize, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QStackedWidget, QScrollArea, QLabel,
    QCheckBox, QSpinBox, QSlider, QComboBox, QLineEdit, QPushButton,
    QColorDialog, QGroupBox, QFrame, QGridLayout, QAbstractSpinBox,
    QFormLayout, QMessageBox, QSizePolicy, QToolButton,
)

import settings
from core.base import WIDTH as MUSIC_ISLAND_WIDTH
from .face_gallery import ClockFaceGallery
from .preview import LivePreview
from .theme import COLORS, SPACING, STYLESHEET



def spec(key, label, kind, **kwargs):
    """Create one settings specification containing its key, label, type, and limits."""
    s = {"key": key, "label": label, "type": kind}
    s.update(kwargs)
    return s


def bool_spec(key, label, default=False):
    """Create a checkbox setting specification."""
    return spec(key, label, "bool", default=default)


def int_spec(key, label, default=0, minimum=0, maximum=9999, step=1, unit=""):
    """Create a spin-box setting specification."""
    return spec(key, label, "int", default=default, minimum=minimum,
                maximum=maximum, step=step, unit=unit)


def slider_spec(
    key, label, default=0, minimum=0, maximum=9999, step=1, unit=""
):
    """Create a slider setting specification."""
    return spec(key, label, "slider", default=default, minimum=minimum,
                maximum=maximum, step=step, unit=unit)


def combo_spec(key, label, options, default=None):
    """Create a dropdown setting specification."""
    return spec(key, label, "combo", options=options, default=default)


def color_spec(key, label):
    """Create a text-and-color-picker setting specification."""
    return spec(key, label, "color")



GENERAL_SPECS = [
    bool_spec("box_enabled", "Enable lyrics box", default=True),
    combo_spec("box_position", "Box position",
               ["bottom", "top", "center", "custom"], default="bottom"),
    int_spec("custom_x", "Custom X", default=0, maximum=9999, unit=" px"),
    int_spec("custom_y", "Custom Y", default=0, maximum=9999, unit=" px"),
    slider_spec("box_width", "Box width", default=900, maximum=3000, unit="px"),
    slider_spec("box_height", "Box height", default=140, maximum=2000, unit="px"),
    slider_spec("opacity", "Opacity", default=220, maximum=255),
    combo_spec("background_mode", "Background mode",
               ["cover", "solid"], default="cover"),
    color_spec("solid_top", "Solid top color"),
    color_spec("solid_bottom", "Solid bottom color"),
    bool_spec("click_through", "Click-through", default=False),
    combo_spec("font_family", "Font family",
               ["Georgia", "Segoe UI", "Times New Roman", "Arial"], default="Georgia"),
    slider_spec("font_size", "Font size", default=20, minimum=8, maximum=72, unit="pt"),
    bool_spec("font_bold", "Font bold", default=False),
    combo_spec("lyrics_language", "Lyrics language",
               ["original", "english", "romanized"], default="original"),
    bool_spec("ask_on_close", "Ask on close", default=True),
]

COMMON_ISLAND_SPECS = [
    bool_spec("enabled", "Enable island", default=True),
    combo_spec("position", "Position", ["left", "center", "right"], default="center"),
    slider_spec("opacity", "Opacity", default=98, maximum=100, unit="%"),
    slider_spec("closed_width", "Closed width", default=160, maximum=600,
                unit="px"),
    slider_spec("closed_height", "Closed height", default=8, maximum=200,
                unit="px"),
    slider_spec("radius", "Corner radius", default=36, maximum=120, unit="px"),
    slider_spec("top_gap", "Top gap (px)", default=0, maximum=200, unit="px"),
    combo_spec("speed", "Animation speed", ["slow", "normal", "fast"], default="normal"),
    slider_spec(
        "delay", "Hide delay (ms)", default=330, maximum=5000, step=10,
        unit="ms",
    ),
    combo_spec("background_mode", "Background mode",
               ["cover", "solid", "gradient", "black"], default="cover"),
    color_spec("color", "Color"),
    color_spec("color_top", "Gradient top color"),
    color_spec("color_bottom", "Gradient bottom color"),
    color_spec("text_color", "Text color"),
]

MUSIC_ISLAND_SPECS = COMMON_ISLAND_SPECS + [
    bool_spec("show_album", "Show album", default=True),
    bool_spec("show_lyrics", "Show lyrics", default=False),
    slider_spec("lyric_width", "Lyric width", default=380, maximum=1000, unit="px"),
]

CLOCK_FACE_LABELS = {
    "digital": "Digital (24-hour)",
    "analog": "Analog",
    "minimal": "Minimal",
    "12h": "12-hour",
    "date": "Date and time",
    "flip": "Flip clock",
    "binary": "Binary",
    "neon": "Neon digital",
    "pastel": "Pastel dial",
}

CLOCK_ISLAND_SPECS = COMMON_ISLAND_SPECS + [
    spec("clock_face", "Clock face", "faces", default="digital"),
]

SYSTEM_ISLAND_SPECS = COMMON_ISLAND_SPECS + [
    bool_spec("wifi", "Show Wi-Fi control", default=True),
    bool_spec("brightness", "Show brightness control", default=True),
    bool_spec("volume", "Show volume control", default=True),
]

CLIPBOARD_ISLAND_SPECS = [
    island_spec for island_spec in COMMON_ISLAND_SPECS
    if island_spec["key"] != "position"
]

MEDIA_PLAYERS_SPECS = [
    bool_spec("only_listed_players", "Only listed players", default=False),
    spec("players", "Players", "text"),
]


class ToggleSwitch(QCheckBox):
    """Checkbox rendered as a compact on/off switch."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._pos = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.valueChanged.connect(self._move_knob)
        self.toggled.connect(self._animate)

    def _animate(self, checked):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def _move_knob(self, value):
        self._pos = value
        self.update()

    def sizeHint(self):
        text_width = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(52 + text_width, 30)

    def hitButton(self, pos):
        return self.rect().contains(pos) and pos.x() <= self.sizeHint().width()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        track = QRectF(2, (self.height() - 22) / 2, 42, 22)
        track_color = QColor(
            COLORS["accent"] if self.isChecked() else COLORS["switch_off"]
        )
        if not self.isEnabled():
            track_color.setAlpha(110)
        painter.setPen(Qt.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(track, 11, 11)

        knob_x = track.left() + 3 + 20 * self._pos
        painter.setBrush(QColor(COLORS["white"]))
        painter.drawEllipse(QRectF(knob_x, track.top() + 3, 16, 16))

        if self.text():
            painter.setPen(
                QColor(COLORS["text"] if self.isEnabled() else COLORS["muted"])
            )
            painter.setFont(self.font())
            painter.drawText(
                54,
                0,
                max(0, self.width() - 54),
                self.height(),
                Qt.AlignLeft | Qt.AlignVCenter,
                self.text(),
            )


class WheelGuard(QObject):
    """Stop the mouse wheel changing values while the page is being scrolled."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and not obj.hasFocus():
            event.ignore()
            return True
        return False


def guard_wheel(widget):
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(WheelGuard(widget))


class CollapsibleSection(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*([SPACING["none"]] * 4))
        layout.setSpacing(SPACING["xs"])

        self.toggle = QToolButton(self)
        self.toggle.setObjectName("advancedToggle")
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(False)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.RightArrow)
        self.toggle.toggled.connect(self._set_expanded)
        layout.addWidget(self.toggle)

        self.content = QWidget(self)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(
            SPACING["lg"], SPACING["xs"], SPACING["lg"], SPACING["md"]
        )
        self.content_layout.setSpacing(SPACING["md"])
        self.content.hide()
        layout.addWidget(self.content)

    def _set_expanded(self, expanded):
        self.content.setVisible(expanded)
        self.toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)


def make_slider_control(spec_, value):
    """Create the labeled slider used by numeric settings."""
    """Create a slider paired with a numeric field for precise adjustments."""
    container = QWidget()
    row = QHBoxLayout(container)
    row.setContentsMargins(*([SPACING["none"]] * 4))
    row.setSpacing(SPACING["md"])

    minimum = spec_.get("minimum", 0)
    maximum = spec_.get("maximum", 9999)
    step = spec_.get("step", 1)
    default_value = spec_.get("default", minimum)
    try:
        initial = int(value if value is not None else default_value)
    except (TypeError, ValueError):
        initial = int(default_value)
    initial = max(minimum, min(maximum, initial))

    slider = QSlider(Qt.Horizontal)
    slider.setRange(minimum, maximum)
    slider.setSingleStep(step)
    slider.setPageStep(max(step, step * 10))
    slider.setValue(initial)
    guard_wheel(slider)
    slider.setToolTip(spec_["label"])

    unit = spec_.get("unit", "")
    value_label = QLabel(f"{initial} {unit}".rstrip())
    value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    value_label.setFixedWidth(86)
    value_label.setObjectName("muted")
    slider.valueChanged.connect(
        lambda value: value_label.setText(f"{value} {unit}".rstrip())
    )
    row.addWidget(slider, 1)
    row.addWidget(value_label)

    container._value_slider = slider
    container._value_label = value_label
    return container



def make_widget(spec, value):
    """Create the Qt widget for one settings specification."""
    kind = spec["type"]

    if kind == "faces":
        return ClockFaceGallery(CLOCK_FACE_LABELS, value or spec.get("default"))

    if kind == "bool":
        cb = ToggleSwitch()
        cb.setChecked(bool(value))
        return cb

    if kind == "slider":
        return make_slider_control(spec, value)

    if kind == "int":
        sb = QSpinBox()
        sb.setMinimum(spec.get("minimum", 0))
        sb.setMaximum(spec.get("maximum", 9999))
        sb.setSingleStep(spec.get("step", 1))
        default_val = spec.get("default", 0)
        try:
            sb.setValue(int(value if value is not None else default_val))
        except (TypeError, ValueError):
            sb.setValue(int(default_val))
        sb.setSuffix(spec.get("unit", ""))
        sb.setButtonSymbols(QAbstractSpinBox.NoButtons)
        sb.setFixedWidth(220)
        guard_wheel(sb)
        return sb

    if kind == "text":
        edit = QLineEdit(str(value or ""))
        edit.setPlaceholderText("e.g. Spotify, VLC, music.app")
        return edit

    if kind == "combo":
        cb = QComboBox()
        for option in spec["options"]:
            if isinstance(option, (tuple, list)):
                label, stored_value = option
            else:
                label = stored_value = option
            text = str(label)
            cb.addItem(text[:1].upper() + text[1:], str(stored_value))
        cb.setFixedWidth(220)
        guard_wheel(cb)

        wanted = value if value is not None else spec.get("default")
        for index in range(cb.count()):
            if cb.itemData(index) == str(wanted):
                cb.setCurrentIndex(index)
                break
        else:
            default = spec.get("default")
            for index in range(cb.count()):
                if cb.itemData(index) == str(default):
                    cb.setCurrentIndex(index)
                    break
        return cb

    if kind == "color":
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(*([SPACING["none"]] * 4))
        layout.setSpacing(SPACING["sm"])
        edit = QLineEdit(str(value or ""))
        edit.setFixedWidth(110)
        edit.setPlaceholderText("#rrggbb")
        btn = QPushButton()
        btn.setFixedSize(44, 32)
        btn.setToolTip("Choose color")
        btn.setCursor(Qt.PointingHandCursor)

        def show_swatch(text):
            color = QColor(text)
            fill = color.name() if color.isValid() else "transparent"
            btn.setStyleSheet(
                f"background: {fill}; border: 1px solid {COLORS['border']}; "
                "padding: 0;"
            )

        edit.textChanged.connect(show_swatch)
        show_swatch(edit.text())

        def pick_color(edit=edit):
            current = QColor(
                edit.text() or COLORS["default_background"]
            )
            dlg = QColorDialog(current, container)
            if dlg.exec():
                edit.setText(dlg.selectedColor().name())

        btn.clicked.connect(pick_color)
        layout.addWidget(edit)
        layout.addWidget(btn)
        layout.addStretch()
        container._value_edit = edit
        container._value_button = btn
        return container

    raise ValueError(f"Unknown spec type: {kind}")


def read_widget(widget, spec):
    """Read a normalized Python value from a settings widget."""
    kind = spec["type"]
    if kind == "faces":
        return widget.value()
    if kind == "bool":
        return widget.isChecked()
    if kind == "int":
        return widget.value()
    if kind == "slider":
        return widget._value_slider.value()
    if kind == "combo":
        return widget.currentData()
    if kind == "color":
        return widget._value_edit.text().strip()
    if kind == "text":
        return widget.text()
    raise ValueError(f"Unknown spec type: {kind}")


def make_card(title, specs, value_of, registry):
    """Build a section card and register its controls for later collection."""
    """A section card: all its switches first, then the other settings."""
    card = QGroupBox(title)
    layout = QVBoxLayout(card)
    layout.setSpacing(SPACING["lg"])
    grid = QGridLayout()
    grid.setSpacing(SPACING["sm"])
    form = QFormLayout()
    form.setHorizontalSpacing(SPACING["xl"])
    form.setVerticalSpacing(SPACING["md"])
    switches = 0
    for spec_ in specs:
        widget = make_widget(spec_, value_of(spec_))
        registry[spec_["key"]] = (widget, spec_)
        if spec_["type"] == "faces":
            form.addRow(widget)
            continue
        if spec_["type"] != "bool":
            form.addRow(spec_["label"], widget)
            continue
        tile = QFrame()
        tile.setObjectName("tile")
        row = QHBoxLayout(tile)
        row.setContentsMargins(
            SPACING["md"], SPACING["xs"], SPACING["sm"], SPACING["xs"]
        )
        label = QLabel(spec_["label"])
        label.setWordWrap(True)
        row.addWidget(label, 1)
        widget.setFixedWidth(52)
        row.addWidget(widget)
        grid.addWidget(tile, switches // 2, switches % 2)
        switches += 1
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    layout.addLayout(grid)
    layout.addLayout(form)
    return card


def nav_icon(code, fallback):
    """Use the Windows icon font, with a plain symbol if it is not installed."""
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.TextAntialiasing)
    painter.setPen(QColor(COLORS["text"]))
    font = painter.font()
    glyph = fallback
    families = QFontDatabase.families()
    for family in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if family in families:
            font.setFamily(family)
            glyph = chr(code)
            break
    font.setPixelSize(30)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignCenter, glyph)
    painter.end()
    return QIcon(pixmap)


def use_dark_title_bar(window):
    """Match the Windows title bar to the theme (does nothing elsewhere)."""
    if sys.platform != "win32":
        return
    try:
        dwm = ctypes.windll.dwmapi
        handle = ctypes.c_void_p(int(window.winId()))
        # 20 = dark mode, 35 = caption color (0x00BBGGRR, Windows 11).
        for attribute, value in ((20, 1), (35, 0x00202020)):
            number = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(
                handle, attribute, ctypes.byref(number), ctypes.sizeof(number)
            )
    except OSError:
        logger.warning("Could not style the title bar")


def validate_color(value, fallback=None):
    """Return a valid hex color or a fallback, avoiding partial/invalid Qt colors."""
    if not value:
        return fallback or COLORS["default_background"]
    c = QColor(value)
    if c.isValid():
        return c.name()
    return fallback or COLORS["default_background"]


def merge_settings_changes(original, edited, latest):
    """Merge a settings edit without overwriting fields changed by another app."""
    """Apply UI edits to the latest file while preserving unrelated disk changes."""
    merged = copy.deepcopy(latest)
    original_islands = {
        island.get("id"): island
        for island in original.get("islands", [])
        if isinstance(island, dict)
    }

    for key, value in edited.items():
        if key != "islands":
            if original.get(key) != value:
                merged[key] = copy.deepcopy(value)
            continue

        latest_islands = merged.get("islands", [])
        if not isinstance(value, list) or not isinstance(latest_islands, list):
            continue
        latest_by_id = {
            island.get("id"): island
            for island in latest_islands
            if isinstance(island, dict)
        }
        for edited_island in value:
            if not isinstance(edited_island, dict):
                continue
            island_id = edited_island.get("id")
            original_island = original_islands.get(island_id)
            latest_island = latest_by_id.get(island_id)
            if original_island is None or latest_island is None:
                continue
            for field, field_value in edited_island.items():
                if (
                    field != "id"
                    and original_island.get(field) != field_value
                ):
                    latest_island[field] = copy.deepcopy(field_value)

    return merged



class SettingsApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lyrical Settings")
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(1080, min(860, available.height() - 50))
        self.setMinimumSize(860, 620)
        self.setStyleSheet(STYLESHEET)

        try:
            self.data = settings.load()
        except Exception as error:
            logger.exception("Could not load settings for the settings window")
            QMessageBox.critical(self, "Load failed",
                                 f"Could not read settings.json:\n{error}")
            self.data = {}

        self.widgets = {}
        self.island_widgets = {}
        self._reset_pending = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self.save_settings)

        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("settingsRoot")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(
            SPACING["xl"], SPACING["lg"], SPACING["xl"], SPACING["lg"]
        )
        root.setSpacing(SPACING["lg"])

        split = QHBoxLayout()
        split.setSpacing(SPACING["lg"])

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("settingsNavigation")
        self.sidebar.setSpacing(1)
        self.sidebar.setIconSize(QSize(20, 20))
        navigation = [
            ("General", 0xE713, "⚙"),
            ("Music Island", 0xEC4F, "♪"),
            ("Clock Island", 0xE917, "◷"),
            ("System Island", 0xE7F4, "◧"),
            ("Shortcuts Island", 0xE71D, "▦"),
            ("Clipboard Island", 0xE77F, "❐"),
            ("Media Players", 0xE768, "▶"),
            ("Advanced", 0xE90F, "⋯"),
            ("About", 0xE946, "ⓘ"),
        ]
        for label, code, fallback in navigation:
            self.sidebar.addItem(QListWidgetItem(nav_icon(code, fallback), label))
        self.sidebar.currentRowChanged.connect(self._switch_page)
        pane = QVBoxLayout()
        pane.setSpacing(SPACING["sm"])
        name = QLabel("Lyrical Settings")
        name.setObjectName("appName")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a setting")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_pages)
        self.search.returnPressed.connect(self._open_first_match)
        holder = QWidget()
        holder.setFixedWidth(220)
        holder.setLayout(pane)
        pane.setContentsMargins(0, 0, 0, 0)
        pane.addWidget(name)
        pane.addWidget(self.search)
        pane.addWidget(self.sidebar, stretch=1)
        split.addWidget(holder)

        self.stack = QStackedWidget()

        page_general = self._build_general_page()
        page_music = self._build_island_page("music", MUSIC_ISLAND_SPECS)
        page_clock = self._build_island_page("clock", CLOCK_ISLAND_SPECS)
        page_system = self._build_island_page("system", SYSTEM_ISLAND_SPECS)
        page_shortcuts = self._build_island_page(
            "shortcuts", COMMON_ISLAND_SPECS
        )
        page_clipboard = self._build_island_page(
            "clipboard", CLIPBOARD_ISLAND_SPECS
        )
        page_players = self._build_players_page()
        page_advanced = self._build_advanced_page()
        page_about = self._build_about_page()

        for page in (
            page_general, page_music, page_clock, page_system,
            page_shortcuts, page_clipboard, page_players, page_advanced,
            page_about,
        ):
            self.stack.addWidget(page)

        self.preview = LivePreview()
        column = QVBoxLayout()
        column.setSpacing(SPACING["md"])
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        column.addWidget(self.page_title)
        column.addWidget(self.preview, alignment=Qt.AlignHCenter)
        column.addWidget(self.stack, stretch=1)
        split.addLayout(column, stretch=1)
        root.addLayout(split, stretch=1)

        bar = QHBoxLayout()
        bar.setSpacing(SPACING["md"])
        self.status = QLabel("Changes are saved automatically.")
        self.status.setObjectName("muted")
        bar.addWidget(self.status)
        bar.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        bar.addWidget(btn_close)
        root.addLayout(bar)

        self.baseline = self.collect_values()
        self._connect_immediate_apply()
        self.sidebar.setCurrentRow(0)
        self._refresh()

    def _refresh(self, *args):
        values = self.collect_values()
        for controls in self.island_widgets.values():
            if "clock_face" in controls:
                text = controls["text_color"][0]._value_edit.text()
                controls["clock_face"][0].set_color(validate_color(text, "#ffffff"))
        self.preview.set_settings(values)

    def _connect_immediate_apply(self):
        for widget, spec_ in self.widgets.values():
            if spec_ is None:
                widget.editingFinished.connect(self._control_changed)
            else:
                self._bind_control(widget, spec_["type"])

        for controls in self.island_widgets.values():
            for widget, spec_ in controls.values():
                self._bind_control(widget, spec_["type"])

    def _bind_control(self, widget, kind):
        if kind == "faces":
            widget.changed.connect(self._control_changed)
        elif kind == "bool":
            widget.toggled.connect(self._control_changed)
        elif kind == "slider":
            slider = widget._value_slider
            slider.valueChanged.connect(self._refresh)
            slider.valueChanged.connect(self._schedule_settings_save)
        elif kind == "int":
            widget.valueChanged.connect(self._control_changed)
        elif kind == "text":
            widget.editingFinished.connect(self._control_changed)
        elif kind == "combo":
            widget.currentIndexChanged.connect(self._control_changed)
        elif kind == "color":
            widget._value_edit.textChanged.connect(self._refresh)
            widget._value_edit.editingFinished.connect(self._control_changed)
            widget._value_button.clicked.connect(self._control_changed)

    def _control_changed(self, *args):
        self._refresh()
        self.save_settings()

    def _schedule_settings_save(self, *args):
        self._refresh()
        self._save_timer.start()


    def _scroll_page(self, build_form_fn):
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("settingsPage")
        form = QFormLayout(page)
        form.setContentsMargins(
            SPACING["lg"], SPACING["lg"], SPACING["lg"], SPACING["xl"]
        )
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setFormAlignment(Qt.AlignTop)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setHorizontalSpacing(SPACING["xl"])
        form.setVerticalSpacing(SPACING["md"])
        build_form_fn(form)
        scroll.setWidget(page)
        return scroll

    def _build_general_page(self):
        def build(form):
            specs = {s_["key"]: s_ for s_ in GENERAL_SPECS}
            sections = {
                "Lyrics box": [
                    "box_enabled", "click_through", "ask_on_close", "box_position",
                ],
                "Background": [
                    "opacity", "background_mode", "solid_top", "solid_bottom",
                ],
                "Text": [
                    "font_bold", "font_family", "font_size", "lyrics_language",
                ],
            }
            for title, keys in sections.items():
                form.addRow(make_card(
                    title, [specs[k] for k in keys],
                    lambda sp: self.data.get(sp["key"], sp.get("default")),
                    self.widgets,
                ))

            advanced = CollapsibleSection("Advanced")
            form.addRow(advanced)
            advanced.content_layout.addWidget(make_card(
                "Lyrics box layout",
                [specs[k] for k in (
                    "custom_x", "custom_y", "box_width", "box_height"
                )],
                lambda sp: self.data.get(sp["key"], sp.get("default")),
                self.widgets,
            ))

            position = self.widgets["box_position"][0]

            def sync_position():
                custom = position.currentData() == "custom"
                for key in ("custom_x", "custom_y"):
                    self.widgets[key][0].setEnabled(custom)

            position.currentIndexChanged.connect(sync_position)
            sync_position()

        return self._scroll_page(build)

    def _build_island_page(self, island_type, specs):
        def build(form):
            islands = self.data.get("islands", [])
            matching = [i for i in islands if i.get("type") == island_type]

            if not matching:
                form.addRow(QLabel(f"No {island_type} islands configured."))
                return

            for island_cfg in matching:
                iid = island_cfg.get("id", f"{island_type}-unknown")
                self.island_widgets[iid] = {}
                spec_by_key = {spec_["key"]: spec_ for spec_ in specs}
                appearance_keys = {
                    "opacity", "background_mode", "color", "color_top",
                    "color_bottom", "text_color",
                }
                size_keys = ["closed_width", "closed_height"]
                advanced_keys = {
                    "position", "radius", "top_gap", "speed", "delay",
                }
                option_keys = [
                    spec_["key"] for spec_ in specs
                    if spec_["key"] not in (
                        appearance_keys | advanced_keys | {"enabled", *size_keys}
                    )
                ]

                groups = (
                    ("Island", ["enabled"]),
                    ("Closed size", size_keys),
                    ("Options", option_keys),
                    ("Appearance", [
                        key for key in spec_by_key if key in appearance_keys
                    ]),
                )
                for title, keys in groups:
                    keys = [key for key in keys if key in spec_by_key]
                    if keys:
                        form.addRow(make_card(
                            title,
                            [spec_by_key[key] for key in keys],
                            lambda sp, cfg=island_cfg:
                            cfg.get(sp["key"], sp.get("default")),
                            self.island_widgets[iid],
                        ))

                advanced_specs = [
                    spec_ for spec_ in specs
                    if spec_["key"] in advanced_keys
                ]
                if advanced_specs:
                    advanced = CollapsibleSection("Advanced")
                    advanced.content_layout.addWidget(make_card(
                        f"{island_type.title()} advanced settings",
                        advanced_specs,
                        lambda sp, cfg=island_cfg:
                        cfg.get(sp["key"], sp.get("default")),
                        self.island_widgets[iid],
                    ))
                    form.addRow(advanced)
        return self._scroll_page(build)

    def _build_players_page(self):
        def build(form):
            players = self.data.get("players", [])
            if isinstance(players, list):
                players_str = ", ".join(str(p) for p in players)
            else:
                players_str = str(players)
            form.addRow(make_card(
                "Player selection",
                MEDIA_PLAYERS_SPECS,
                lambda sp: (
                    players_str
                    if sp["key"] == "players"
                    else self.data.get(sp["key"], sp.get("default"))
                ),
                self.widgets,
            ))
        return self._scroll_page(build)

    def _build_advanced_page(self):
        def build(form):
            logs_card = QGroupBox("Application logs")
            logs_layout = QVBoxLayout(logs_card)
            logs_layout.addWidget(QLabel(
                "Read recent errors and application activity in the log viewer."
            ))
            open_logs = QPushButton("Open application logs")
            open_logs.clicked.connect(self.open_application_logs)
            logs_layout.addWidget(open_logs, alignment=Qt.AlignLeft)
            form.addRow(logs_card)

            card = QGroupBox("Reset settings")
            layout = QVBoxLayout(card)
            layout.addWidget(QLabel(
                "Restore all settings and islands to their built-in defaults. "
                "This also removes every saved shortcut app."
            ))
            reset = QPushButton("Reset to defaults")
            reset.clicked.connect(self.reset_to_defaults)
            layout.addWidget(reset, alignment=Qt.AlignLeft)
            form.addRow(card)

        return self._scroll_page(build)

    def open_application_logs(self):
        """Launch the standalone log reader."""
        start_managed_process("logs")

    def _build_about_page(self):
        def build(form):
            app_card = QGroupBox("About Lyrical")
            app_layout = QVBoxLayout(app_card)
            app_layout.setSpacing(SPACING["sm"])

            name = QLabel("♪ Lyrical")
            name.setObjectName("appTitle")
            app_layout.addWidget(name)
            app_layout.addWidget(QLabel(
                "A Windows desktop app for live lyrics, media playback, "
                "and compact system islands."
            ))
            app_layout.addWidget(QLabel("Development build"))
            form.addRow(app_card)

            details_card = QGroupBox("Details")
            details_layout = QFormLayout(details_card)
            details_layout.setHorizontalSpacing(SPACING["xl"])
            details_layout.setVerticalSpacing(SPACING["md"])

            try:
                from PySide6 import __version__ as pyside_version
            except Exception:
                pyside_version = "Unknown"

            details_layout.addRow("Python", QLabel(
                f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
            ))
            details_layout.addRow("PySide6", QLabel(pyside_version))
            details_layout.addRow("Platform", QLabel(sys.platform))
            details_layout.addRow("Lyrics provider", QLabel("LRCLIB"))
            form.addRow(details_card)

            data_card = QGroupBox("Local data")
            data_layout = QVBoxLayout(data_card)
            data_layout.addWidget(QLabel(
                "Personal settings and shortcut paths are stored in "
                "settings.json. Application logs are written under "
                "%LOCALAPPDATA%\\Lyrical\\logs\\."
            ))
            data_layout.addWidget(QLabel(
                "Lyrics are requested from LRCLIB over the internet. "
                "The rest of Lyrical can run without network access."
            ))
            form.addRow(data_card)

        return self._scroll_page(build)

    def reset_to_defaults(self):
        answer = QMessageBox.question(
            self,
            "Reset all settings?",
            "This restores every setting to its default and clears all "
            "shortcut apps. This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self._save_timer.stop()
        try:
            settings.reset()
        except Exception as error:
            logger.exception("Could not reset settings")
            self.status.setText("Reset failed; settings were not changed.")
            QMessageBox.critical(
                self, "Reset failed",
                f"Could not restore default settings:\n{error}",
            )
            return

        self._reset_pending = True
        QTimer.singleShot(0, self._rebuild_after_reset)

    def _rebuild_after_reset(self):
        self.data = settings.load()
        self.widgets = {}
        self.island_widgets = {}
        self._build_ui()
        self._reset_pending = False
        self.status.setText("Settings restored to defaults.")


    def _page_text(self, index):
        page = self.stack.widget(index)
        words = [self.sidebar.item(index).text()]
        words += [label.text() for label in page.findChildren(QLabel)]
        words += [box.title() for box in page.findChildren(QGroupBox)]
        words += [child.accessibleName() for child in page.findChildren(QWidget)]
        return " ".join(words).lower()

    def _filter_pages(self, text):
        wanted = text.strip().lower()
        for index in range(self.sidebar.count()):
            self.sidebar.item(index).setHidden(wanted not in self._page_text(index))

    def _open_first_match(self):
        for index in range(self.sidebar.count()):
            if not self.sidebar.item(index).isHidden():
                self.sidebar.setCurrentRow(index)
                return

    def showEvent(self, event):
        super().showEvent(event)
        use_dark_title_bar(self)

    def _switch_page(self, index):
        self.stack.setCurrentIndex(index)
        if index >= 0:
            self.page_title.setText(self.sidebar.item(index).text())
        kinds = {1: "music", 2: "clock", 3: "system", 4: "shortcuts", 5: "clipboard"}
        if index in kinds:
            selected = next(
                (i.get("id") for i in self.data.get("islands", [])
                 if i.get("type") == kinds[index]),
                None,
            )
            self.preview.set_mode("islands", selected)
        else:
            self.preview.set_mode("lyrics")
        self.preview.setVisible(index not in (6, 7, 8))

    def collect_values(self):
        result = copy.deepcopy(self.data)

        for key, (widget, spec_) in self.widgets.items():
            if key == "players":
                text = widget.text()
                result["players"] = [p.strip() for p in text.split(",") if p.strip()]
            elif key == "only_listed_players":
                result["only_listed_players"] = read_widget(widget, spec_)
            else:
                result[key] = read_widget(widget, spec_)

        islands = result.get("islands", [])
        for island_cfg in islands:
            iid = island_cfg.get("id")
            itype = island_cfg.get("type")
            if not iid or not itype:
                continue

            if iid in self.island_widgets:
                for key, (widget, spec_) in self.island_widgets[iid].items():
                    val = read_widget(widget, spec_)
                    if spec_["type"] == "color":
                        val = validate_color(val)
                    island_cfg[key] = val

        clock_config = next(
            (island for island in islands if island.get("type") == "clock"),
            None,
        )
        if clock_config is not None:
            result["clock_face"] = clock_config.get(
                "clock_face", result.get("clock_face", "digital")
            )

        return result

    def save_settings(self):
        self._save_timer.stop()
        if self._reset_pending:
            return
        try:
            new_data = self.collect_values()
        except Exception as error:
            logger.exception("Settings validation failed")
            self.status.setText("Invalid setting; changes were not saved.")
            QMessageBox.critical(self, "Invalid input", str(error))
            return

        if new_data == self.baseline:
            return

        try:
            latest_data = settings.load()
            merged_data = merge_settings_changes(
                self.baseline, new_data, latest_data
            )
            settings.save(merged_data)
        except Exception as error:
            logger.exception("Could not save settings")
            self.status.setText("Save failed; changes remain unsaved.")
            QMessageBox.critical(self, "Save failed",
                                 f"Could not write settings.json:\n{error}")
            return

        self.baseline = new_data
        self._refresh()
        self.status.setText("Changes saved automatically.")

    def closeEvent(self, event):
        self.save_settings()
        super().closeEvent(event)



def main():
    app = QApplication(sys.argv)
    app.aboutToQuit.connect(close_managed_processes)
    window = SettingsApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()