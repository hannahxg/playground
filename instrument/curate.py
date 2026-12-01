"""Build reproducible transparent paper cuts from the selected source photos."""
import json
import math
import csv
import hashlib
from pathlib import Path

from PIL import Image, ImageOps
from facility_masks import TRACES
from cloud_geometry import build_cloud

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
    cache_path = target / 'cache.json'
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    generator = b''.join((HERE/name).read_bytes() for name in
                         ['facility_masks.py','cloud_geometry.py','point_cloud_study.py'])
    fragments = []
    with (EXTRA / "selection.csv").open(encoding="utf-8", newline="") as source:
        added = [(int(row["image"]), row["name"], row["sound"], float(row["start"]),
                  float(row["end"]), row["relation"]) for row in csv.DictReader(source)]
    selection = SELECTION + added
    rings = [(16, 2.6), (20, 3.8), (24, 5), (28, 6.2), (30, 7.4), (32, 8.6)]
    slots = [(ring, slot, count, radius) for ring, (count, radius) in enumerate(rings)
             for slot in range(count)]
    outer_rings = [(36, 10), (38, 11.4), (40, 12.8), (36, 14.2)]
    outer_slots = [(ring + len(rings), slot, count, radius)
                   for ring, (count, radius) in enumerate(outer_rings)
                   for slot in range(count)]
    if len(selection) > len(slots) + len(outer_slots):
        raise ValueError('The forest supports up to 300 different facilities.')
    for index, (number, name, sound, start, end, relation) in enumerate(selection):
        filename = f"playground_{number:04}.jpg"
        fragment_id = f"cut-{number:04}"
        source_path = HERE.parent / 'image_dataset/images' / filename
        mask_path = None if number in TRACES else EXTRA / f"{number:04}.png"
        signature = hashlib.sha256(generator + source_path.read_bytes() +
                                   (mask_path.read_bytes() if mask_path else b'')).hexdigest()
        products = [target / f'{fragment_id}{suffix}' for suffix in ('.npz','.png','-preview.png')]
        if cache.get(fragment_id) != signature or not all(path.exists() for path in products):
            image = build_cloud(source_path,number,mask_path,products[0])
            image.save(products[1], optimize=True)
            image.thumbnail((320, 260))
            image.save(products[2], optimize=True)
            cache[fragment_id] = signature
            cache_path.write_text(json.dumps(cache),encoding='utf-8')
            print(f'Prepared depth particles {index+1}/{len(selection)}: {fragment_id}',flush=True)
        # Spread each source category through the grove rather than using one ring per category.
        if index < len(slots):
            ring, slot, count, radius = slots[index * 17 % len(slots)]
        else:
            ring, slot, count, radius = outer_slots[(index - len(slots)) * 17 % len(outer_slots)]
        angle = slot * math.tau / count + ring * .23
        # Keep each facility's size while opening gaps across the grove.
        radius *= 1.8
        height = .75 + (index * 7 % 23) * .17 + ring * .20
        position = [math.sin(angle) * radius, 2 + (height - 2) * 1.45,
                    math.cos(angle) * radius]
        rotation = [math.cos(index * 2) * .16, angle + math.sin(index * 2.4) * .82,
                    math.sin(index * 5) * .12]
        fragments.append(dict(id=fragment_id, image=filename, name=name, sound=sound,
                              start=start, end=end, relation=relation, position=position, rotation=rotation))
    (target / "forest-layout.json").write_text(json.dumps(fragments), encoding="utf-8")
    cache_path.write_text(json.dumps(cache), encoding='utf-8')
    return fragments


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))

