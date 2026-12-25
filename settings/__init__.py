"""Settings storage and settings-window package."""

from .settings import (
    DEFAULT_CLIPBOARD_ISLAND,
    DEFAULT_SHORTCUTS_ISLAND,
    DEFAULTS,
    DEFAULTS_PATH,
    PATH,
    Watcher,
    load,
    load_defaults,
    reset,
    save,
)

__all__ = [
    "DEFAULT_CLIPBOARD_ISLAND",
    "DEFAULT_SHORTCUTS_ISLAND",
    "DEFAULTS",
    "DEFAULTS_PATH",
    "PATH",
    "Watcher",
    "load",
    "load_defaults",
    "reset",
    "save",
]
