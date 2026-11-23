"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time
import numpy as np

last_frame = 0
drift = {}
particles = {}
levels = {}
reduced = {}
counts = {}
frame_times = []
last_metrics = 0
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
            levels[key] = {budget: data[f'lod_{budget}'].copy() for budget in (6000,12000)
                           if f'lod_{budget}' in data}
        particles[key] = (points, colors, velocities)
    return particles[key]


def sliced_particles(voice, stage):
    signature = (stage["fragment"], *stage["crop"], *stage["center"], *stage["matrix"])
    cached = slices.get(voice)
    if cached and cached[0] == signature:
        return cached[1]
    key = stage["fragment"]
    points, colors, velocity = load_particles(key, CARDS[key][3])
    lo, hi = points[:, 0].min(), points[:, 0].max()
    left, right = lo + (hi - lo) * np.asarray(stage["crop"])
    selected = (points[:, 0] >= left) & (points[:, 0] <= right)
    base = points[selected]
    matrix = np.asarray(stage["matrix"], dtype="f").reshape(3, 3)
    center = np.asarray(stage["center"], dtype="f")
    xyz = (base - center) @ matrix.T
    rgb = colors[selected]
    vel = velocity[selected] @ matrix.T
    result = (xyz.astype("f"), rgb, vel)
    slices[voice] = (signature, result)
    return result


def draw(network, name, voice, fragment, position, rotation, scale, state, now, index, stage=None, limit=None):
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
    if state.get('display',{}).get('mode') == 'edit':
        loop = pulse = listening = energy = breath = 0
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
        points, colors, velocities = load_particles(key, CARDS[key][3])
        if limit and len(points) > limit:
            cache_key = (key,limit)
            if cache_key not in reduced:
                chosen = levels[key].get(limit)
                if chosen is None:
                    chosen = np.linspace(0,len(points)-1,limit,dtype=int)
                reduced[cache_key] = (points[chosen], colors[chosen], velocities[chosen])
            points, colors, velocities = reduced[cache_key]
    counts[name] = len(points)
    if not len(points):
        card.render = False
        return False
    card.render = True
    channels = network.op(name + "_points")
    signature = (round(energy, 3), len(points), tuple(stage["crop"]) if stage else None,
                 tuple(stage["matrix"]) if stage else None, key)
    if energy > 0 or channels.fetch("visual_state", None) != signature:
        fringe = (np.arange(len(points)) % 8 == 0).astype("f")[:, None]
        positions = points + velocities * (.22 * pulse + .06 * listening) * fringe
        positions[:, 2] += np.sin(points[:, 1] * 4 + points[:, 0] * 2 - now * 5) * energy * .025
        coverage = 1 if stage else min(2.2,(len(particles[key][0])/len(points))**.5)
        values = np.concatenate((positions, colors, np.full((len(points),1),coverage,dtype='f')),axis=1)
        channels.store("values", np.ascontiguousarray(values.T))
        channels.store("visual_state", signature)
        channels.cook(force=True)
    return True


def onFrameStart(frame):
    global last_frame, last_metrics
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
    target = network.op('target')
    target.par.tx, target.par.ty, target.par.tz = state.get('target', [0, 2, 0])
    camera.par.fov = math.degrees(2 * math.atan(math.tan(math.radians(43 / 2)) * state["aspect"]))
    render = network.op("forest_view")
    render.par.resolutionh = round(1280 / state["aspect"])
    display = state.get("display", {})
    performing = display.get("performing", False)
    mode = display.get('mode', 'perform' if performing else 'explore')
    editing = display.get("editing")
    names = []
    for slot in range(10):
        node = network.op("assembly" + str(slot))
        if node:
            node.render = False
    for index, (key, (name, position, rotation, point_file)) in enumerate(CARDS.items()):
        visible = mode == 'explore'
        network.op(name).render = visible
        if visible and draw(network, name, key, key, position, rotation, 1, state, now, index,
                            limit=state.get('lod',{}).get(key)):
            names.append(name)
    voices = display.get("cards", {}) if performing else {"editing": editing} if editing else {}
    reference = network.op('edit_reference')
    if reference:
        reference.render = False
    if mode == 'edit' and display.get('reference'):
        voices = {'reference':display['reference'], **voices}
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
    frame_times.append(time.time())
    while frame_times and frame_times[0] < time.time()-30:
        frame_times.pop(0)
    if now-last_metrics > 1:
        elapsed = frame_times[-1]-frame_times[0]
        metrics = dict(mode=mode, point_count=sum(counts.get(name,0) for name in names),
                       visible_objects=len(names), fps=(len(frame_times)-1)/elapsed if elapsed else 0,
                       updated=time.time())
        (runtime/'metrics.json').write_text(json.dumps(metrics),encoding='utf-8')
        last_metrics = now
