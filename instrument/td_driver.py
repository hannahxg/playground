"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time
import numpy as np

last_frame = 0
drift = {}
particles = {}
slices = {}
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


def sliced_particles(voice, stage):
    signature = (stage["fragment"], *stage["crop"], *stage["center"], *stage["matrix"])
    cached = slices.get(voice)
    if cached and cached[0] == signature:
        return cached[1]
    key = stage["fragment"]
    points, colors, velocity, detailed = load_particles(key, CARDS[key][3])
    lo, hi = points[:, 0].min(), points[:, 0].max()
    left, right = lo + (hi - lo) * np.asarray(stage["crop"])
    selected = (points[:, 0] >= left) & (points[:, 0] <= right)
    base = points[selected]
    detail = detailed[selected].copy()
    detail[:, 0] = np.clip(detail[:, 0], left, right)
    matrix = np.asarray(stage["matrix"], dtype="f").reshape(3, 3)
    center = np.asarray(stage["center"], dtype="f")
    xyz = (np.concatenate((base, detail)) - center) @ matrix.T
    rgb = np.tile(colors[selected], (2, 1))
    vel = np.tile(velocity[selected], (2, 1)) @ matrix.T
    result = (xyz.astype("f"), rgb, vel)
    slices[voice] = (signature, result)
    return result


def draw(network, name, voice, fragment, position, rotation, scale, state, now, index, stage=None):
    card = network.op(name)
    if card is None:
        return False
    key = fragment
    previous = drift.get(voice, 0)
    loop = previous + .24 * (state["loops"].get(voice, 0) - previous)
    drift[voice] = loop
    hit_at, gain = state["hits"].get(voice, (0, 0))
    age = max(0, (now - hit_at) / .9)
    pulse = gain * math.sin(math.pi * age) ** .7 if age < 1 else 0
    preview = state.get("preview") or {}
    listening = 0.0
    if preview.get("fragment") == key:
        elapsed = now - preview.get("at", 0)
        remaining = preview.get("duration", 0) - elapsed
        if elapsed >= 0 and remaining > 0:
            listening = min(1, elapsed / .15, remaining / .25) * (.65 + .15 * math.sin(now * 5))
    energy = max(pulse, loop * .5, listening * .55)
    phase = index * 2.399
    breath = (.68 * math.sin(now * .62 + phase) + .32 * math.sin(now * .91 - phase)) * (1 - min(1, energy))
    x, y, z = position
    rx, ry, rz = rotation
    card.par.tx = x + math.sin(now * 1.7 + x) * loop * .1 + breath * .015
    card.par.ty = y + math.sin(now * 1.15 + z) * loop * .06 + breath * .02
    card.par.tz = z
    card.par.rx = rx
    card.par.ry = ry + math.sin(now * .8) * loop * 2 + breath * .5
    card.par.rz = rz + pulse * 2.5 + listening * math.sin(now * 3) * .6
    card.par.sx = card.par.sy = card.par.sz = scale * (1 + energy * .025 + breath * .004)
    if stage:
        points, colors, velocities = sliced_particles(voice, stage)
    else:
        points, colors, velocities, detailed = load_particles(key, CARDS[key][3])
        if listening > 0:
            points = np.concatenate((points, detailed))
            colors = np.tile(colors, (2, 1))
            velocities = np.tile(velocities, (2, 1))
    if not len(points):
        card.render = False
        return False
    card.render = True
    fringe = (np.arange(len(points)) % 8 == 0).astype("f")[:, None]
    positions = points + velocities * (.22 * pulse + .06 * listening) * fringe
    positions[:, 2] += np.sin(points[:, 1] * 4 + points[:, 0] * 2 - now * 5) * energy * .025
    channels = network.op(name + "_points")
    signature = (round(energy, 3), len(points), tuple(stage["crop"]) if stage else None,
                 tuple(stage["matrix"]) if stage else None, key)
    if energy > 0 or channels.fetch("visual_state", None) != signature:
        channels.store("values", np.ascontiguousarray(np.concatenate((positions, colors), axis=1).T))
        channels.store("visual_state", signature)
        channels.cook(force=True)
    return True


def onFrameStart(frame):
    global last_frame
    now = time.time()
    if now - last_frame < .075 or not state_file.exists():
        return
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
    editing = display.get("editing")
    names = []
    for slot in range(8):
        node = network.op("assembly" + str(slot))
        if node:
            node.render = False
    for index, (key, (name, position, rotation, point_file)) in enumerate(CARDS.items()):
        visible = not performing and not (editing and editing["fragment"] == key)
        network.op(name).render = visible
        if visible and draw(network, name, key, key, position, rotation, 1, state, now, index):
            names.append(name)
    voices = display.get("cards", {}) if performing else {"editing": editing} if editing else {}
    for voice in list(slices):
        if voice not in voices:
            del slices[voice]
    for index, (voice, stage) in enumerate(voices.items()):
        if draw(network, stage["node"], voice, stage["fragment"], stage["position"], [0, 0, 0],
                stage["scale"], state, now, index, stage):
            names.append(stage["node"])
    # Explicit geometry selection prevents hidden source nodes leaking into the render.
    render.par.geometry = " ".join(names) or "/__no_playing_facilities__"
    finish = network.op("mist_finish")
    finish.cook(force=True)
    finish.save(str(temporary_frame), asynchronous=False)
    try:
        temporary_frame.replace(frame_file)
    except PermissionError:
        pass
