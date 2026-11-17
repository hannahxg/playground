"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time
import numpy as np

last_frame = 0
drift = {}
particles = {}
transforms = {}
runtime = Path(RUNTIME)
state_file = runtime / "state.json"
frame_file = runtime / "frame.jpg"
temporary_frame = runtime / "frame-next.jpg"


def load_particles(key, point_file):
    if key not in particles:
        with np.load(point_file) as data:
            points = data["points"].copy()
            colors = np.clip((data["color"] - .075) * 1.2, 0, 1)
            velocities = data["velocity"].copy()
        rng = np.random.default_rng(sum(map(ord, key)))
        detailed = points + rng.normal(0, [.0035, .0035, .006], points.shape).astype("f")
        particles[key] = (points, colors, velocities, detailed)
    return particles[key]


def onFrameStart(frame):
    global last_frame
    now = time.time()
    if now - last_frame < .075 or not state_file.exists():
        return
    dt = min(.25, max(.001, now - last_frame))
    last_frame = now
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if now - state["updated"] > 2:
        return
    network = parent()
    camera = network.op("camera")
    camera.par.tx, camera.par.ty, camera.par.tz = state["camera"]
    camera.par.fov = math.degrees(2 * math.atan(math.tan(math.radians(43 / 2)) * state["aspect"]))
    render = network.op("forest_view")
    render.par.resolutionh = round(1280 / state["aspect"])
    display = state.get("display", {})
    performing = display.get("performing", False)
    render.par.geometry = " ".join(CARDS[key][0] for key in display.get("cards", {}) if key in CARDS) \
        if performing and display.get("cards") else "/__no_playing_facilities__" if performing else "cut????"
    preview = state.get("preview") or {}
    following = 1 - math.exp(-dt * 5)
    for index, (key, (name, position, rotation, point_file)) in enumerate(CARDS.items()):
        card = network.op(name)
        stage = display.get("cards", {}).get(key)
        visible = not performing or stage is not None
        card.render = visible
        if not visible:
            continue
        goal_position = np.asarray(stage["position"] if stage else position, dtype=float)
        goal_rotation = np.degrees(stage["rotation"]) if stage else np.asarray(rotation, dtype=float)
        goal_scale = stage["scale"] if stage else 1
        previous_position, previous_rotation, previous_scale = transforms.get(key,
            (np.asarray(position, dtype=float), np.asarray(rotation, dtype=float), 1.0))
        place = previous_position + (goal_position - previous_position) * following
        turn = previous_rotation + (goal_rotation - previous_rotation) * following
        scale = previous_scale + (goal_scale - previous_scale) * following
        transforms[key] = (place, turn, scale)
        x, y, z = place
        rx, ry, rz = turn
        previous = drift.get(key, 0)
        loop = previous + .24 * (state["loops"].get(key, 0) - previous)
        drift[key] = loop
        hit_at, gain = state["hits"].get(key, (0, 0))
        age = min(1, max(0, (now - hit_at) / .9))
        pulse = gain * math.sin(math.pi * age) ** .7 if age < 1 else 0
        listening = 0.0
        if preview.get("fragment") == key:
            elapsed = now - preview.get("at", 0)
            remaining = preview.get("duration", 0) - elapsed
            if elapsed >= 0 and remaining > 0:
                listening = min(1, elapsed / .15, remaining / .25) * (.65 + .15 * math.sin(now * 5))
        energy = max(pulse, loop * .5, listening * .55)
        idle = 1 - min(1, energy)
        phase = index * 2.399
        breath = (.68 * math.sin(now * .62 + phase) + .32 * math.sin(now * .91 - phase)) * idle
        card.par.tx = x + math.sin(now * 1.7 + x) * loop * .1 + breath * .015
        card.par.ty = y + math.sin(now * 1.15 + z) * loop * .06 + breath * .02
        card.par.tz = z
        card.par.rx = rx
        card.par.ry = ry + math.sin(now * .8) * loop * 2 + breath * .5
        card.par.rz = rz + pulse * 2.5 + listening * math.sin(now * 3) * .6
        card.par.sx = card.par.sy = card.par.sz = scale * (1 + energy * .025 + breath * .004)
        points, colors, velocities, detailed = load_particles(key, point_file)
        dense = performing or listening > 0
        if dense:
            points = np.concatenate((points, detailed))
            colors = np.concatenate((colors, colors))
            velocities = np.concatenate((velocities, velocities))
        # Keep seven eighths of the structure stable; only a fine outer layer disperses.
        fringe = (np.arange(len(points)) % 8 == 0).astype("f")[:, None]
        wave = np.sin(points[:, 1] * 4 + points[:, 0] * 2 - now * 5)
        positions = points + velocities * (.22 * pulse + .06 * listening) * fringe
        positions[:, 2] += wave * energy * .025
        channels = network.op(name + "_points")
        signature = (round(energy, 3), dense)
        if energy > 0 or channels.fetch("visual_state", None) != signature:
            channels.store("values", np.ascontiguousarray(np.concatenate((positions, colors), axis=1).T))
            channels.store("visual_state", signature)
            channels.cook(force=True)
    finish = network.op("mist_finish")
    finish.cook(force=True)
    finish.save(str(temporary_frame), asynchronous=False)
    try:
        temporary_frame.replace(frame_file)
    except PermissionError:
        pass
