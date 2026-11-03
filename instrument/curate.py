"""Build reproducible transparent paper cuts from the selected source photos."""
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps
from facility_masks import TRACES, save_points, trace

HERE = Path(__file__).resolve().parent
# Image number, display name, recording ID, first sample window, relationship.
SELECTION = [
    (410, "Seesaw", "42775", 0.05, 1.75, "source type"),
    (10, "Swing in the grass", "96222", 1, 4, "source type"),
    (408, "Roundabout", "204757", 2, 5, "source type"),
    (1, "Slide", "811888", 0, 2, "source type"),
    (6, "Flooded swing", "42776", 0, 1.2, "association"),
    (8, "Empty swing", "75093", 3, 6, "source type"),
    (9, "Garden frame", "519405", 2, 12, "association"),
    (7, "Old frame", "519405", 12, 22, "association"),
    (11, "Playground frame", "60935", 1, 9, "association"),
    (12, "Playground coach", "60935", 9, 17, "association"),
    (13, "Climbing frame", "531378", 0, 1.65, "association"),
    (14, "Climbing bars", "143648", 1, 3, "association"),
    (15, "Play structure", "201949", 1, 4, "association"),
    (18, "Playground clearing", "462855", 5, 15, "association"),
    (20, "Closed playground", "165013", 1, 5, "association"),
    (411, "Far corner", "731374", 3, 11, "association"),
]
# Irregular paper edges, in normalized coordinates.
EDGES = {
    410: [(.02,.30),(.14,.15),(.54,.30),(.93,.20),(.99,.74),(.72,.93),(.28,1),(.12,.70)],
    10: [(.12,.04),(.30,.05),(.43,.59),(.68,.70),(.80,.46),(.90,.05),(.99,.09),(.96,.71),(.74,.99),(.46,.95),(.24,.76)],
    408: [(.07,.62),(.25,.43),(.48,.01),(.63,.14),(.78,.42),(.98,.71),(.76,.91),(.40,1),(.08,.85)],
    1: [(.05,.23),(.31,.03),(.46,.11),(.75,.04),(.98,.37),(.98,.72),(.81,.90),(.39,.98),(.08,.86)],
    6: [(.22,0),(.67,.04),(.90,.25),(.72,.52),(.91,.84),(.37,1),(.05,.79),(.15,.43)],
    8: [(.04,.30),(.20,.25),(.35,.24),(.52,.54),(.88,.55),(.98,.87),(.80,.98),(.29,.92),(.02,.67)],
    9: [(.05,.36),(.33,.09),(.52,.17),(.70,.03),(.94,.21),(.99,.57),(.79,.89),(.41,.80),(.06,.98)],
    7: [(.16,.24),(.47,.14),(.83,.29),(.94,.62),(.71,.94),(.29,.91),(.05,.68)],
    11: [(.06,.31),(.27,.13),(.45,.02),(.61,.14),(.73,.08),(.97,.35),(.89,.72),(.45,.98),(.10,.84)],
    12: [(.03,.46),(.24,.23),(.46,.14),(.66,.05),(.92,.17),(.95,.69),(.80,.94),(.52,.84),(.30,.97),(.07,.74)],
    13: [(.08,.49),(.27,.32),(.39,.04),(.60,.11),(.66,.29),(.91,.33),(.97,.67),(.71,.83),(.44,.92),(.17,.76)],
    14: [(.03,.58),(.18,.28),(.34,.14),(.49,.01),(.58,.27),(.88,.26),(.99,.55),(.82,.78),(.57,.81),(.29,1)],
    15: [(.03,.39),(.13,.20),(.23,.07),(.35,.13),(.46,.23),(.61,.12),(.78,.15),(.94,.32),(.88,.79),(.59,.98),(.15,.87)],
    18: [(.07,.44),(.33,.24),(.58,.27),(.83,.16),(.99,.36),(.98,.76),(.76,.94),(.31,.84),(.05,.91)],
    20: [(.06,.51),(.27,.36),(.49,.24),(.65,.37),(.91,.43),(.98,.67),(.77,.93),(.29,.98),(.02,.75)],
    411: [(.01,.42),(.28,.14),(.49,.02),(.62,.24),(.91,.29),(.98,.74),(.77,.93),(.45,.79),(.16,.99)],
}

def build():
    target = HERE / "_processing" / "fragments"
    target.mkdir(parents=True, exist_ok=True)
    fragments = []
    for index, (number, name, sound, start, end, relation) in enumerate(SELECTION):
        filename = f"playground_{number:04}.jpg"
        fragment_id = f"cut-{number:04}"
        with Image.open(HERE.parent / "image_dataset" / "images" / filename) as source:
            source = ImageOps.exif_transpose(source)
            if number in TRACES:
                image = trace(source, number)
                save_points(image, target / f"{fragment_id}.npz", number)
            else:
                image = ImageOps.fit(source, (480, 390), centering=(0.5, 0.58)).convert("RGBA")
                mask = Image.new("L", image.size)
                ImageDraw.Draw(mask).polygon(
                    [(round(x * 479), round(y * 389)) for x, y in EDGES[number]], fill=255
                )
                image.putalpha(mask.filter(ImageFilter.GaussianBlur(1.2)))
        image.save(target / f"{fragment_id}.png", optimize=True)
        ring = index % 2
        angle = (index // 2) * math.tau / (len(SELECTION) // 2) + ring * .26
        radius = 4.35 if ring else 2.45
        position = [math.sin(angle) * radius, .7 + (index * 5 % 11) * .28 + ring * .3,
                    math.cos(angle) * radius]
        rotation = [math.cos(index * 2) * .16, angle + math.sin(index * 2.4) * .82,
                    math.sin(index * 5) * .12]
        fragments.append(dict(id=fragment_id, image=filename, name=name, sound=sound,
                              start=start, end=end, relation=relation, position=position, rotation=rotation))
    (target / "forest-layout.json").write_text(json.dumps(fragments), encoding="utf-8")
    return fragments


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))

