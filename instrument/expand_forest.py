"""Prepare reviewable facility-mask candidates from the existing image catalogue."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ImageDraw
from scipy.ndimage import label

HERE = Path(__file__).resolve().parent
CLASSES = ['slide', 'swing set', 'climbing frame', 'seesaw', 'merry-go-round', 'playground equipment']
GROUPS = {'slides': [0, 5], 'swings': [1, 5], 'climbing': [2, 5], 'seesaws_and_roundabouts': [3, 4, 5]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weights', required=True)
    parser.add_argument('--text-weights', required=True)
    parser.add_argument('--count', type=int, default=125)
    parser.add_argument('--broad', action='store_true', help='Review lower-confidence candidates across all image groups.')
    parser.add_argument('--output', type=Path, default=HERE / '_processing/forest-expansion')
    args = parser.parse_args()
    import torch
    from ultralytics import YOLOE
    from ultralytics.nn.text_model import MobileCLIPTS
    from curate import SELECTION
    torch.set_num_threads(4)
    target = args.output
    target.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader((HERE.parent / 'image_dataset/metadata.csv').open(encoding='utf-8-sig')))
    extra = list(csv.DictReader((HERE / 'forest_assets/selection.csv').open(encoding='utf-8')))
    excluded = {r[0] for r in SELECTION} | {int(r['image']) for r in extra}
    groups = dict(GROUPS)
    if args.broad:
        groups['playground_spaces'] = list(range(len(CLASSES)))
    queues = [[r for r in rows if r['source_group'] == group and
               int(Path(r['filename']).stem.split('_')[1]) not in excluded] for group in GROUPS]
    if args.broad:
        queues.append([r for r in rows if r['source_group'] == 'playground_spaces' and
                       int(Path(r['filename']).stem.split('_')[1]) not in excluded])
    ordered = [q[i] for i in range(max(map(len, queues))) for q in queues if i < len(q)]
    model = YOLOE(args.weights)
    model.model.clip_model = MobileCLIPTS(torch.device('cpu'), weight=args.text_weights)
    model.set_classes(CLASSES, embeddings=model.model.get_text_pe(CLASSES, cache_clip_model=True))
    candidates = []
    for row in ordered:
        number = int(Path(row['filename']).stem.split('_')[1])
        cached = target / f'{number:04}.json'
        if cached.exists():
            record = json.loads(cached.read_text())
        else:
            with Image.open(HERE.parent / 'image_dataset/images' / row['filename']) as raw:
                image = ImageOps.contain(ImageOps.exif_transpose(raw).convert('RGB'), (640, 640))
            result = model.predict(np.asarray(image)[:, :, ::-1].copy(), conf=.12 if args.broad else .24, imgsz=640,
                                   retina_masks=True, device='cpu', verbose=False)[0]
            record = None
            if result.masks is not None:
                choices = []
                for i, box in enumerate(result.boxes):
                    category = int(box.cls.item())
                    mask = result.masks.data[i].cpu().numpy() > .5
                    allowed = range(len(CLASSES)) if args.broad else groups[row['source_group']]
                    if category not in allowed or not (.008 if args.broad else .018) < mask.mean() < (.88 if args.broad else .68):
                        continue
                    components, _ = label(mask)
                    sizes = np.bincount(components.ravel())
                    keep = sizes >= max(12, mask.sum() * .001)
                    keep[0] = False
                    mask = keep[components]
                    choices.append((float(box.conf.item()) * float(mask.mean()) ** .25,
                                    category, mask, float(box.conf.item())))
                if choices:
                    _, category, mask, confidence = max(choices, key=lambda x: x[0])
                    Image.fromarray(mask.astype('uint8') * 255).save(target / f'{number:04}.png')
                    record = dict(image=number, category=CLASSES[category], confidence=confidence,
                                  group=row['source_group'], area=float(mask.mean()))
            cached.write_text(json.dumps(record), encoding='utf-8')
        if record:
            candidates.append(record)
            print(f"Candidates {len(candidates)} / {args.count}: {number:04}", flush=True)
        if len(candidates) >= args.count:
            break
    (target / 'candidates.json').write_text(json.dumps(candidates, indent=2), encoding='utf-8')
    for page, start in enumerate(range(0, len(candidates), 30)):
        sheet = Image.new('RGB', (1200, 1000), '#e7e9e5')
        draw = ImageDraw.Draw(sheet)
        for i, record in enumerate(candidates[start:start+30]):
            number = record['image']
            with Image.open(HERE.parent / 'image_dataset/images' / f'playground_{number:04}.jpg') as raw:
                image = ImageOps.exif_transpose(raw).convert('RGBA')
            with Image.open(target / f'{number:04}.png') as raw_mask:
                image.putalpha(raw_mask.resize(image.size, Image.Resampling.NEAREST))
            image.thumbnail((190, 165))
            x, y = (i % 6) * 200, (i // 6) * 200
            sheet.paste(image, (x + (200-image.width)//2, y+20), image)
            draw.text((x+6, y+4), f"{number:04} {record['category'].replace('playground ', '')}", fill='#263c30')
        sheet.save(target / f'review-{page+1}.jpg')
    print(f"READY: {len(candidates)} different source photographs", flush=True)


if __name__ == '__main__':
    main()
