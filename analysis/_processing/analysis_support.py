"""Small I/O and validation helpers; model analysis stays visible in the notebooks."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path


def configure_runtime(analysis_dir):
    processing = Path(analysis_dir) / "_processing"
    for name, folder in {
        "HF_HOME": "model_cache/huggingface",
        "TORCH_HOME": "model_cache/torch",
        "YOLO_CONFIG_DIR": "model_cache/ultralytics",
        "MPLCONFIGDIR": "matplotlib",
        "JUPYTER_RUNTIME_DIR": "jupyter_runtime",
    }.items():
        path = processing / folder
        path.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(path)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "4")
    os.environ.setdefault("MKL_NUM_THREADS", "4")
    return processing


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resolve_clip_checkpoint(class_dir, processing_dir):
    """Reuse class weights locally; a fresh clone downloads its own ignored copy."""
    classroom = Path(class_dir) / "workshop2_data/checkpoints/clip-vit-base-patch32"
    if (classroom / "pytorch_model.bin").is_file():
        return classroom
    destination = Path(processing_dir) / "model_cache/clip-vit-base-patch32"
    if not (destination / "pytorch_model.bin").is_file():
        from huggingface_hub import snapshot_download

        snapshot_download("openai/clip-vit-base-patch32", local_dir=destination,
                          allow_patterns=["*.json", "*.txt", "pytorch_model.bin"])
    return destination


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def signature(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def validated_manifest(metadata_path, media_dir, expected_count, report_path):
    """Check actual media hashes, fail visibly instead of dropping failed rows."""
    import pandas as pd

    frame = pd.read_csv(metadata_path).sort_values("filename").reset_index(drop=True)
    # Preserve original license fields. Older Wikimedia public-domain records
    # document their status on the source page rather than a separate license URL.
    missing_license_url = frame.license_url.isna() | frame.license_url.fillna("").eq("")
    public_domain = frame.license.fillna("").str.lower().eq("public domain")
    if (missing_license_url & ~public_domain).any():
        raise ValueError("A non-public-domain record is missing its license reference")
    frame["license_reference_url"] = frame.license_url.where(~missing_license_url, frame.source_url)
    frame["license_reference_type"] = "license_document"
    frame.loc[missing_license_url, "license_reference_type"] = "source_page_public_domain_statement"
    errors = []
    if len(frame) != expected_count or not frame.filename.is_unique:
        errors.append(f"Expected {expected_count} unique filenames, found {len(frame)} rows.")
    for row in frame.itertuples():
        path = Path(media_dir) / row.filename
        if Path(row.filename).name != row.filename or not path.is_file():
            errors.append({"filename": row.filename, "error": "Missing or unsafe media path"})
        elif sha256(path) != row.sha256:
            errors.append({"filename": row.filename, "error": "SHA256 does not match collection metadata"})
    write_json(report_path, {"rows": len(frame), "metadata_sha256": sha256(metadata_path),
                             "errors": errors, "all_hashes_match": not errors})
    if errors:
        raise ValueError(f"Input validation failed; see {report_path}")
    return frame


def feature_tensor(output):
    """Match the teacher's compatibility handling for Transformers 4/5."""
    import torch

    features = output.pooler_output if hasattr(output, "pooler_output") else output
    if not isinstance(features, torch.Tensor) or features.ndim != 2:
        raise TypeError(f"Unexpected feature output: {type(features)}")
    if not torch.isfinite(features).all() or (features.norm(dim=-1) <= 0).any():
        raise ValueError("Non-finite or empty model features")
    return features / features.norm(dim=-1, keepdim=True)


def validate_features(features, count):
    import numpy as np

    if features.ndim != 2 or features.shape[0] != count or not np.isfinite(features).all():
        raise ValueError("Feature matrix has invalid dimensions or values")
    if not np.allclose(np.linalg.norm(features, axis=1), 1, atol=1e-4):
        raise ValueError("Features must have unit length")


def load_features(path, ids, config):
    import numpy as np

    path = Path(path)
    info_path = path.with_suffix(".json")
    if not path.is_file() or not info_path.is_file():
        return None
    info = json.loads(info_path.read_text(encoding="utf-8"))
    if info.get("ids") != ids or info.get("signature") != signature(config):
        return None
    try:
        if info.get("features_sha256") != sha256(path):
            return None
        array = np.load(path, allow_pickle=False)
        validate_features(array, len(ids))
        return array
    except (ValueError, OSError):
        return None


def save_features(path, features, ids, config):
    import numpy as np

    validate_features(features, len(ids))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".npy.tmp")
    with temp.open("wb") as handle:
        np.save(handle, features.astype("float32"), allow_pickle=False)
    temp.replace(path)
    write_json(path.with_suffix(".json"), {
        "ids": ids, "signature": signature(config), "configuration": config,
        "features_sha256": sha256(path), "shape": list(features.shape),
    })


def ranking(frame, embeddings, query_vector, top_k, exclude_index=None):
    import numpy as np

    scores = embeddings @ query_vector
    order = np.argsort(-scores, kind="stable")
    if exclude_index is not None:
        order = order[order != exclude_index]
    order = order[:top_k]
    result = frame.iloc[order].copy()
    result["rank"] = np.arange(1, len(order) + 1)
    result["similarity"] = scores[order]
    return result


def center_segment(path, seconds=10.0, target_rate=48000):
    """Read a bounded middle segment, mix channels and resample the signal."""
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    with sf.SoundFile(path) as recording:
        count = min(recording.frames, int(seconds * recording.samplerate))
        start = max(0, (recording.frames - count) // 2)
        # Sequential decoding preserves MP3 bit-reservoir context. A direct seek
        # can produce decoder warnings or damaged initial frames in some previews.
        remaining = start
        while remaining:
            block = recording.read(min(remaining, 65536), dtype="float32", always_2d=True)
            if not len(block):
                raise ValueError(f"Unexpected audio end before the selected segment: {path}")
            remaining -= len(block)
        values = recording.read(count, dtype="float32", always_2d=True)
        rate = recording.samplerate
        details = {
            "sample_start_seconds": start / rate,
            "sample_end_seconds": (start + len(values)) / rate,
            "decoded_duration_seconds": recording.frames / rate,
            "original_sample_rate": rate,
            "original_channels": recording.channels,
        }
    if not len(values) or not np.isfinite(values).all():
        raise ValueError(f"Invalid decoded audio: {path}")
    mono = values.mean(axis=1)
    if rate != target_rate:
        divisor = math.gcd(rate, target_rate)
        mono = resample_poly(mono, target_rate // divisor, rate // divisor)
    mono = mono[:int(seconds * target_rate)].astype("float32")
    if not np.isfinite(mono).all() or not np.any(mono):
        raise ValueError(f"Empty or silent middle segment: {path}")
    details.update({
        "analysis_sample_rate": target_rate,
        "analysis_samples": len(mono),
        "segment_rms": float(np.sqrt(np.mean(mono.astype("float64") ** 2))),
        "listening_review_status": "not_listened",
    })
    return mono, details


def decoder_quality_flags(frame, processing_dir):
    """Reuse an attributed native-decoder audit only for the same input bytes."""
    import subprocess
    import sys

    path = Path(processing_dir) / "reports/audio_decoder_audit.json"
    input_hashes = dict(zip(frame.filename, frame.sha256))
    audit = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if audit.get("input_hashes") != input_hashes:
        subprocess.run([sys.executable, str(Path(processing_dir) / "audit_audio_decode.py")],
                       check=True, capture_output=True)
        audit = json.loads(path.read_text(encoding="utf-8"))
    warnings = audit["warning_files"]
    frame = frame.copy()
    frame["decoder_warning_count"] = frame.filename.map(lambda name: len(warnings.get(name, [])))
    frame["decoder_status"] = frame.filename.map(
        lambda name: "decoded_with_warning_check_listening" if name in warnings else "decoded_no_warning")
    return frame


def plot_projection(frame, embeddings, group_column, prefix, output_dir):
    import matplotlib.pyplot as plt
    from sklearn.decomposition import PCA

    pca = PCA(n_components=2, svd_solver="full", random_state=42)
    xy = pca.fit_transform(embeddings)
    frame[f"{prefix}_x"] = xy[:, 0]
    frame[f"{prefix}_y"] = xy[:, 1]
    fig, ax = plt.subplots(figsize=(9, 6))
    for group in sorted(frame[group_column].unique()):
        subset = frame[frame[group_column] == group]
        ax.scatter(subset[f"{prefix}_x"], subset[f"{prefix}_y"], label=group,
                   s=25, alpha=0.7, edgecolors="none")
    ax.set(title=f"{prefix.upper()} features projected with PCA",
           xlabel=f"PC1 ({pca.explained_variance_ratio_[0]:.1%} variance)",
           ylabel=f"PC2 ({pca.explained_variance_ratio_[1]:.1%} variance)")
    ax.legend(title="Collection group", fontsize=9)
    ax.grid(alpha=0.15)
    fig.tight_layout()
    fig.savefig(Path(output_dir) / "pca.png", dpi=170)
    plt.show()
    plt.close(fig)
    write_json(Path(output_dir) / "pca.json", {
        "explained_variance_ratio": pca.explained_variance_ratio_.tolist(),
        "method": "PCA", "seed": 42, "group_labels": "original collection metadata; not ground truth",
    })
    return frame
