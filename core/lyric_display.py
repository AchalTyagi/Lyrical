"""Decide what the lyrics box shows at a given moment in a song."""

MUSIC = "♪"  # a single note, as in LRCLIB lyrics
QUIET_AFTER = 2.5  # seconds without words before the note appears


def _is_blank(text):
    return not text.strip(" ♪♫♬")


def lyric_text(lines, position, title, artist, note=""):
    """Return the text to show; a second line is drawn as a small note.

    ``lines`` holds (start_seconds, text) rows in order; it is empty while
    lyrics are loading or when none exist; ``note`` explains a missing result.
    """
    track = " — ".join(part for part in (title, artist) if part)
    if note:
        track = f"{track}\n{note}"
    if not lines:
        return track

    words, quiet_since = None, 0.0  # the intro is quiet from the start
    for start, text in lines:
        if start > position:
            break
        if _is_blank(text):
            if words is not None:
                words, quiet_since = None, start
        else:
            words, quiet_since = text, None

    if words is not None:
        return words
    if position - quiet_since >= QUIET_AFTER:
        return MUSIC
    # A short pause: keep the last words on screen, or the track in the intro.
    before = [t for s, t in lines if s <= position and not _is_blank(t)]
    return before[-1] if before else track
