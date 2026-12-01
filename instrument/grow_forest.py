"""Pair remaining recordings with segmented photographs through shared text themes."""
import argparse
import csv
import json
import shutil
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from curate import SELECTION
from search import Search, rows

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
THEMES = [
    'children playing together in a playground', 'children laughing and shouting',
    'people talking and walking in a public park', 'running footsteps on a playground',
    'a ball game in a recreation ground', 'birds singing in trees beside a playground',
    'wind blowing through trees in an empty playground', 'rain falling on playground equipment',
    'traffic passing near a playground', 'a dog barking in a park',
    'a metal playground swing creaking', 'a seesaw moving and clanking',
    'children sliding down a slide', 'a playground roundabout turning',
    'a quiet empty playground', 'children climbing on a climbing frame',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--exclude', default='', help='Comma-separated image numbers rejected during mask review.')
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    cache = HERE / '_processing/forest-three-hundred'
    cache.mkdir(parents=True, exist_ok=True)
    search = Search(ROOT)
    signature_file = cache / 'theme-projections.npz'
    if not signature_file.exists():
        values = {}
        for kind in ('images', 'audio'):
            ids, features = search.index(kind)
            prompts = [('a photograph of ' if kind == 'images' else 'the sound of ') + theme for theme in THEMES]
            vectors = np.stack([search.vector(kind, text) for text in prompts])
            values[kind] = features @ vectors.T
            values[kind + '_ids'] = np.asarray(ids)
            print('Encoded text themes for', kind, flush=True)
        np.savez_compressed(signature_file, **values)
    if args.prepare_only:
        return
    if args.candidates is None:
        parser.error('--candidates is required to apply the expansion')
    selected_path = HERE / 'forest_assets/selection.csv'
    existing = rows(selected_path)
    used_audio = {entry[2] for entry in SELECTION} | {r['sound'] for r in existing}
    used_images = {entry[0] for entry in SELECTION} | {int(r['image']) for r in existing}
    audio = {r['sound_id']: r for r in rows(ROOT / 'audio_dataset/metadata.csv')}
    missing_audio = sorted(set(audio) - used_audio)
    if not missing_audio:
        if len(used_images) != 300:
            raise ValueError('Every recording is assigned, but the image count is not 300.')
        print('All 300 recordings already have different facility photographs.', flush=True)
        return
    rejected = {int(value) for value in args.exclude.split(',') if value}
    candidates = [r for r in json.loads((args.candidates / 'candidates.json').read_text())
                  if r['image'] not in used_images | rejected]
    if len(candidates) < len(missing_audio):
        raise ValueError(f'{len(candidates)} reviewed masks for {len(missing_audio)} remaining recordings.')
    if len(used_audio) + len(missing_audio) != 300:
        raise ValueError('Expected exactly 300 unique source recordings.')
    with np.load(signature_file) as data:
        image_lookup = {key: i for i, key in enumerate(data['images_ids'])}
        audio_lookup = {key: i for i, key in enumerate(data['audio_ids'])}
        image_projection = data['images'][[image_lookup[f"playground_{r['image']:04}.jpg"] for r in candidates]]
        audio_projection = data['audio'][[audio_lookup[key] for key in missing_audio]]

    def relative(values):
        centered = values - values.mean(axis=1, keepdims=True)
        return centered / np.maximum(np.linalg.norm(centered, axis=1, keepdims=True), 1e-8)

    # CLIP and CLAP stay in their own feature spaces. Only shared theme profiles
    # are compared. Global assignment gives every recording a different photo.
    compatibility = relative(audio_projection) @ relative(image_projection).T
    sound_indices, image_indices = linear_sum_assignment(-compatibility)
    records = []
    for sound_index, image_index in zip(sound_indices, image_indices):
        sound_id = missing_audio[sound_index]
        candidate = candidates[image_index]
        number = candidate['image']
        source = audio[sound_id]
        duration = float(source['duration_seconds'])
        length = min(10 if source['group'] == 'people' else 14, duration)
        start = max(0, (duration - length) / 2)
        name = f'Play equipment {number:04}'
        existing.append(dict(image=number, name=name, sound=sound_id, start=round(start, 3),
                             end=round(start + length, 3), relation='CLIP/CLAP theme association'))
        shutil.copy2(args.candidates / f'{number:04}.png', HERE / 'forest_assets' / f'{number:04}.png')
        theme = int(audio_projection[sound_index].argmax())
        records.append(dict(image=number, sound=sound_id, group=source['group'],
                            audio_theme=THEMES[theme], compatibility=float(compatibility[sound_index, image_index]),
                            review_priority='high' if compatibility[sound_index, image_index] < .1 else 'normal',
                            clip_theme_scores=image_projection[image_index].tolist(),
                            clap_theme_scores=audio_projection[sound_index].tolist(),
                            mask=candidate, listening_review='Not individually listening-reviewed'))
    with selected_path.open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=['image', 'name', 'sound', 'start', 'end', 'relation'], lineterminator='\n')
        writer.writeheader()
        writer.writerows(existing)
    report = dict(image_model='openai/clip-vit-base-patch32', audio_model='laion/clap-htsat-unfused',
                  segmentation_model='YOLOE-26s-seg', themes=THEMES, added=records,
                  rejected_masks=sorted(rejected),
                  mask_review='Contact-sheet visual review; background-heavy and fragmented masks rejected.',
                  method='Shared text-theme profiles and one-to-one maximum-weight assignment',
                  limitation='Theme associations do not establish a shared location or the actual pictured sound source. Scores are relative compatibility, not accuracy.')
    (HERE / 'forest_assets/expansion_300_review.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('Added', len(records), 'facilities; all 300 source recordings assigned.', flush=True)


if __name__ == '__main__':
    main()
