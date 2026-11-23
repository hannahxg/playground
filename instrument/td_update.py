"""Update the existing particle scene without rebuilding its geometry or MCP."""
from pathlib import Path

folder = Path(__file__).resolve().parent
network = op("/playground_forest")
if network is None:
    raise RuntimeError("Open Playground-Particles-Fifty.toe before applying this update.")
driver = network.op("browser_input")
runtime, cards = driver.module.RUNTIME, driver.module.CARDS

# Reload the smaller shared particle primitive in every source and voice.
for card in network.children:
    primitive = card.op("particle") if card.isCOMP else None
    if primitive is not None and hasattr(primitive.par, "file"):
        primitive.par.file = (folder / "particle.obj").as_posix()
        for parameter in primitive.pars("*"):
            if parameter.name in ("loadonstartpulse", "reloadpulse"):
                parameter.pulse()

# A bounded pool gives repeated uses of a source independent crop and motion.
for slot in range(8):
    name = f"assembly{slot}"
    channels = network.op(name + "_points") or network.create(scriptCHOP, name + "_points")
    channels.par.callbacks = network.op("particle_channels").path
    channels.nodeX, channels.nodeY = slot * 180, 620
    card = network.op(name)
    if card is None:
        card = network.create(geometryCOMP, name)
        for child in card.children:
            child.destroy()
        particle = card.create(fileSOP, "particle")
        particle.par.file = (folder / "particle.obj").as_posix()
        particle.display = particle.render = True
    card.par.material = network.op("particle_material").path
    card.par.instancing = True
    card.par.instanceop = channels.path
    card.par.instancetx, card.par.instancety, card.par.instancetz = "chan1", "chan2", "chan3"
    card.par.instancecolorop = channels.path
    card.par.instancer, card.par.instanceg, card.par.instanceb = "chan4", "chan5", "chan6"
    card.render = False
    card.nodeX, card.nodeY = slot * 180, 440
driver.text = f"RUNTIME = {runtime!r}\nCARDS = {cards!r}\n" + (folder / "td_driver.py").read_text(encoding="utf-8")
render = network.op("forest_view")
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb = .965, .96, .945
network.op("diffused_light").par.size = 1.5
network.op("mist_finish").par.cross = .018
if globals().get("SAVE_SCENE", True):
    if project.name.startswith("Playground-Performance"):
        project.save()
    else:
        project.save("D:/DFPI/skills_coding/touchdesigner_official_mcp/Playground-Performance.toe")
print("Playground: source-relative point slices and spatial assembly enabled.")
