"""Attribute native MP3 decoder diagnostics to the corresponding source files."""
from pathlib import Path
import json
import subprocess
import sys

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ANALYSIS_DIR.parent))
from project_paths import AUDIO_FILES_DIR, AUDIO_METADATA_PATH
from analysis_support import center_segment, write_json


if __name__ == "__main__":
    if "--child" in sys.argv:
        for path in sorted(AUDIO_FILES_DIR.glob("*.mp3")):
            print("FILE " + path.name, flush=True)
            waveform, details = center_segment(path)
        print("DONE", flush=True)
    else:
        result = subprocess.run([sys.executable, "-u", __file__, "--child"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
        lines = result.stdout.decode("utf-8", errors="replace").splitlines()
        current = None
        warnings = {}
        for line in lines:
            if line.startswith("FILE "):
                current = line[5:]
            elif line != "DONE" and line.strip():
                warnings.setdefault(current, []).append(line)
        import csv
        with AUDIO_METADATA_PATH.open(encoding="utf-8-sig", newline="") as handle:
            input_hashes = {row["filename"]: row["sha256"] for row in csv.DictReader(handle)}
        report = {"files": len(input_hashes), "input_hashes": input_hashes, "warning_files": warnings,
                  "method": "sequential prefix decoding through the centre segment"}
        write_json(ANALYSIS_DIR / "_processing/reports/audio_decoder_audit.json", report)
        print(json.dumps(report, indent=2))
