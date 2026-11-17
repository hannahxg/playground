"""Shared display layout for the browser pick targets and TD particle stage."""
import math


def display_layout(playback, fragments, aspect):
    performing = bool(playback.get("playing") and playback.get("play"))
    keys = list(dict.fromkeys(t["fragment"] for t in playback.get("active", [])
                            if t.get("fragment") in fragments))
    cards = {}
    if performing and keys:
        count = len(keys)
        columns = min(4, max(1, math.ceil(math.sqrt(count * aspect))))
        columns = min(count, columns)
        rows = math.ceil(count / columns)
        scale = 2.2 if count == 1 else 1.8 if count == 2 else 1.5 if count <= 4 else 1.25
        for i, key in enumerate(keys):
            row, col = divmod(i, columns)
            row_count = min(columns, count - row * columns)
            yaw = .13 if i % 2 else -.13
            center = fragments[key].get("visual_center", [0, 0, 0])
            fitted = scale * fragments[key].get("visual_fit", 1)
            offset_x = math.cos(yaw) * center[0] + math.sin(yaw) * center[2]
            offset_z = -math.sin(yaw) * center[0] + math.cos(yaw) * center[2]
            cards[key] = dict(position=[(col - (row_count - 1) / 2) * 2.95 * scale - offset_x * fitted,
                                        2 + ((rows - 1) / 2 - row) * 2.35 * scale - center[1] * fitted,
                                        -.45 * row + .16 * math.cos(i * 2.4) - offset_z * fitted],
                              rotation=[0, yaw, 0], scale=fitted)
        distance = max(6, min(23, max(columns * 2.95 * scale / aspect,
                                    rows * 2.35 * scale) / (2 * math.tan(math.radians(43 / 2))) * 1.15))
    else:
        distance = 13.5
    return dict(performing=performing, cards=cards, distance=distance)
