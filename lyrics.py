import json
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import re

SEARCH_URL = "https://lrclib.net/api/search"
HEADERS = {"User-Agent": "LyricWallpaper/0.1"}


def search(params):
    request = Request(f"{SEARCH_URL}?{urlencode(params)}", headers=HEADERS)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def is_native_script(result):
    text = result.get("syncedLyrics") or result.get("plainLyrics") or ""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    other = []
    for c in letters:
        name = unicodedata.name(c, "")
        if name and not name.startswith("LATIN"):
            other.append(c)
    return len(other) > 0.2 * len(letters)


ENGLISH_WORDS = set(
    "the a an i you he she it we they me my your to of in on and is are was be "
    "for with that this not no but so just do don't can't like all if when what "
    "know love baby will would there here been have has get got up out".split()
)


def looks_english(result, is_native=None):
    text = result.get("syncedLyrics") or result.get("plainLyrics") or ""
    text = re.sub(r"\[[^\]]*\]", " ", text)
    words = [w.strip('.,!?"();:').lower() for w in text.split()]
    words = [w for w in words if w and w[0].isalpha()]
    if not words:
        return False
    if is_native is None:
        is_native = is_native_script(result)
    if is_native:
        return False
    return sum(w in ENGLISH_WORDS for w in words) > 0.2 * len(words)


def is_romanized(result, is_native=None):
    if is_native is None:
        is_native = is_native_script(result)
    return not is_native and not looks_english(result, is_native)


def fetch_lyrics(artist, title, duration=0, language="original"):
    def gap(r):
        return abs((r.get("duration") or 0) - duration) if duration else 0

    results = search({"track_name": title, "artist_name": artist})
    results = [result for result in results if result.get("syncedLyrics") or result.get("plainLyrics")]

    wanted = {
        "original": is_native_script,
        "english": looks_english,
        "romanized": is_romanized,
    }.get(language)
    if wanted and duration and not any(wanted(result) for result in results):
        fallback_key = (artist, title, language)
        if fallback_key != getattr(fetch_lyrics, "_last_fallback_key", None):
            fallback_results = search({"q": title})
            results.extend(result for result in fallback_results if (result.get("syncedLyrics") or result.get("plainLyrics")) and wanted(result) and gap(result) <= 3)
            fetch_lyrics._last_fallback_key = fallback_key

    if not results:
        return None

    def score(r):
        unsynced = not r.get("syncedLyrics")
        native = is_native_script(r)
        if language == "english":
            return (not looks_english(r, native), not native, unsynced, gap(r))
        if language == "original":
            return (not native, unsynced, gap(r))
        if language == "romanized":
            return (native, looks_english(r, native), unsynced, gap(r))
        return (unsynced, gap(r))

    best = min(results, key=score)
    return {
        "synced": best.get("syncedLyrics"),
        "plain": best.get("plainLyrics"),
        "english": looks_english(best),
    }
