"""Build the editable Playground network from the TouchDesigner MCP."""
from pathlib import Path
import math

folder = Path(__file__).resolve().parent
runtime = folder / "_processing" / "td"
runtime.mkdir(parents=True, exist_ok=True)
ids = (410, 10, 408, 1, 6, 8, 9, 7, 11, 12)
network = root.op("playground_forest") or root.create(baseCOMP, "playground_forest")
for child in network.children:
    child.destroy()

target = network.create(nullCOMP, "target")
target.par.ty = 2
camera = network.create(cameraCOMP, "camera")
camera.par.lookat = target.path
camera.par.tz = 16
camera.par.ty = 5
camera.par.fov = 43

cards = {}
for i, number in enumerate(ids):
    key = f"cut-{number:04}"
    name = f"cut{number:04}"
    ring = i % 2
    angle = (i // 2) * math.tau / 5 + ring * .34
    radius = 5.7 if ring else 3.2
    position = (math.sin(angle) * radius, .65 + (i * 5 % 9) * .43 + ring * .42,
                math.cos(angle) * radius)
    rotation = tuple(map(math.degrees, (math.cos(i * 2) * .16,
                        angle + math.sin(i * 2.4) * .82, math.sin(i * 5) * .12)))
    source = network.create(moviefileinTOP, name + "_image")
    source.par.file = (folder / "_processing" / "fragments" / (key + ".png")).as_posix()
    source.nodeX, source.nodeY = i * 180, 400
    material = network.create(constantMAT, name + "_material")
    material.par.colormap = source.path
    material.par.blending = True
    material.nodeX, material.nodeY = i * 180, 240
    card = network.create(geometryCOMP, name)
    for child in card.children:
        child.destroy()
    plane = card.create(gridSOP, "paper")
    plane.par.sizex, plane.par.sizey = 2.55, 2.07
    plane.display = plane.render = True
    card.par.material = material.path
    card.par.tx, card.par.ty, card.par.tz = position
    card.par.rx, card.par.ry, card.par.rz = rotation
    card.nodeX, card.nodeY = i * 180, 80
    sparks = []
    for index in range(4):
        spark = network.copy(card, name=f"spark{number:04}_{index}")
        spark.render = False
        spark.nodeX, spark.nodeY = i * 180, 640 + index * 140
        sparks.append(spark.name)
    cards[key] = (card.name, position, rotation, sparks)

render = network.create(renderTOP, "forest_view")
render.par.camera = camera.path
render.par.geometry = "cut???? spark*"
render.par.resolutionw, render.par.resolutionh = 900, 450
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb = .19, .17, .23
render.nodeX, render.nodeY = 0, -200
camera.nodeX, camera.nodeY = 0, -40
target.nodeX, target.nodeY = 180, -40

driver = network.create(executeDAT, "browser_input")
driver.text = (
    f"RUNTIME = {runtime.as_posix()!r}\nCARDS = {cards!r}\n"
    + (folder / "td_driver.py").read_text(encoding="utf-8")
)
driver.par.framestart = True
driver.nodeX, driver.nodeY = 180, -200
render.cook(force=True)
print("PLAYGROUND_FOREST_READY", render.width, render.height, len(cards), render.errors())
