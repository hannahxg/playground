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
    ((.15, 1.8, .25), (-.3, -.5, 1.1)),
    ((-.1, 2.35, -.25), (.5, 1.0, -.9)),
]


def display_layout(playback, fragments, aspect, audio, clouds, edit=None, view=None):
    editing = describe_slice(edit, fragments, audio, clouds) if edit else None
    audio_only = dict(id=edit.get('id'), title=audio[edit['sound']]['title']) \
        if edit and editing is None and edit.get('sound') in audio else None
    performing = bool(playback.get("playing") and playback.get("play") and not edit and view != 'explore')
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
    reference = None
    if editing:
        source = fragments[editing["fragment"]]
        low, high = clouds[source['id']].min(axis=0), clouds[source['id']].max(axis=0)
        scale = source['visual_fit'] * 1.3
        editing.update(node="assembly0", track=edit.get('id'), name=source.get('name', source['id']),
                       center=((low+high)/2).tolist(), position=[0, 2, 0], rotation=[0, 0, 0],
                       scale=scale, matrix=np.eye(3).reshape(-1).tolist())
        reference = dict(editing, node='edit_reference', crop=[0, 1], opacity=.12,
                         point_count=len(clouds[source['id']]))
        distance = max(3.5, max(float(high[1]-low[1]), float(high[0]-low[0])/max(.6, aspect)) *
                       scale / (2*math.tan(math.radians(43/2))) * 1.25)
    mode = 'edit' if editing or audio_only else 'perform' if performing else 'explore'
    return dict(mode=mode, performing=performing, cards=cards, editing=editing,
                reference=reference, audio_only=audio_only, forest_count=len(fragments),
                distance=distance if performing or editing else 15)


def browse_levels(camera, fragments, aspect, budget=2_000_000):
    """Limit browsing density while keeping source geometry intact for editing."""
    result, sizes = {}, {}
    for key, source in fragments.items():
        distance = max(.5, float(np.linalg.norm(np.asarray(camera)-source['position'])))
        projected = source.get('visual_height', 2) / distance * (1280/max(.6, aspect)) / \
            (2*math.tan(math.radians(43/2)))
        target = 36000 if projected >= 220 else 12000 if projected >= 100 else 6000
        result[key] = min(source.get('point_count', 36000), target)
        sizes[key] = projected
    total = sum(result.values())
    for key in sorted(result, key=sizes.get):
        while total > budget and result[key] > 6000:
            lower = 12000 if result[key] > 12000 else 6000
            total -= result[key]-lower
            result[key] = lower
    return result
