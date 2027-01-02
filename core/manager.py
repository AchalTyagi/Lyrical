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
from islands.shelf import ShelfIsland
from islands.performance import PerformanceIsland

_ISLAND_CLASSES = {
    "music": MusicIsland,
    "clock": ClockIsland,
    "system": SystemIsland,
    "shortcuts": ShortcutsIsland,
    "clipboard": ClipboardIsland,
    "shelf": ShelfIsland,
    "performance": PerformanceIsland,
}


class IslandManager:
    """Owns all island windows and keeps them in sync with settings.json."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.islands = []
        self.load_all = False
        self._configs = []
        # Remember the latest media details for islands created later.
        self._latest = {}
        for name in ("state", "cover", "colors", "text", "lyrics_box_visibility"):
            getattr(bridge, name).connect(
                lambda *args, key=name: self._latest.__setitem__(key, args)
            )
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
        self.sync(islands, data.get("load_all_islands", False))

    def sync(self, configs, load_all=False):
        """Match the island windows to the settings.

        Disabled islands are not created at all (unless ``load_all`` is on), so
        they use no memory and do no background work.
        """
        self.load_all = bool(load_all)
        self._configs = copy.deepcopy(configs)
        wanted = {
            cfg.get("id"): cfg for cfg in configs
            if self.load_all or cfg.get("enabled", True)
        }
        for island in list(self.islands):
            if island.island_id not in wanted:
                self.remove_island(island)
        existing = {island.island_id: island for island in self.islands}
        for iid, cfg in wanted.items():
            island = existing.get(iid)
            if island is None:
                self.add_island(copy.deepcopy(cfg))
            elif any(island.config.get(key) != value for key, value in cfg.items()):
                island.config.update(copy.deepcopy(cfg))
                island.apply_settings()
        self._position_secondaries()

    def _signal_links(self, island):
        links = [("state", island.set_media_active), ("colors", island.set_colors)]
        if isinstance(island, MusicIsland):
            links += [
                ("state", island.set_state),
                ("cover", island.set_cover),
                ("text", island.set_lyric),
                ("lyrics_box_visibility", island.set_lyrics_box_visible),
            ]
        return links

    def remove_island(self, island):
        """Stop an island's work and free its window."""
        for name, slot in self._signal_links(island):
            try:
                getattr(self.bridge, name).disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        for timer in (island.timer, getattr(island, "battery_timer", None),
                      getattr(island, "sample_timer", None)):
            if timer is not None:
                timer.stop()
        if island.island_type == "clipboard":
            island.history.clear()  # a switched-off clipboard keeps nothing
        island.close()
        island.deleteLater()
        self.islands.remove(island)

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
        for name, slot in self._signal_links(island):
            getattr(self.bridge, name).connect(slot)
            if name in self._latest:
                slot(*self._latest[name])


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

    def update_island_config(self, island_id, cfg):
        """Apply a changed config to a single island in place (no rebuild)."""
        for island in self.islands:
            if island.island_id == island_id:
                island.config.update(cfg)
                island.apply_settings()
                self._position_secondaries()
                break

    def get_configs(self):
        """Return the current configuration dictionary for every island."""
        return copy.deepcopy(self._configs)
