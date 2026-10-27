"""Meaningful cache/sampling checks and final deliverable validation."""
from pathlib import Path
import argparse
import json
import sys
import tempfile

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ANALYSIS_DIR.parent))
from project_paths import *
from analysis_support import (
    configure_runtime, center_segment, save_features, load_features, ranking,
    sha256, write_json, validate_features, resolve_clip_checkpoint,
)

PROCESSING_DIR = configure_runtime(ANALYSIS_DIR)
import numpy as np
import pandas as pd
import soundfile as sf
import nbformat
from PIL import Image


def check_helpers():
    folder = PROCESSING_DIR / "tests_tmp"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as name:
        temp = Path(name)
        # A stereo 440 Hz signal tests real resampling, middle timing and mono mixing.
        rate = 44100
        t = np.arange(12 * rate) / rate
        signal = 0.2 * np.sin(2 * np.pi * 440 * t)
        sf.write(temp / "stereo.wav", np.column_stack([signal, signal / 2]), rate, subtype="FLOAT")
        waveform, details = center_segment(temp / "stereo.wav")
        assert len(waveform) == 480000
        assert details["sample_start_seconds"] == 1 and details["sample_end_seconds"] == 11
        spectrum = np.fft.rfft(waveform)
        peak_hz = np.fft.rfftfreq(len(waveform), 1 / 48000)[np.abs(spectrum).argmax()]
        assert abs(peak_hz - 440) < 0.2
        assert np.isclose(np.max(waveform), .15, atol=.003)
        sf.write(temp / "short.wav", signal[:22050], rate)
        short, details = center_segment(temp / "short.wav")
        assert len(short) == 24000 and details["sample_start_seconds"] == 0
        sf.write(temp / "silence.wav", np.zeros(1000), rate)
        try:
            center_segment(temp / "silence.wav")
            raise AssertionError("Silent audio was accepted")
        except ValueError:
            pass
        (temp / "broken.mp3").write_bytes(b"not audio")
        try:
            center_segment(temp / "broken.mp3")
            raise AssertionError("Corrupt audio was accepted")
        except sf.LibsndfileError:
            pass

        # Same data reuses cache; reorder, input changes and corruption invalidate it.
        features = np.eye(3, dtype="float32")
        path = temp / "features.npy"
        save_features(path, features, ["a", "b", "c"], {"input": "old"})
        assert np.array_equal(load_features(path, ["a", "b", "c"], {"input": "old"}), features)
        assert load_features(path, ["b", "a", "c"], {"input": "old"}) is None
        assert load_features(path, ["a", "b", "c"], {"input": "new"}) is None
        path.write_bytes(b"broken cache")
        assert load_features(path, ["a", "b", "c"], {"input": "old"}) is None
        rows = ranking(pd.DataFrame({"id": ["a", "b", "c"]}), features, features[0], 2, exclude_index=0)
        assert rows.id.tolist() == ["b", "c"] and rows.similarity.is_monotonic_decreasing
        # A cloned repository must work without the local classroom folder.
        local_class = temp / "class/workshop2_data/checkpoints/clip-vit-base-patch32"
        local_class.mkdir(parents=True)
        (local_class / "pytorch_model.bin").write_bytes(b"fixture")
        assert resolve_clip_checkpoint(temp / "class", temp / "processing") == local_class
        local_cache = temp / "processing/model_cache/clip-vit-base-patch32"
        local_cache.mkdir(parents=True)
        (local_cache / "pytorch_model.bin").write_bytes(b"fixture")
        assert resolve_clip_checkpoint(temp / "missing_class", temp / "processing") == local_cache
        from unittest.mock import patch
        with patch("huggingface_hub.snapshot_download") as download:
            expected = temp / "fresh/model_cache/clip-vit-base-patch32"
            assert resolve_clip_checkpoint(temp / "missing_class", temp / "fresh") == expected
            assert download.call_args.kwargs["local_dir"] == expected
    print("PASS: resampling, centre timing, short/stereo/silent/corrupt audio, cache reuse/invalidation, self exclusion")


def check_models():
    import torch
    from transformers import CLIPModel, CLIPProcessor, ClapModel, ClapProcessor
    from analysis_support import feature_tensor

    torch.set_num_threads(4)
    checkpoint = resolve_clip_checkpoint(WORKSPACE_ROOT / "w2_class", PROCESSING_DIR)
    model = CLIPModel.from_pretrained(checkpoint, local_files_only=True).eval()
    processor = CLIPProcessor.from_pretrained(checkpoint, local_files_only=True)
    images = []
    for path in sorted(IMAGE_FILES_DIR.glob("*.jpg"))[:2]:
        with Image.open(path) as image:
            images.append(image.convert("RGB"))
    with torch.inference_mode():
        features = feature_tensor(model.get_image_features(**processor(images=images, return_tensors="pt")))
    assert tuple(features.shape) == (2, 512)
    print("PASS: CLIP two-image smoke test", flush=True)
    del model

    checkpoint = PROCESSING_DIR / "model_cache/clap-htsat-unfused"
    model = ClapModel.from_pretrained(checkpoint, local_files_only=True).eval()
    processor = ClapProcessor.from_pretrained(checkpoint, local_files_only=True)
    paths = sorted(AUDIO_FILES_DIR.glob("*.mp3"))[:2]
    waves = [center_segment(path)[0] for path in paths]
    with torch.inference_mode():
        inputs = processor(audio=waves, sampling_rate=48000, return_tensors="pt", padding="repeatpad", truncation="rand_trunc")
        features = feature_tensor(model.get_audio_features(**inputs))
        text = feature_tensor(model.get_text_features(**processor(text=["children playing"], return_tensors="pt", padding=True)))
    assert tuple(features.shape) == (2, 512) and tuple(text.shape) == (1, 512)
    print("PASS: CLAP two-recording and text smoke test", flush=True)


def check_deliverables():
    report = {"success": True, "datasets": {}}
    for kind, expected, prefix, id_col, group_col, media_dir in [
        ("images", 500, "clip_image", "filename", "source_group", IMAGE_FILES_DIR),
        ("audio", 300, "clap_audio", "sound_id", "group", AUDIO_FILES_DIR),
    ]:
        output = ANALYSIS_OUTPUTS_DIR / kind
        frame = pd.read_csv(output / ("image_features.csv" if kind == "images" else "audio_features.csv"))
        assert len(frame) == expected and frame[id_col].is_unique
        features = np.load(output / f"{prefix}_embeddings.npy", allow_pickle=False)
        validate_features(features, expected)
        cache = json.loads((output / f"{prefix}_embeddings.json").read_text())
        assert cache["ids"] == frame[id_col].astype(str).tolist()
        assert cache["features_sha256"] == sha256(output / f"{prefix}_embeddings.npy")
        for row in frame.itertuples():
            assert (PROJECT_ROOT / row.local_path).is_file()
            assert sha256(media_dir / row.filename) == row.sha256
            assert str(row.source_url).startswith("https://")
            assert str(row.license_reference_url).startswith(("https://", "http://"))
            assert isinstance(row.license, str) and row.license.strip()
        with Image.open(output / "pca.png") as image:
            image.verify()
        search = pd.read_csv(output / "text_search.csv")
        assert len(search) == (24 if kind == "images" else 15)
        for query, rows in search.groupby("query"):
            assert rows.similarity.is_monotonic_decreasing
            assert rows[id_col].is_unique
            assert rows["rank"].tolist() == list(range(1, len(rows) + 1))
        neighbors = pd.read_csv(output / ("nearest_images.csv" if kind == "images" else "nearest_audio.csv"))
        query_col = "query_filename" if kind == "images" else "query_sound_id"
        assert len(neighbors) == (25 if kind == "images" else 15)
        for query, rows in neighbors.groupby(query_col):
            assert rows.similarity.is_monotonic_decreasing
            assert not (rows[id_col] == query).any()
        notebook_path = ANALYSIS_DIR / ("image_analysis.ipynb" if kind == "images" else "audio_analysis.ipynb")
        notebook = nbformat.read(notebook_path, as_version=4)
        nbformat.validate(notebook)
        audio_players = 0
        for cell in notebook.cells:
            if cell.cell_type == "code":
                assert cell.execution_count is not None
                assert not any(item.output_type == "error" for item in cell.outputs)
                for item in cell.outputs:
                    html = item.get("data", {}).get("text/html", "")
                    if "<audio" in html:
                        assert "base64," in html and len(html) > 1000
                        audio_players += 1
        if kind == "audio":
            assert audio_players == 33
            assert (frame.analysis_samples <= 480000).all()
            assert (frame.analysis_sample_rate == 48000).all()
            assert (frame.analysis_listening_review_status == "not_listened").all()
            audit = json.loads((PROCESSING_DIR / "reports/audio_decoder_audit.json").read_text())
            assert set(frame.loc[frame.decoder_warning_count > 0, "filename"]) == set(audit["warning_files"])
            assert (frame.sample_end_seconds <= frame.decoded_duration_seconds + .001).all()
            expected_samples = set(search.filename) | set(neighbors.filename) | set(
                frame.groupby("group").head(1).filename)
            for filename in expected_samples:
                path = output / "samples" / (Path(filename).stem + ".wav")
                with sf.SoundFile(path) as sample:
                    assert sample.samplerate == 48000 and sample.channels == 1
                    assert 0 < sample.frames <= 480000
        else:
            examples = pd.read_csv(output / "yoloe_examples.csv")
            detections = pd.read_csv(output / "yoloe_detections.csv")
            assert len(examples) == 5 and examples.source_group.nunique() == 5
            assert len(detections) == examples.detections.sum()
            for row in examples.itertuples():
                with Image.open(output / row.overlay_path) as image:
                    image.verify()
                masks = list((output / "yoloe_masks").glob(Path(row.filename).stem + "_*.png"))
                assert len(masks) == row.detections
        report["datasets"][kind] = {
            "rows": len(frame), "features": list(features.shape),
            "groups": frame[group_col].value_counts().to_dict(),
            "media_unchanged": True, "audio_players": audio_players,
            "decoder_warning_files": int((frame.decoder_warning_count > 0).sum()) if kind == "audio" else 0,
        }
    write_json(PROCESSING_DIR / "reports/acceptance.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--deliverables", action="store_true")
    args = parser.parse_args()
    check_helpers()
    if args.models:
        check_models()
    if args.deliverables:
        check_deliverables()
