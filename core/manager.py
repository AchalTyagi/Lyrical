"""Island manager: loads island configs, instantiates islands, and lays out
their closed pills responsively along the top of the screen."""

import copy
import settings
from PySide6.QtWidgets import QApplication
from core.base import HEIGHT
from core.layout import closed_row
from islands.music import MusicIsland
from islands.clock import ClockIsland
from islands.system import SystemIsland
from islands.shortcuts import ShortcutsIsland
from islands.clipboard import ClipboardIsland

_ISLAND_CLASSES = {
    "music": MusicIsland,
    "clock": ClockIsland,
    "system": SystemIsland,
    "shortcuts": ShortcutsIsland,
    "clipboard": ClipboardIsland,
}


class IslandManager:
    """Owns all island windows and keeps them in sync with settings.json."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.islands = []
        screen = QApplication.primaryScreen()
        if screen is not None:
            screen.availableGeometryChanged.connect(self._position_secondaries)
        self.load_from_settings()


    def load_from_settings(self):
        """Create islands from settings or the backward-compatible fallback list."""
        data = settings.load()
        islands = data.get("islands", [])
        if not islands:
            islands = self._default_islands(data)
        for island_cfg in islands:
            self.add_island(island_cfg)
        self._position_secondaries()

    def _default_islands(self, data):
        """Fallback island list when settings.json has none."""
        return [
            {
                "id": "music-1",
                "type": "music",
                "position": "center",
                "enabled": data.get("island_enabled", True),
                "opacity": data.get("island_opacity", 98),
                "radius": data.get("island_radius", 36),
                "closed_width": data.get("island_closed_width", 160),
                "closed_height": data.get("island_closed_height", 8),
                "top_gap": data.get("island_top_gap", 0),
                "speed": data.get("island_speed", "normal"),
                "delay": data.get("island_delay", 330),
                "background_mode": data.get("island_background", "cover"),
                "color": data.get("island_color", "#0a0a0c"),
                "text_color": data.get("island_text_color", "#ffffff"),
                "show_album": data.get("island_show_album", True),
                "show_lyrics": data.get("island_lyrics", False),
                "lyric_width": data.get("island_lyrics_width", 380),
                "open_height": HEIGHT,
            },
            {
                "id": "clock-1",
                "type": "clock",
                "position": "left",
                "enabled": False,
                "opacity": data.get("island_opacity", 98),
                "radius": 36,
                "closed_width": 160,
                "closed_height": 8,
                "top_gap": 0,
                "speed": "normal",
                "delay": 330,
                "background_mode": "cover",
                "color": "#0a0a0c",
                "text_color": "#ffffff",
                "open_height": 180,
                "clock_face": data.get("clock_face", "digital"),
                "clock_gap": data.get("clock_gap", 10),
                "translucent": False,
            },
            {
                "id": "system-1",
                "type": "system",
                "position": "right",
                "enabled": data.get("island_system_enabled", False),
                "opacity": data.get("island_system_opacity", 98),
                "radius": 36,
                "closed_width": data.get("island_system_closed_width", 160),
                "closed_height": data.get("island_system_closed_height", 8),
                "top_gap": data.get("island_system_top_gap", 0),
                "speed": data.get("island_system_speed", "normal"),
                "delay": data.get("island_system_delay", 330),
                "background_mode": data.get("island_system_background", "cover"),
                "color": data.get("island_system_color", "#0a0a0c"),
                "text_color": data.get("island_system_text_color", "#ffffff"),
                "open_width": data.get("island_system_open_width", 360),
                "open_height": data.get("island_system_open_height", 350),
                "wifi": data.get("island_system_wifi", True),
                "translucent": False,
            },
            copy.deepcopy(settings.DEFAULT_SHORTCUTS_ISLAND),
            copy.deepcopy(settings.DEFAULT_CLIPBOARD_ISLAND),
        ]

    def _position_secondaries(self):
        """Arrange enabled closed pills and shrink the shared row only when it overflows."""
        for island in self.islands:
            island.layout_closed_width = None

        active = [
            island for island in self.islands
            if island.config.get("enabled", True)
        ]
        if not active:
            return

        screen_widget = QApplication.primaryScreen()
        if screen_widget is None:
            return
        screen = screen_widget.availableGeometry()
        slots = closed_row(
            [(
                island.config.get("position", "center"),
                island.island_type,
                max(1, int(island.closed_w)),
            ) for island in active],
            screen.left(),
            screen.width(),
        )
        for island, (pill_left, closed_width) in zip(active, slots):
            island.layout_closed_width = closed_width
            if not island.is_open and island.expand == 0:
                island.cur_w = closed_width
                island.apply_shape()
            content_width = getattr(island, "content_w", island.width())
            x = pill_left - (content_width - closed_width) // 2
            island.screen_top = screen.top()
            island.move(x, screen.top() + island.gap)


    def add_island(self, cfg):
        """Create the Qt window for one island configuration."""
        itype = cfg.get("type", "music")
        iid = cfg.get("id", f"island-{len(self.islands)}")
        cls = _ISLAND_CLASSES.get(itype)
        if cls is None:
            return
        island = cls(iid, cfg)
        self.islands.append(island)
        island.manager = self
        self.bridge.state.connect(island.set_media_active)
        if itype == "music":
            self.bridge.state.connect(island.set_state)
            self.bridge.cover.connect(island.set_cover)
            self.bridge.text.connect(island.set_lyric)
            self.bridge.lyrics_box_visibility.connect(
                island.set_lyrics_box_visible
            )
        self.bridge.colors.connect(island.set_colors)


    def on_island_open_changed(self, island):
        """Reorder siblings: open music island draws over secondaries, closed
        music island lets them come back to the front."""
        if island.island_type != "music":
            return
        for other in self.islands:
            if other is island or other.island_type not in (
                "clock", "system", "shortcuts", "clipboard"
            ):
                continue
            if island.is_open:
                other.lower()
            else:
                other.raise_()

    def remove_island(self, island_id):
        """Disconnect signals and close the island whose ID was removed."""
        for island in self.islands[:]:
            if island.island_id == island_id:
                if isinstance(island, MusicIsland):
                    try:
                        self.bridge.state.disconnect(island.set_state)
                        self.bridge.cover.disconnect(island.set_cover)
                        self.bridge.text.disconnect(island.set_lyric)
                        self.bridge.lyrics_box_visibility.disconnect(
                            island.set_lyrics_box_visible
                        )
                    except TypeError:
                        pass
                try:
                    self.bridge.state.disconnect(island.set_media_active)
                except TypeError:
                    pass
                try:
                    self.bridge.colors.disconnect(island.set_colors)
                except TypeError:
                    pass
                island.close()
                self.islands.remove(island)
                break

    def update_island_config(self, island_id, cfg):
        """Apply a changed config to a single island in place (no rebuild)."""
        for island in self.islands:
            if island.island_id == island_id:
                island.config.update(cfg)
                island.apply_settings()
                self._position_secondaries()
                break

    def update_all(self, islands_list):
        """Rebuild every island after the settings list gains or loses an entry."""
        for island in self.islands:
            if isinstance(island, MusicIsland):
                try:
                    self.bridge.state.disconnect(island.set_state)
                    self.bridge.cover.disconnect(island.set_cover)
                    self.bridge.text.disconnect(island.set_lyric)
                    self.bridge.lyrics_box_visibility.disconnect(
                        island.set_lyrics_box_visible
                    )
                except TypeError:
                    pass
            try:
                self.bridge.colors.disconnect(island.set_colors)
            except TypeError:
                pass
            island.close()
        self.islands.clear()
        for cfg in islands_list:
            self.add_island(cfg)
        self._position_secondaries()

    def get_configs(self):
        """Return the current configuration dictionary for every island."""
        return [island.config for island in self.islands]
