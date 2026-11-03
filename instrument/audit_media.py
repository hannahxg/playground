"""Check source decoding and the exact preset windows without changing source files."""
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from server import CATALOG, FRAGMENTS, prepare

HERE = Path(__file__).resolve().parent


def main():
    prepare()
    recordings = CATALOG["audio"]
    presets = {}
    errors = {}
    for key, item in recordings.items():
        path = HERE.parent / "audio_dataset/audio" / item["url"].rsplit("/", 1)[-1]
        try:
            with sf.SoundFile(path) as audio:
                peak = 0
                for block in audio.blocks(blocksize=65536, dtype="float32"):
                    if not np.isfinite(block).all():
                        raise ValueError("Non-finite samples")
                    peak = max(peak, float(np.max(np.abs(block))))
                if peak == 0:
                    raise ValueError("Silent recording")
                for fragment in FRAGMENTS.values():
                    if fragment["sound"] != key:
                        continue
                    audio.seek(round(fragment["start"] * audio.samplerate))
                    window = audio.read(round((fragment["end"] - fragment["start"]) * audio.samplerate),
                                        dtype="float32")
                    presets[fragment["id"]] = {
                        "sound": key, "frames": len(window),
                        "peak": float(np.max(np.abs(window))) if len(window) else 0,
                    }
        except (ValueError, OSError, RuntimeError) as error:
            errors[key] = str(error)
    report = {"recordings": len(recordings), "errors": errors, "presets": presets}
    path = HERE / "_processing/media_audit.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{len(recordings) - len(errors)}/{len(recordings)} recordings decoded; "
          f"{sum(item['peak'] > 0 for item in presets.values())}/{len(FRAGMENTS)} presets are non-silent.")
    print(path)


if __name__ == "__main__":
    main()

