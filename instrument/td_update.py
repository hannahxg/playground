"""Update the existing particle scene without rebuilding its geometry or MCP."""
from pathlib import Path

folder = Path(__file__).resolve().parent
network = op("/playground_forest")
if network is None:
    raise RuntimeError("Open Playground-Particles-Fifty.toe before applying this update.")
driver = network.op("browser_input")
runtime, cards = driver.module.RUNTIME, driver.module.CARDS
driver.text = f"RUNTIME = {runtime!r}\nCARDS = {cards!r}\n" + (folder / "td_driver.py").read_text(encoding="utf-8")
render = network.op("forest_view")
render.par.bgcolorr, render.par.bgcolorg, render.par.bgcolorb = .965, .96, .945
network.op("diffused_light").par.size = 3
network.op("mist_finish").par.cross = .055
if project.name.startswith("Playground-Performance"):
    project.save()
else:
    project.save("D:/DFPI/skills_coding/touchdesigner_official_mcp/Playground-Performance.toe")
print("Playground: crisp particles, preview motion and performance layout enabled.")
