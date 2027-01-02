import copy
import json
import os
import sys
import time

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_PATH = os.path.join(PROJECT_ROOT, "default_settings.json")
if getattr(sys, "frozen", False):
    DATA_BASE = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_STATE_HOME")
        or os.path.join(os.path.expanduser("~"), ".local", "state")
    )
    PATH = os.path.join(DATA_BASE, "Lyrical", "settings.json")
else:
    PATH = os.path.join(PROJECT_ROOT, "settings.json")


def load_defaults():
    with open(DEFAULTS_PATH, encoding="utf-8") as file:
        defaults = json.load(file)
    if not isinstance(defaults, dict):
        raise ValueError("default_settings.json must contain a JSON object")
    if not isinstance(defaults.get("islands"), list):
        raise ValueError("default_settings.json must contain an islands list")
    return defaults


DEFAULTS = load_defaults()


def _default_island(island_type):
    for island in DEFAULTS.get("islands", []):
        if isinstance(island, dict) and island.get("type") == island_type:
            return copy.deepcopy(island)
    raise ValueError(f"default_settings.json is missing the {island_type!r} island")


DEFAULT_SHORTCUTS_ISLAND = _default_island("shortcuts")
DEFAULT_CLIPBOARD_ISLAND = _default_island("clipboard")
NEWER_ISLANDS = [_default_island(kind) for kind in ("shelf", "performance")]


def load():
    data = copy.deepcopy(DEFAULTS)
    try:
        with open(PATH, encoding="utf-8") as file:
            data.update(json.load(file))
    except (OSError, ValueError):
        pass

    islands = data.get("islands")
    if isinstance(islands, list) and islands and not any(isinstance(island, dict) and island.get("type") == "shortcuts"for island in islands):
        islands.append(copy.deepcopy(DEFAULT_SHORTCUTS_ISLAND))
    if isinstance(islands, list) and islands and not any(isinstance(island, dict) and island.get("type") == "clipboard"for island in islands):
        islands.append(copy.deepcopy(DEFAULT_CLIPBOARD_ISLAND))
    if isinstance(islands, list) and islands:
        # Add islands introduced after the user's settings were first saved.
        present = {i.get("type") for i in islands if isinstance(i, dict)}
        islands += [copy.deepcopy(i) for i in NEWER_ISLANDS if i["type"] not in present]
    if isinstance(islands, list):
        for island in islands:
            if not isinstance(island, dict):
                continue
            island_type = island.get("type")
            if island_type in ("clock", "system", "shortcuts", "clipboard", "shelf", "performance"):
                if (island_type == "shortcuts" and island.get("closed_width") == 140 and island.get("translucent") is not True):
                    island["closed_width"] = 160
                island["translucent"] = False
    return data


def save(data):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    temp = PATH + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    for _ in range(10):
        try:
            os.replace(temp, PATH)
            return
        except PermissionError:
            time.sleep(0.05)
    with open(PATH, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def reset():
    defaults = load_defaults()
    save(defaults)
    return defaults


class Watcher:
    def __init__(self):
        self.data = load()
        self.stamp = self.file_stamp()
        self.checked = 0

    def file_stamp(self):
        try:
            return os.path.getmtime(PATH)
        except OSError:
            return None

    def changed(self):
        if time.monotonic() - self.checked < 1:
            return False
        self.checked = time.monotonic()
        stamp = self.file_stamp()
        if stamp == self.stamp:
            return False
        self.stamp = stamp
        self.data = load()
        return True
