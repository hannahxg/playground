"""Audio-relative slices and a shared spatial assembly for TD and the browser."""
import math
import numpy as np


def slice_cloud(points, crop):
    """Map the full recording to the occupied local X extent, without padding."""
    low, high = points[:, 0].min(), points[:, 0].max()
    left, right = low + (high - low) * np.asarray(crop)
    return np.flatnonzero((points[:, 0] >= left) & (points[:, 0] <= right))


def rotation_matrix(angles):
    x, y, z = angles
    cx, cy, cz = math.cos(x), math.cos(y), math.cos(z)
    sx, sy, sz = math.sin(x), math.sin(y), math.sin(z)
    return np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array(
        [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array(
        [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])


def describe_slice(track, fragments, audio, clouds):
    fragment = fragments.get(track.get("fragment"))
    sound = audio.get(track.get("sound"))
    if fragment is None or sound is None:
        return None
    duration = float(sound["duration"])
    start, end = float(track["start"]), float(track["end"])
    if not all(math.isfinite(x) for x in (duration, start, end)) or duration <= 0 or end <= start:
        raise ValueError("Invalid source-relative slice.")
    crop = np.clip([start / duration, end / duration], 0, 1).tolist()
    points = clouds[fragment["id"]]
    kept = points[slice_cloud(points, crop)]
    if len(kept):
        low, high = kept.min(axis=0), kept.max(axis=0)
    else:
        low = high = np.asarray(fragment["visual_center"])
    return dict(fragment=fragment["id"], crop=crop, center=((low + high) / 2).tolist(),
                bounds=[low.tolist(), high.tolist()], point_count=len(kept), source_duration=duration)


# Close attachment points form one overlapping structure instead of a gallery.
ATTACHMENTS = [
    ((-.2, 1.9, 0), (.05, .3, .07)),
    ((0, 2.2, .1), (.15, -.25, math.pi / 2)),
    ((.2, 1.95, -.2), (.1, math.pi / 2, -.2)),
    ((-.15, 2.05, .2), (-.45, -.75, -.15)),
    ((.25, 2.15, .1), (.2, .85, .85)),
    ((-.15, 1.9, -.15), (.35, -1.1, 1.35)),
    ((0, 2.3, -.1), (-.4, .4, .1)),
    ((-.25, 2.2, -.1), (.35, 1.4, -.65)),
]


def display_layout(playback, fragments, aspect, audio, clouds, edit=None):
    performing = bool(playback.get("playing") and playback.get("play"))
    cards, extent = {}, []
    if performing:
        for track in playback.get("active", []):
            piece = describe_slice(track, fragments, audio, clouds)
            if piece is None:
                continue
            slot = int(track["slot"])
            if not 0 <= slot < len(ATTACHMENTS):
                continue
            position, rotation = ATTACHMENTS[slot]
            matrix = rotation_matrix(rotation)
            scale = fragments[piece["fragment"]]["visual_fit"] * 1.35
            piece.update(node=f"assembly{slot}", position=list(position), rotation=list(rotation),
                         matrix=matrix.reshape(-1).tolist(), scale=scale)
            cards[track["id"]] = piece
            if piece["point_count"]:
                low, high = piece["bounds"]
                corners = np.array([[x, y, z] for x in (low[0], high[0])
                                    for y in (low[1], high[1]) for z in (low[2], high[2])])
                extent.extend((corners - piece["center"]) @ matrix.T * scale + position)
    distance = 3.5
    if extent:
        extent = np.asarray(extent) - [0, 2, 0]
        radius = np.linalg.norm(extent[:, [0, 2]], axis=1).max()
        height = np.abs(extent[:, 1]).max()
        distance = max(3.5, min(23, max(radius / max(.6, aspect), height) /
                             math.tan(math.radians(43 / 2)) * 1.35 + radius))
    editing = describe_slice(edit, fragments, audio, clouds) if edit and not performing else None
    if editing:
        source = fragments[editing["fragment"]]
        editing.update(node="assembly0", center=[0, 0, 0], position=source["position"],
                       rotation=source["rotation"], scale=1,
                       matrix=rotation_matrix(source["rotation"]).reshape(-1).tolist())
    return dict(performing=performing, cards=cards, editing=editing,
                distance=distance if performing else 13.5)
