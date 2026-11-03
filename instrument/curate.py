"""Build reproducible transparent paper cuts from the selected source photos."""
import json
import math
import csv
from pathlib import Path

from PIL import Image, ImageOps
from facility_masks import TRACES, save_points, trace

HERE = Path(__file__).resolve().parent
EXTRA = HERE / "forest_assets"
# Image number, display name, recording ID, first sample window, relationship.
SELECTION = [
    (410, "Seesaw", "42775", 0.05, 1.75, "source type"),
    (10, "Swing in the grass", "96222", 1, 4, "source type"),
    (408, "Roundabout", "204757", 2, 5, "source type"),
    (1, "Slide", "811888", 0, 2, "source type"),
    (6, "Flooded swing", "42776", 0, 1.2, "association"),
    (8, "Empty swing", "75093", 3, 6, "source type"),
    (9, "Garden frame", "519405", 2, 12, "association"),
    (7, "Old frame", "155028", 12, 22, "association"),
    (11, "Playground frame", "60935", 1, 9, "association"),
    (12, "Playground coach", "396994", 9, 17, "association"),
    (13, "Climbing frame", "531378", 0, 1.65, "association"),
    (14, "Climbing bars", "143648", 1, 3, "association"),
    (15, "Play structure", "201949", 1, 4, "association"),
    (18, "Playground clearing", "462855", 5, 15, "association"),
    (20, "Closed playground", "165013", 1, 5, "association"),
    (411, "Far corner", "731374", 3, 11, "association"),
]
def build():
    target = HERE / "_processing" / "fragments"
    target.mkdir(parents=True, exist_ok=True)
    fragments = []
    with (EXTRA / "selection.csv").open(encoding="utf-8", newline="") as source:
        added = [(int(row["image"]), row["name"], row["sound"], float(row["start"]),
                  float(row["end"]), row["relation"]) for row in csv.DictReader(source)]
    selection = SELECTION + added
    rings = [(8, 2.55), (12, 4.1), (14, 5.65), (16, 7.2)]
    slots = [(ring, slot, count, radius) for ring, (count, radius) in enumerate(rings)
             for slot in range(count)]
    for index, (number, name, sound, start, end, relation) in enumerate(selection):
        filename = f"playground_{number:04}.jpg"
        fragment_id = f"cut-{number:04}"
        with Image.open(HERE.parent / "image_dataset" / "images" / filename) as source:
            source = ImageOps.exif_transpose(source)
            mask_path = None if number in TRACES else EXTRA / f"{number:04}.png"
            image = trace(source, number, mask_path)
            save_points(image, target / f"{fragment_id}.npz", number)
        image.save(target / f"{fragment_id}.png", optimize=True)
        # Spread each source category through the grove rather than using one ring per category.
        ring, slot, count, radius = slots[index * 17 % len(slots)]
        angle = slot * math.tau / count + ring * .23
        position = [math.sin(angle) * radius, .65 + (index * 5 % 17) * .20 + ring * .30,
                    math.cos(angle) * radius]
        rotation = [math.cos(index * 2) * .16, angle + math.sin(index * 2.4) * .82,
                    math.sin(index * 5) * .12]
        fragments.append(dict(id=fragment_id, image=filename, name=name, sound=sound,
                              start=start, end=end, relation=relation, position=position, rotation=rotation))
    (target / "forest-layout.json").write_text(json.dumps(fragments), encoding="utf-8")
    return fragments


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))

