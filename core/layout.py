"""Closed-pill layout shared by the island manager and the settings preview."""

POSITION_ORDER = {"left": 0, "center": 1, "right": 2}
TYPE_ORDER = {"shortcuts": 0, "clock": 1, "music": 2, "system": 3, "clipboard": 4, "shelf": 5, "performance": 6}


def fit_closed_widths(desired_widths, available_width, gap=10):
    """Scale closed-pill widths proportionally only when the row would overflow."""
    """Keep configured widths until the row no longer fits, then scale evenly."""
    if not desired_widths:
        return [], gap

    desired_widths = [max(1, int(width)) for width in desired_widths]
    gap = max(0, int(gap))
    available_width = max(1, int(available_width))
    if gap * (len(desired_widths) - 1) >= available_width:
        gap = 0

    width_budget = max(1, available_width - gap * (len(desired_widths) - 1))
    scale = min(1.0, width_budget / sum(desired_widths))
    widths = [max(1, int(width * scale)) for width in desired_widths]
    while sum(widths) + gap * (len(widths) - 1) > available_width:
        widest = max(range(len(widths)), key=widths.__getitem__)
        if widths[widest] <= 1:
            gap = 0
            break
        widths[widest] -= 1
    return widths, gap


def closed_row(entries, screen_left, screen_width):
    """Calculate left, center, and right island slots across the top screen edge."""
    """Place closed pills; entries are (position, type, width) tuples.

    Returns a list of (pill_left, width) in the same order as ``entries``.
    """
    if not entries:
        return []
    margin = min(40, max(0, (screen_width - 1) // 2))
    widths, gap = fit_closed_widths(
        [width for _, _, width in entries], max(1, screen_width - margin * 2)
    )
    order = sorted(range(len(entries)), key=lambda i: (
        POSITION_ORDER.get(entries[i][0], 1),
        TYPE_ORDER.get(entries[i][1], 2),
        i,
    ))
    left = screen_left + (screen_width - sum(widths) - gap * (len(widths) - 1)) // 2
    result = [None] * len(entries)
    for index in order:
        result[index] = (left, widths[index])
        left += widths[index] + gap
    return result
