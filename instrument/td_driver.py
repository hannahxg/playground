"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time
import numpy as np

last_frame = 0
drift = {}
particles = {}
runtime = Path(RUNTIME)
state_file = runtime / "state.json"
frame_file = runtime / "frame.jpg"
temporary_frame = runtime / "frame-next.jpg"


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
    for index, (key, (name, position, rotation, point_file)) in enumerate(CARDS.items()):
        card = network.op(name)
        x, y, z = position
        rx, ry, rz = rotation
        previous = drift.get(key, 0)
        loop = previous + .24 * (state["loops"].get(key, 0) - previous)
        drift[key] = loop
        hit_at, gain = state["hits"].get(key, (0, 0))
        age = min(1, max(0, (now - hit_at) / .9))
        pulse = gain * math.sin(math.pi * age) ** .7 if age < 1 else 0
        idle = (1 - min(1, pulse * 4 + loop * 4))
        phase = index * 2.399
        breath = (.68 * math.sin(now * .62 + phase) + .32 * math.sin(now * .91 - phase)) * idle
        card.par.tx = x + math.sin(now * 1.7 + x) * loop * .65 + breath * .025
        card.par.ty = y + math.sin(now * 1.15 + z) * loop * .22 + breath * .04
        card.par.ry = ry + math.sin(now * .8) * loop * 12 + breath * 1.2
        card.par.sx = card.par.sy = card.par.sz = 1 + breath * .012
        if key not in particles:
            with np.load(point_file) as data:
                particles[key] = (data["points"], data["color"], data["velocity"])
        points, colors, velocities = particles[key]
        channels = network.op(name + "_points")
        if pulse or channels.fetch("pulse", None) != pulse:
            positions = points + velocities * pulse * 2.1
            channels.store("values", np.ascontiguousarray(np.concatenate((positions, colors), axis=1).T))
            channels.store("pulse", pulse)
            channels.cook(force=True)
    finish = network.op("mist_finish")
    finish.cook(force=True)
    finish.save(str(temporary_frame), asynchronous=False)
    try:
        temporary_frame.replace(frame_file)
    except PermissionError:
        pass
