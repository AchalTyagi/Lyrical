"""Songs the user has hearted.

Lookups use a hash set, so checking the current song takes the same short time
(O(1)) with ten favourites or ten thousand. The file is kept sorted only so it
is easy to read; sorting (Timsort, O(n log n)) happens just when saving.
"""

import json
import os

from core.logging_config import get_logger
from settings import PATH as SETTINGS_PATH

logger = get_logger(__name__)

PATH = os.path.join(os.path.dirname(SETTINGS_PATH), "favorites.json")
_songs = {}  # key -> (artist, title) as shown to the user
_stamp = None  # file time when last read


def song_key(title, artist):
    """One form per song, ignoring letter case and extra spaces."""
    title = " ".join(str(title or "").split()).casefold()
    artist = " ".join(str(artist or "").split()).casefold()
    return (artist, title) if title else None


def _load():
    """Return the songs, rereading the file if another window changed it."""
    global _songs, _stamp
    try:
        stamp = os.path.getmtime(PATH)
    except OSError:
        stamp = None
    if stamp == _stamp:
        return _songs
    _stamp, songs = stamp, {}
    if stamp is not None:
        try:
            with open(PATH, encoding="utf-8") as file:
                for item in json.load(file):
                    # Older files hold only the two key parts.
                    if len(item) in (2, 4):
                        songs[tuple(item[:2])] = tuple(item[-2:])
        except (OSError, ValueError, TypeError):
            logger.exception("Could not read the favourite songs")
    _songs = songs
    return _songs


def _save(songs):
    global _stamp
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        rows = [[*key, *shown] for key, shown in sorted(songs.items())]
        with open(PATH + ".tmp", "w", encoding="utf-8") as file:
            json.dump(rows, file, ensure_ascii=False, indent=1)
        os.replace(PATH + ".tmp", PATH)
        _stamp = os.path.getmtime(PATH)
    except OSError:
        logger.exception("Could not save the favourite songs")


def is_favorite(key):
    return key in _load()


def toggle(key, title="", artist=""):
    """Add or remove a song and return whether it is now a favourite."""
    if key is None:
        return False
    songs = _load()
    if songs.pop(key, None) is None:
        songs[key] = (artist or key[0], title or key[1])
    _save(songs)
    return key in songs


def remove(keys):
    songs = _load()
    for key in keys:
        songs.pop(tuple(key), None)
    _save(songs)


def all_songs():
    """(key, "Title — Artist") pairs in title order."""
    rows = [
        (key, " — ".join(part for part in (title, artist) if part))
        for key, (artist, title) in _load().items()
    ]
    return sorted(rows, key=lambda row: row[1].casefold())
