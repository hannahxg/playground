"""Build the editable Playground network from the TouchDesigner MCP."""
from pathlib import Path
import math
import json
import numpy as np

folder = Path(__file__).resolve().parent
runtime = folder / "_processing" / "td"
runtime.mkdir(parents=True, exist_ok=True)
assets = folder / "_processing" / "fragments"
layout = json.loads((assets / "forest-layout.json").read_text(encoding="utf-8"))
network = root.op("playground_forest") or root.create(baseCOMP, "playground_forest")
for child in network.children:
    if child.valid:
        child.destroy()

target = network.create(nullCOMP, "target")
target.par.ty = 2
camera = network.create(cameraCOMP, "camera")
camera.par.lookat = target.path
camera.par.tz = 16
camera.par.ty = 5
camera.par.fov = 43

cards = {}
material = network.create(constantMAT, "particle_material")
material.nodeY = -40
callback = network.create(textDAT, "particle_channels")
callback.text = """def onCook(scriptOp):
    values = scriptOp.fetch('values', None)
    if values is None:
        return
    scriptOp.copyNumpyArray(values)
"""
for i, fragment in enumerate(layout):
    key = fragment["id"]
    name = key.replace("-", "")
    position = fragment["position"]
    rotation = tuple(map(math.degrees, fragment["rotation"]))
    point_file = assets / (key + ".npz")
    channels = network.create(scriptCHOP, name + "_points")
    channels.par.callbacks = callback.path
    channels.nodeX, channels.nodeY = i * 180, 260
    with np.load(point_file) as data:
        channels.store("values", np.ascontiguousarray(np.concatenate((data["points"], data["color"]), axis=1).T))
    channels.cook(force=True)
    card = network.create(geometryCOMP, name)
    for child in card.children:
        child.destroy()
    particle = card.create(fileSOP, "particle")
    particle.par.file = (folder / "particle.obj").as_posix()
    particle.display = particle.render = True
    card.par.material = material.path
    card.par.instancing = True
    card.par.instanceop = channels.path
    card.par.instancetx, card.par.instancety, card.par.instancetz = "chan1", "chan2", "chan3"
    card.par.instancecolorop = channels.path
    card.par.instancer, card.par.instanceg, card.par.instanceb = "chan4", "chan5", "chan6"
    card.par.tx, card.par.ty, card.par.tz = position
    card.par.rx, card.par.ry, card.par.rz = rotation
    card.nodeX, card.nodeY = i * 180, 80
    cards[key] = (card.name, position, rotation, point_file.as_posix())

for slot in range(10):
    name = f"assembly{slot}"
    channels = network.create(scriptCHOP, name + "_points")
    channels.par.callbacks = callback.path
    channels.nodeX, channels.nodeY = slot * 180, 620
    card = network.create(geometryCOMP, name)
    for child in card.children:
        child.destroy()
    particle = card.create(fileSOP, "particle")
    particle.par.file = (folder / "particle.obj").as_posix()
    particle.display = particle.render = True
    card.par.material = material.path
    card.par.instancing = True
    card.par.instanceop = channels.path
    card.par.instancetx, card.par.instancety, card.par.instancetz = "chan1", "chan2", "chan3"
    card.par.instancecolorop = channels.path
    card.par.instancer, card.par.instanceg, card.par.instanceb = "chan4", "chan5", "chan6"
    card.render = False
    card.nodeX, card.nodeY = slot * 180, 440

render = network.create(renderTOP, "forest_view")
render.par.camera = camera.path
render.par.geometry = "cut????"
render.par.resolutionw, render.par.resolutionh = 1280, 640
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb, render.par.bgcolora = .965, .96, .945, 1
render.nodeX, render.nodeY = 0, -200
blur = network.create(blurTOP, "diffused_light")
blur.inputConnectors[0].connect(render)
blur.par.size = 1.5
blur.nodeX, blur.nodeY = 180, -200
finish = network.create(crossTOP, "mist_finish")
finish.inputConnectors[0].connect(render)
finish.inputConnectors[1].connect(blur)
finish.par.cross = .018
finish.nodeX, finish.nodeY = 360, -200
camera.nodeX, camera.nodeY = 0, -40
target.nodeX, target.nodeY = 180, -40

driver = network.create(executeDAT, "browser_input")
driver.text = (
    f"RUNTIME = {runtime.as_posix()!r}\nCARDS = {cards!r}\n"
    + (folder / "td_driver.py").read_text(encoding="utf-8")
)
driver.par.framestart = True
driver.nodeX, driver.nodeY = 540, -200
render.cook(force=True)
update = folder/'td_update.py'
exec(compile(update.read_text(encoding='utf-8'),str(update),'exec'),dict(globals(),__file__=str(update),SAVE_SCENE=False))
print("PLAYGROUND_FOREST_READY", render.width, render.height, len(cards), render.errors())
