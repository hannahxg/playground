"""Original 16-step patterns inspired by house, electro and broken-beat phrasing.

Step numbers here are zero-based. Establish a four-on-the-floor anchor before
adding backbeats, offbeats and syncopated answers. Existing voices are read only.
"""
FOUNDATION = (0, 4, 8, 12)
BACKBEAT = (4, 12)
OFFBEAT = (2, 6, 10, 14)

PATTERNS = {
    "foundation": (FOUNDATION, (0, 4, 8, 12, 15), (0, 4, 7, 8, 12)),
    "backbeat": (BACKBEAT, (4, 11, 12), (4, 12, 15)),
    "offbeat": (OFFBEAT, (2, 6, 10, 13, 14), (2, 6, 9, 10, 14)),
    "house percussion": ((3, 7, 10, 15), (1, 6, 11, 14), (3, 6, 9, 14)),
    "electro answer": ((0, 6, 10, 14), (0, 3, 8, 14), (0, 6, 11, 14)),
    "broken percussion": ((0, 3, 6, 10, 14), (2, 4, 10, 12, 15), (0, 6, 9, 12, 14)),
}
LEVELS = {"foundation": .65, "backbeat": .58, "offbeat": .44,
          "house percussion": .42, "electro answer": .48, "broken percussion": .42}
LENGTHS = {"foundation": .65, "backbeat": .65, "offbeat": .34,
           "house percussion": .4, "electro answer": .5, "broken percussion": .4}


def enabled(steps):
    if not isinstance(steps, list) or len(steps) != 16 or any(type(x) is not bool for x in steps):
        raise ValueError("Use sixteen on/off rhythm steps.")
    return {i for i, value in enumerate(steps) if value}


def identify(steps):
    hits = enabled(steps)
    if set(FOUNDATION) <= hits and len(hits) <= 6:
        return "foundation"
    if set(BACKBEAT) <= hits and len(hits) <= 4:
        return "backbeat"
    if set(OFFBEAT) <= hits and len(hits) <= 6:
        return "offbeat"
    return next((role for role, variants in PATTERNS.items() if tuple(sorted(hits)) in variants), None)


def suggest_pattern(context, current_steps=None, exclude=None, variation=0):
    if not isinstance(context, list) or len(context) > 8:
        raise ValueError("Use up to eight voices.")
    if type(variation) is not int or not 0 <= variation <= 1000000:
        raise ValueError("Invalid variation number.")
    active = []
    for track in context:
        if not isinstance(track, dict):
            raise ValueError("Invalid voice context.")
        if (exclude is not None and track.get("id") == exclude) or track.get("mode") != "step" or track.get("mute"):
            continue
        if float(track.get("volume", .65)) <= 0:
            continue
        if enabled(track["steps"]):
            active.append(track)
    role = identify(current_steps) if current_steps is not None else None
    occupied = [identify(track["steps"]) for track in active]
    if role is None:
        role = next((key for key in ("foundation", "backbeat", "offbeat") if key not in occupied), None)
    if role is None:
        extras = ("house percussion", "electro answer", "broken percussion")
        role = min(extras, key=lambda key: (occupied.count(key), extras.index(key)))
    variants = PATTERNS[role]
    pattern = variants[variation % len(variants)]
    return dict(steps=[i in pattern for i in range(16)], groove_role=role)
