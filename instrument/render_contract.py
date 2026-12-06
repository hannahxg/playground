"""Visible facility members and validated, scene-specific local TD frames."""
import hashlib
import json
import time


def scene_members(display):
    if display.get('editing'):
        return {'editing': display['editing'], **(
            {'reference': display['reference']} if display.get('reference') else {})}
    return display.get('cards') or {}


def game_scene_id(game):
    return f"{game['session']}:{game.get('round', 0)}"


def validated_game_frame(runtime, scene_id, expected):
    """A marker-only, stale or partially replaced frame is never a ready space."""
    try:
        meta = json.loads((runtime / 'frame-ready.json').read_text(encoding='utf-8'))
        content = (runtime / 'frame.jpg').read_bytes()
        if (expected < 2 or meta['scene_id'] != scene_id or meta['facility_count'] != expected
                or meta['point_count'] <= 0 or not 0 <= time.time() - meta['updated'] < 1.5
                or hashlib.sha256(content).hexdigest() != meta['sha256']):
            return b'', None
        return content, meta
    except (OSError, ValueError, KeyError, TypeError):
        return b'', None
