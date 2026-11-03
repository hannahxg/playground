"""TouchDesigner frame callback embedded by the forest builder."""
import json
import math
from pathlib import Path
import time

last_frame = 0
drift = {}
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
    state = json.loads(state_file.read_text(encoding="utf-8"))
    if now - state["updated"] > 2:
        return
    network = parent()
    camera = network.op("camera")
    camera.par.tx, camera.par.ty, camera.par.tz = state["camera"]
    camera.par.fov = math.degrees(2 * math.atan(math.tan(math.radians(43 / 2)) * state["aspect"]))
    render = network.op("forest_view")
    render.par.resolutionh = round(900 / state["aspect"])
    for key, (name, position, rotation, sparks) in CARDS.items():
        card = network.op(name)
        x, y, z = position
        rx, ry, rz = rotation
        previous = drift.get(key, 0)
        loop = previous + .24 * (state["loops"].get(key, 0) - previous)
        drift[key] = loop
        hit_at, gain = state["hits"].get(key, (0, 0))
        pulse = gain * max(0, 1 - (now - hit_at) / .48)
        card.par.tx = x + math.sin(now * 1.7 + x) * loop * .65
        card.par.ty = y + pulse * .55 + math.sin(now * 1.15 + z) * loop * .22
        card.par.ry = ry + pulse * 29 + math.sin(now * .8) * loop * 12
        card.par.rz = rz + pulse * 14
        card.par.sx = card.par.sy = 1 + .22 * pulse
        for index, spark_name in enumerate(sparks):
            spark = network.op(spark_name)
            spark.render = pulse > .025
            if spark.render:
                age = min(1, max(0, (now - hit_at) / .48))
                angle = index * math.tau / len(sparks) + .38
                radius = .4 + age * 1.8
                spark.par.tx = x + math.cos(angle) * radius
                spark.par.ty = y + math.sin(angle) * radius
                spark.par.tz = z + (index % 2 - .5) * radius
                spark.par.sx = spark.par.sy = .28 * (1 - age) * gain
                spark.par.ry = ry + age * (45 + index * 18)
                spark.par.rz = rz + age * (30 - index * 20)
    render.cook(force=True)
    render.save(str(temporary_frame), asynchronous=False)
    try:
        temporary_frame.replace(frame_file)
    except PermissionError:
        pass
