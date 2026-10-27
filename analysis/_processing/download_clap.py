"""Download only the CLAP files needed for local inference; no private media is sent."""
from pathlib import Path
import argparse
import sys

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_support import configure_runtime

configure_runtime(ANALYSIS_DIR)
from huggingface_hub import list_repo_files, snapshot_download

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-clip", action="store_true", help="Also prepare CLIP for a fresh clone")
    args = parser.parse_args()
    files = list_repo_files("laion/clap-htsat-unfused")
    weights = "model.safetensors" if "model.safetensors" in files else "pytorch_model.bin"
    folder = snapshot_download(
        "laion/clap-htsat-unfused",
        local_dir=ANALYSIS_DIR / "_processing/model_cache/clap-htsat-unfused",
        allow_patterns=["*.json", "*.txt", weights, "README.md"],
    )
    print("CLAP checkpoint is available:", folder)
    if args.include_clip:
        from analysis_support import resolve_clip_checkpoint
        print("CLIP checkpoint is available:", resolve_clip_checkpoint(
            ANALYSIS_DIR.parents[1] / "w2_class", ANALYSIS_DIR / "_processing"))
