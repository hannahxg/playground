"""Compare existing CLAP retrieval with additional windows on equipment recordings."""
import json
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from scipy.signal import resample_poly

from server import CATALOG, FRAGMENTS, SEARCH, prepare

HERE = Path(__file__).resolve().parent
QUERIES = ("seesaw creak", "a single metal clank")


def window_vectors(item, model, processor):
    path = HERE.parent / "audio_dataset/audio" / item["url"].rsplit("/", 1)[-1]
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    size = min(rate * 8, len(mono))
    starts = sorted({0, (len(mono) - size) // 2, len(mono) - size})
    divisor = gcd(rate, 48000)
    windows = [resample_poly(mono[start:start + size], 48000 // divisor, rate // divisor) for start in starts]
    inputs = processor(audio=windows, sampling_rate=48000, return_tensors="pt", padding="repeatpad")
    with torch.inference_mode():
        output = model.get_audio_features(**inputs)
        features = output if isinstance(output, torch.Tensor) else output.pooler_output
        features = torch.nn.functional.normalize(features.float(), dim=-1).numpy()
    return features, [round(start / rate, 3) for start in starts]


def main():
    prepare()
    audio = CATALOG["audio"]
    audio_ids, baseline = SEARCH.index("audio")
    vectors = {query: SEARCH.vector("audio", query) for query in QUERIES}
    model, processor = SEARCH.model("audio")
    subset = {frag["sound"] for frag in FRAGMENTS.values() if audio[frag["sound"]]["group"] == "equipment"}
    for query in QUERIES:
        subset.update(key for key in SEARCH.rank("audio", query)[:12] if audio[key]["group"] == "equipment")
    windows, failures = {}, {}
    for key in sorted(subset):
        try:
            windows[key] = window_vectors(audio[key], model, processor)
        except (OSError, RuntimeError, ValueError) as error:
            failures[key] = str(error)

    report = {"audio_checkpoint": "laion/clap-htsat-unfused", "image_checkpoint": "openai/clip-vit-base-patch32",
              "scope": "Three eight-second windows on the curated and top-ranked equipment candidates.",
              "decision": "Keep the original index pending a listening review.",
              "decode_failures": failures, "audio": {}, "images": {}}
    for query, vector in vectors.items():
        scores = dict(zip(audio_ids, (baseline @ vector).tolist()))
        revised = scores.copy()
        starts = {}
        for key, (features, offsets) in windows.items():
            local = features @ vector
            winner = int(local.argmax())
            if local[winner] > scores[key]:
                revised[key] = float(local[winner])
                starts[key] = offsets[winner]

        def top(values, offsets):
            return [dict(id=key, title=audio[key]["title"], score=values[key], start=offsets.get(key))
                    for key in sorted(values, key=values.get, reverse=True)[:5]]

        report["audio"][query] = {"middle": top(scores, {}), "with_extra_windows": top(revised, starts)}
    for query in ("seesaw", "swing chains"):
        report["images"][query] = [dict(id=key, title=CATALOG["images"][key]["title"])
                                   for key in SEARCH.rank("images", query)[:5]]
    path = HERE / "_processing/retrieval_review.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()

