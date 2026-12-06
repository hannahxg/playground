"""Audio-relative slices and a shared spatial assembly for TD and the browser."""
import math
import numpy as np
import copy
from collections import OrderedDict
from adaptive_selection import select_region
from assembly import dock
_slice_cache=OrderedDict()


def slice_cloud(points, crop):
    """Map the full recording to the occupied local X extent, without padding."""
    low, high = float(points[:, 0].min()), float(points[:, 0].max())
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
    signature=(fragment['id'],id(points),start,end,duration,str(fragment.get('selection')))
    if signature in _slice_cache:
        _slice_cache.move_to_end(signature)
        return copy.deepcopy(_slice_cache[signature][1])
    region,chosen=select_region(points,crop,fragment['selection']) if fragment.get('selection') else (None,slice_cloud(points,crop))
    kept = points[chosen]
    if len(kept):
        low, high = kept.min(axis=0), kept.max(axis=0)
    else:
        low = high = np.asarray(fragment["visual_center"])
    result=dict(fragment=fragment["id"], crop=crop, selection=region, center=((low + high) / 2).tolist(),
                bounds=[low.tolist(), high.tolist()], point_count=len(kept), source_duration=duration)
    _slice_cache[signature]=(points,copy.deepcopy(result))
    while len(_slice_cache)>1024:
        _slice_cache.popitem(last=False)
    return result


def display_layout(playback, fragments, aspect, audio, clouds, edit=None, view=None):
    editing = describe_slice(edit, fragments, audio, clouds) if edit else None
    audio_only = dict(id=edit.get('id'), title=audio[edit['sound']]['title']) \
        if edit and editing is None and edit.get('sound') in audio else None
    performing = bool(playback.get("playing") and playback.get("play") and not edit and view != 'explore')
    collage = not edit and (view == 'collage' or performing)
    cards, extent = {}, []
    if collage:
        for track in playback.get("tracks", playback.get('active', [])):
            piece = describe_slice(track, fragments, audio, clouds)
            if piece is None:
                continue
            slot = int(track["slot"])
            if slot < 0:
                continue
            scale = fragments[piece["fragment"]]["visual_fit"] * 1.35
            piece.update(node=f"assembly{slot}",scale=scale)
            cards[track["id"]] = piece
        dock(cards,clouds)
        for piece in cards.values():
            if piece["point_count"]:
                matrix=np.asarray(piece['matrix']).reshape(3,3)
                low, high = piece["bounds"]
                corners = np.array([[x, y, z] for x in (low[0], high[0])
                                    for y in (low[1], high[1]) for z in (low[2], high[2])])
                extent.extend((corners - piece["center"]) @ matrix.T * piece['scale'] + piece['position'])
    distance = 3.5
    if extent:
        extent = np.asarray(extent) - [0, 2, 0]
        radius=float(np.linalg.norm(extent,axis=1).max())
        half_angle=min(math.radians(43/2),math.atan(math.tan(math.radians(43/2))*max(.6,aspect)))
        distance=max(3.5,radius/math.sin(half_angle)*1.12)
    reference = None
    if editing:
        source = fragments[editing["fragment"]]
        low, high = clouds[source['id']].min(axis=0), clouds[source['id']].max(axis=0)
        scale = source['visual_fit'] * 1.3
        editing.update(node="assembly0", track=edit.get('id'), name=source.get('name', source['id']),
                       center=((low+high)/2).tolist(), position=[0, 2, 0], rotation=[0, 0, 0],
                       scale=scale, matrix=np.eye(3).reshape(-1).tolist())
        reference = dict(editing, node='edit_reference', crop=[0, 1], selection=None, opacity=.12,
                         point_count=len(clouds[source['id']]))
        distance = max(3.5, max(float(high[1]-low[1]), float(high[0]-low[0])/max(.6, aspect)) *
                       scale / (2*math.tan(math.radians(43/2))) * 1.25)
    mode = 'edit' if editing or audio_only else 'perform' if collage else 'explore'
    return dict(mode=mode, performing=performing, cards=cards, editing=editing,
                reference=reference, audio_only=audio_only, forest_count=len(fragments),
                distance=distance if collage or editing else 15)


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
