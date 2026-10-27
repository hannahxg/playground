"""Build the English analysis notebooks from readable, reproducible cell sources."""
from pathlib import Path
import shutil
import textwrap
import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]


def md(text):
    return nbf.v4.new_markdown_cell(textwrap.dedent(text).strip())


def code(text):
    return nbf.v4.new_code_cell(textwrap.dedent(text).strip())


SETUP = '''
from pathlib import Path
import sys

# Resolve the existing shared project paths from this notebook or its parents.
for base in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
    project = next((p for p in (base, base / "playground_project")
                    if (p / "project_paths.py").is_file()), None)
    if project is not None:
        sys.path.insert(0, str(project))
        break
else:
    raise FileNotFoundError("Open this notebook inside the Playground workspace.")

from project_paths import *
sys.path.insert(0, str(ANALYSIS_DIR / "_processing"))
from analysis_support import (
    configure_runtime, validated_manifest, feature_tensor, load_features,
    save_features, ranking, center_segment, plot_projection, write_json,
    sha256, validate_features, decoder_quality_flags, resolve_clip_checkpoint,
)
PROCESSING_DIR = configure_runtime(ANALYSIS_DIR)

import gc
import json
import importlib.metadata as package_metadata
import numpy as np
import pandas as pd
import torch
import matplotlib.pyplot as plt
from PIL import Image
from IPython.display import display, Markdown, Audio
from tqdm.auto import tqdm

torch.set_num_threads(4)
np.random.seed(42)
torch.manual_seed(42)
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
CLASS_DIR = WORKSPACE_ROOT / "w2_class"
print("Device:", DEVICE)
print("Interpreter:", sys.executable)
print("Collection files are read-only inputs to this analysis.")
'''


IMAGE_CELLS = [
md('''
# Playground image analysis

**Research question:** What does a playground look like, and which visual patterns recur across its equipment and spaces?

This notebook adapts the CLIP loading, batch embeddings, text search, nearest-image search, PCA and YOLOE sections of the teacher's **Workshop 2_APIs_CLIP_YOLO_SAM.ipynb**. The teacher's class materials are kept separately and are not redistributed here. This notebook reads the existing 500-image dataset without collecting or changing images. No model is trained.

Run the cells in order using the **Playground Project** kernel. Features are cached so subsequent runs can reuse them. All generated files stay in this analysis folder.
'''),
md('''
## 1. Environment and dataset

An embedding is a list of numbers describing model-recognized patterns. Similarity compares these lists; it does not measure factual correctness. Collection groups are useful reference labels, not verified labels of every object in an image.
'''),
code(SETUP),
code('''
OUTPUTS_DIR = IMAGE_ANALYSIS_OUTPUTS_DIR
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
manifest = validated_manifest(
    IMAGE_METADATA_PATH, IMAGE_FILES_DIR, 500,
    PROCESSING_DIR / "reports/image_inputs.json",
)
manifest["local_path"] = "image_dataset/images/" + manifest["filename"]
display(manifest.groupby("source_group").size().rename("image_count").to_frame())
print("Validated images:", len(manifest))

# One reproducible example per collection group; not selected for model success.
example_rows = manifest.groupby("source_group", sort=True).head(1)

def show_image_grid(rows, heading, columns=4, score_column=None):
    rows = rows.reset_index(drop=True)
    fig, axes = plt.subplots(int(np.ceil(len(rows) / columns)), columns,
                             figsize=(3.4 * columns, 3.0 * int(np.ceil(len(rows) / columns))),
                             squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for ax, row in zip(axes.flat, rows.to_dict("records")):
        with Image.open(PROJECT_ROOT / row["local_path"]) as image:
            ax.imshow(image.convert("RGB"))
        caption = row["filename"] + "\\n" + row["source_group"]
        if score_column:
            caption += f" | similarity {row[score_column]:.3f}"
        ax.set_title(caption, fontsize=8)
    fig.suptitle(heading, fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, .94))
    plt.show()
    plt.close(fig)

show_image_grid(example_rows, "One fixed example per collection group", columns=3)
'''),
md('''
## 2. CLIP: describe every image with numbers

This is the teacher's CLIP batch workflow, with project paths and cache checks added. The model checkpoint is reused from the class folder. Unit-length features let us use a dot product as cosine similarity.
'''),
code('''
from transformers import CLIPModel, CLIPProcessor

CLIP_MODEL_ID = "openai/clip-vit-base-patch32"
CLIP_CHECKPOINT_DIR = resolve_clip_checkpoint(CLASS_DIR, PROCESSING_DIR)
clip_processor = CLIPProcessor.from_pretrained(CLIP_CHECKPOINT_DIR, local_files_only=True)
clip_model = CLIPModel.from_pretrained(CLIP_CHECKPOINT_DIR, local_files_only=True).to(DEVICE).eval()

image_config = {
    "model_id": CLIP_MODEL_ID,
    "weights_sha256": sha256(CLIP_CHECKPOINT_DIR / "pytorch_model.bin"),
    "transformers": package_metadata.version("transformers"),
    "pillow": package_metadata.version("Pillow"),
    "rgb_conversion": True,
    "input_hashes": manifest["sha256"].tolist(),
}
image_ids = manifest["filename"].tolist()
embeddings_path = OUTPUTS_DIR / "clip_image_embeddings.npy"
image_embeddings = load_features(embeddings_path, image_ids, image_config)
image_cache_reused = image_embeddings is not None
'''),
code('''
if image_embeddings is None:
    feature_batches = []
    batch_size = 16 if DEVICE == "cuda" else 8
    for start in tqdm(range(0, len(manifest), batch_size), desc="CLIP image embeddings"):
        batch_rows = manifest.iloc[start:start + batch_size]
        batch_images = []
        for row in batch_rows.itertuples():
            try:
                with Image.open(PROJECT_ROOT / row.local_path) as image:
                    batch_images.append(image.convert("RGB"))
            except Exception as error:
                write_json(PROCESSING_DIR / "reports/image_failure.json",
                           {"filename": row.filename, "error": str(error)})
                raise
        inputs = clip_processor(images=batch_images, return_tensors="pt").to(DEVICE)
        with torch.inference_mode():
            features = feature_tensor(clip_model.get_image_features(**inputs))
        feature_batches.append(features.cpu().float().numpy())
    image_embeddings = np.vstack(feature_batches)
    save_features(embeddings_path, image_embeddings, image_ids, image_config)

validate_features(image_embeddings, 500)
print("Embedding matrix:", image_embeddings.shape)
print("Reused verified feature cache:", image_cache_reused)
'''),
md('''
## 3. Search images using text

CLIP converts the query into the same feature space as the images. These results are relative rankings within this dataset, not probabilities. A query such as "empty playground" may retrieve an image containing people.
'''),
code('''
def search_images_with_text(query, top_k=8):
    text_inputs = clip_processor(text=[query], return_tensors="pt", padding=True).to(DEVICE)
    with torch.inference_mode():
        text_features = feature_tensor(clip_model.get_text_features(**text_inputs))
    return ranking(manifest, image_embeddings, text_features.cpu().float().numpy()[0], top_k)

IMAGE_QUERIES = [
    "a playground with swings",
    "children playing in a playground",
    "an empty playground",
]
image_text_results = []
for query in IMAGE_QUERIES:
    results = search_images_with_text(query)
    results["query"] = query
    image_text_results.append(results)
    show_image_grid(results, query, score_column="similarity")
    display(results[["rank", "filename", "source_group", "similarity", "source_url"]])

pd.concat(image_text_results, ignore_index=True).to_csv(OUTPUTS_DIR / "text_search.csv", index=False)
'''),
md('''
## 4. Find visually similar images

This reuses the teacher's nearest-image calculation. The selected image is excluded from its own results. Similarity can reflect shape, viewpoint, colour or background as well as the equipment itself.
'''),
code('''
image_neighbor_results = []
for index, example in example_rows.iterrows():
    neighbors = ranking(manifest, image_embeddings, image_embeddings[index], 5, exclude_index=index)
    neighbors["query_filename"] = example["filename"]
    image_neighbor_results.append(neighbors)
    show_image_grid(pd.concat([manifest.loc[[index]], neighbors]),
                    f"Query first: {example['filename']} ({example['source_group']})", columns=3)

pd.concat(image_neighbor_results, ignore_index=True).to_csv(OUTPUTS_DIR / "nearest_images.csv", index=False)
write_json(OUTPUTS_DIR / "nearest_images.json", {
    key: rows["filename"].tolist()
    for key, rows in pd.concat(image_neighbor_results).groupby("query_filename", sort=False)
})
'''),
md('''
## 5. See the dataset with PCA

PCA compresses the CLIP features into two display coordinates. Nearby dots may share visual patterns, but the two axes have no fixed meaning such as "busy" or "quiet". The percentages show how much feature variation this projection retains.
'''),
code('''
manifest = plot_projection(manifest, image_embeddings, "source_group", "clip", OUTPUTS_DIR)
manifest.to_csv(OUTPUTS_DIR / "image_features.csv", index=False)

# Free the CLIP model before running the detector.
del clip_model
gc.collect()
if DEVICE == "cuda":
    torch.cuda.empty_cache()
'''),
md('''
## 6. YOLOE: five object-detection examples

This adapts the teacher's open-vocabulary YOLOE example. Seven concrete prompts describe playground equipment, furniture and people. The five images are the same fixed examples used earlier. Overlays and masks show model proposals; these are not hand-verified annotations or a count of objects across the whole dataset.
'''),
code('''
from ultralytics import YOLOE
from ultralytics.nn.text_model import MobileCLIPTS

PROJECT_CLASSES = ["slide", "swing", "climbing frame", "seesaw", "playground roundabout", "bench", "person"]
YOLOE_CHECKPOINT = CLASS_DIR / "yoloe-26s-seg.pt"
TEXT_CHECKPOINT = CLASS_DIR / "mobileclip2_b.ts"
if not YOLOE_CHECKPOINT.is_file():
    YOLOE_CHECKPOINT = PROCESSING_DIR / "model_cache/yoloe-26s-seg.pt"
if not TEXT_CHECKPOINT.is_file():
    TEXT_CHECKPOINT = PROCESSING_DIR / "model_cache/mobileclip2_b.ts"
# Ultralytics downloads missing public weights to the selected cache paths.
yoloe_model = YOLOE(str(YOLOE_CHECKPOINT))
# Pass the existing encoder explicitly to avoid a second download in the notebook folder.
yoloe_model.model.clip_model = MobileCLIPTS(torch.device(DEVICE), weight=str(TEXT_CHECKPOINT))
text_embeddings = yoloe_model.model.get_text_pe(PROJECT_CLASSES, cache_clip_model=True)
yoloe_model.set_classes(PROJECT_CLASSES, embeddings=text_embeddings)

overlay_dir = OUTPUTS_DIR / "yoloe_overlays"
mask_dir = OUTPUTS_DIR / "yoloe_masks"
overlay_dir.mkdir(exist_ok=True)
mask_dir.mkdir(exist_ok=True)
yoloe_rows, yoloe_examples = [], []
for row in example_rows.itertuples():
    result = yoloe_model.predict(
        str(PROJECT_ROOT / row.local_path), conf=0.15, imgsz=640,
        device=DEVICE, retina_masks=True, verbose=False, save=False,
    )[0]
    overlay_path = overlay_dir / (Path(row.filename).stem + ".jpg")
    overlay = Image.fromarray(result.plot()[..., ::-1])
    overlay.save(overlay_path)
    display(Markdown(f"**{row.filename} — {row.source_group}**"))
    display(overlay)
    detection_count = 0 if result.boxes is None else len(result.boxes)
    yoloe_examples.append({"filename": row.filename, "source_group": row.source_group,
                           "detections": detection_count,
                           "overlay_path": overlay_path.relative_to(OUTPUTS_DIR).as_posix()})
    if result.boxes is not None:
        for box_index, (box, confidence, class_id) in enumerate(zip(
            result.boxes.xyxy.cpu().numpy(), result.boxes.conf.cpu().numpy(),
            result.boxes.cls.cpu().numpy().astype(int),
        )):
            x1, y1, x2, y2 = box.tolist()
            yoloe_rows.append({"filename": row.filename, "class_name": result.names[class_id],
                               "confidence": float(confidence), "x1": x1, "y1": y1,
                               "x2": x2, "y2": y2, "mask_index": box_index})
    if result.masks is not None:
        for mask_index, mask in enumerate(result.masks.data.cpu().numpy() > 0.5):
            Image.fromarray((mask * 255).astype(np.uint8)).save(
                mask_dir / f"{Path(row.filename).stem}_{mask_index:03d}.png")

yoloe_detections = pd.DataFrame(yoloe_rows, columns=[
    "filename", "class_name", "confidence", "x1", "y1", "x2", "y2", "mask_index"])
yoloe_detections.to_csv(OUTPUTS_DIR / "yoloe_detections.csv", index=False)
pd.DataFrame(yoloe_examples).to_csv(OUTPUTS_DIR / "yoloe_examples.csv", index=False)
display(yoloe_detections)
del yoloe_model
gc.collect()
'''),
md('''
## 7. Observations and interpretation

The following small tables summarize actual model outputs. They are descriptive checks against the collection metadata, not an accuracy evaluation. Visual observations and limitations are recorded below after inspecting the saved examples.
'''),
code('''
query_group_counts = pd.concat(image_text_results).groupby(["query", "source_group"]).size().unstack(fill_value=0)
display(query_group_counts)
same_group = []
for rows in image_neighbor_results:
    query_name = rows["query_filename"].iloc[0]
    original_group = manifest.set_index("filename").loc[query_name, "source_group"]
    same_group.append({"query_filename": query_name, "collection_group": original_group,
                        "same_group_in_top_5": int((rows.source_group == original_group).sum())})
display(pd.DataFrame(same_group))
variance = json.loads((OUTPUTS_DIR / "pca.json").read_text())["explained_variance_ratio"]
display(Markdown(f"The two PCA axes retain **{sum(variance):.1%}** of feature variance. "
                 "The plot should therefore be read as an approximate overview."))

write_json(OUTPUTS_DIR / "model_manifest.json", {
    "clip": image_config,
    "yoloe": {"checkpoint": YOLOE_CHECKPOINT.name, "weights_sha256": sha256(YOLOE_CHECKPOINT),
               "text_encoder": TEXT_CHECKPOINT.name, "text_encoder_sha256": sha256(TEXT_CHECKPOINT),
               "classes": PROJECT_CLASSES, "confidence_threshold": 0.15, "image_size": 640,
               "examples": example_rows.filename.tolist()},
    "counts": {"images": len(manifest), "yoloe_examples": len(example_rows)},
    "versions": {name: package_metadata.version(name) for name in
                 ["torch", "transformers", "ultralytics", "numpy", "pandas", "scikit-learn"]},
    "teacher_reference": "Workshop 2: CLIP embeddings, retrieval, PCA and YOLOE",
    "cache_reused": image_cache_reused,
})
print("Analysis outputs:", OUTPUTS_DIR)
'''),
md('''
<!-- REVIEW_NOTES -->
**Interpretation notes will be completed from the generated outputs.**
'''),
]


AUDIO_CELLS = [
md('''
# Playground soundscape analysis

**Research question:** Which human activities, equipment sounds and environmental textures describe the soundscape of playgrounds and nearby public play spaces?

This notebook applies the teacher's Workshop 2 workflow—embeddings, text retrieval, nearest neighbours and PCA—to audio using [CLAP](https://huggingface.co/laion/clap-htsat-unfused). CLAP is an audio-specific extension to the coursework, not a model used in the teacher's notebook.

The input is **300 distinct Freesound high-quality MP3 previews**, with source and license information retained. Each recording contributes one fixed middle segment of at most 10 seconds. Results describe that segment, not necessarily the whole recording. No model is trained and no API key is required for analysis.
'''),
md('''
## 1. Environment and dataset

Use the **Playground Project** kernel. The three groups were assigned during metadata-based collection. They can overlap acoustically: an equipment recording may also contain children or birds. They are not listening-verified labels.
'''),
code(SETUP),
code('''
import soundfile as sf
OUTPUTS_DIR = AUDIO_ANALYSIS_OUTPUTS_DIR
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
manifest = validated_manifest(
    AUDIO_METADATA_PATH, AUDIO_FILES_DIR, 300,
    PROCESSING_DIR / "reports/audio_inputs.json",
)
assert manifest.sound_id.is_unique
manifest["local_path"] = "audio_dataset/audio/" + manifest["filename"]
display(manifest.groupby("group").agg(
    recordings=("sound_id", "size"), median_seconds=("duration_seconds", "median"),
    shortest_seconds=("duration_seconds", "min"), longest_seconds=("duration_seconds", "max"),
))
print("Total source-preview hours:", round(manifest.duration_seconds.sum() / 3600, 2))
print("Source-preview licenses:", manifest.license.value_counts().to_dict())
example_rows = manifest.groupby("group", sort=True).head(1)
'''),
md('''
## 2. Prepare fixed middle segments

For each recording, read at most 10 seconds from the centre. Decode sequentially up to that segment so MP3 frame dependencies are preserved, then mix stereo channels to mono and resample the waveform to 48 kHz with an anti-aliasing filter. Short recordings keep their complete available waveform; CLAP pads them internally. No randomly chosen crop is used, and the original MP3 files are unchanged.

The segment timing table makes the sampling limitation visible. Failed decoding or an all-silent middle segment stops the analysis with a named error rather than silently removing a recording.
'''),
code('''
SAMPLE_SECONDS = 10.0
SAMPLE_RATE = 48000
segment_rows = []
for row in tqdm(manifest.itertuples(), total=len(manifest), desc="Validate middle segments"):
    try:
        waveform, details = center_segment(PROJECT_ROOT / row.local_path, SAMPLE_SECONDS, SAMPLE_RATE)
    except Exception as error:
        write_json(PROCESSING_DIR / "reports/audio_failure.json",
                   {"filename": row.filename, "error": str(error)})
        raise
    segment_rows.append({"sound_id": row.sound_id, **details})
segments = pd.DataFrame(segment_rows)
# Keep the original collection review field; this analysis does not change listening status.
segments = segments.rename(columns={"listening_review_status": "analysis_listening_review_status"})
manifest = manifest.merge(segments, on="sound_id", validate="one_to_one", sort=False)
manifest = decoder_quality_flags(manifest, PROCESSING_DIR)
manifest.to_csv(OUTPUTS_DIR / "audio_segments.csv", index=False)
display(manifest[["sound_id", "group", "duration_seconds", "sample_start_seconds", "sample_end_seconds"]].head())
print("Validated segments:", len(manifest))
print("Actual analysed minutes:", round(manifest.analysis_samples.sum() / SAMPLE_RATE / 60, 2))
flagged = manifest[manifest.decoder_warning_count > 0]
print("Source previews with recoverable decoder warnings (listening check recommended):", len(flagged))
if len(flagged):
    display(flagged[["filename", "group", "decoder_warning_count", "decoder_status"]])
'''),
md('''
## 3. CLAP: extract audio features

This follows the teacher's normalized-embedding loop, replacing image inputs with waveforms and CLIP with CLAP. The model receives no filename, title, description or group label. The unfused model is used with explicit `rand_trunc` processing; all inputs are already at most 10 seconds, so no random truncation is needed.
'''),
code('''
from transformers import ClapModel, ClapProcessor

CLAP_MODEL_ID = "laion/clap-htsat-unfused"
CLAP_CHECKPOINT_DIR = PROCESSING_DIR / "model_cache/clap-htsat-unfused"
if not (CLAP_CHECKPOINT_DIR / "config.json").is_file():
    raise FileNotFoundError("Download CLAP first: python _processing/download_clap.py")
clap_processor = ClapProcessor.from_pretrained(CLAP_CHECKPOINT_DIR, local_files_only=True)
clap_model = ClapModel.from_pretrained(CLAP_CHECKPOINT_DIR, local_files_only=True).to(DEVICE).eval()
clap_weights = next(iter(sorted(CLAP_CHECKPOINT_DIR.glob("*.safetensors"))),
                    CLAP_CHECKPOINT_DIR / "pytorch_model.bin")
audio_config = {
    "model_id": CLAP_MODEL_ID, "weights_sha256": sha256(clap_weights),
    "transformers": package_metadata.version("transformers"),
    "soundfile": package_metadata.version("soundfile"),
    "scipy": package_metadata.version("scipy"),
    "sampling": "middle segment; mono mean; polyphase resampling",
    "segment_decoder": "sequential prefix decoding in bounded blocks; v1",
    "maximum_seconds": SAMPLE_SECONDS, "sampling_rate": SAMPLE_RATE,
    "padding": "repeatpad", "truncation": "rand_trunc",
    "input_hashes": manifest.sha256.tolist(),
    "segment_start_seconds": manifest.sample_start_seconds.tolist(),
    "segment_end_seconds": manifest.sample_end_seconds.tolist(),
}
audio_ids = manifest.sound_id.astype(str).tolist()
embeddings_path = OUTPUTS_DIR / "clap_audio_embeddings.npy"
audio_embeddings = load_features(embeddings_path, audio_ids, audio_config)
audio_cache_reused = audio_embeddings is not None
'''),
code('''
if audio_embeddings is None:
    feature_batches = []
    batch_size = 4 if DEVICE == "cuda" else 2
    for start in tqdm(range(0, len(manifest), batch_size), desc="CLAP audio embeddings"):
        batch_rows = manifest.iloc[start:start + batch_size]
        waveforms = [center_segment(PROJECT_ROOT / row.local_path, SAMPLE_SECONDS, SAMPLE_RATE)[0]
                     for row in batch_rows.itertuples()]
        inputs = clap_processor(
            audio=waveforms, sampling_rate=SAMPLE_RATE, return_tensors="pt",
            padding="repeatpad", truncation="rand_trunc",
        ).to(DEVICE)
        with torch.inference_mode():
            features = feature_tensor(clap_model.get_audio_features(**inputs))
        feature_batches.append(features.cpu().float().numpy())
    audio_embeddings = np.vstack(feature_batches)
    save_features(embeddings_path, audio_embeddings, audio_ids, audio_config)

validate_features(audio_embeddings, 300)
print("Embedding matrix:", audio_embeddings.shape)
print("Reused verified feature cache:", audio_cache_reused)
'''),
md('''
## 4. Search sounds using text

As in the teacher's image search, normalize text features and rank media by cosine similarity. Each player contains the actual analysed middle segment, with its original start/end times, source and license. Playback uses the original amplitude without automatic loudness normalization.
'''),
code('''
sample_dir = OUTPUTS_DIR / "samples"
sample_dir.mkdir(exist_ok=True)

def display_audio_results(rows, heading):
    display(Markdown(f"### {heading}"))
    for row in rows.itertuples():
        waveform, details = center_segment(PROJECT_ROOT / row.local_path, SAMPLE_SECONDS, SAMPLE_RATE)
        sample_path = sample_dir / (Path(row.filename).stem + ".wav")
        sf.write(sample_path, waveform, SAMPLE_RATE, subtype="FLOAT")
        score = f" | similarity {row.similarity:.3f}" if hasattr(row, "similarity") else ""
        display(Markdown(
            f"**{row.filename}** — {row.group}{score}  \\n"
            f"{row.title}  \\n"
            f"Segment: {details['sample_start_seconds']:.2f}–{details['sample_end_seconds']:.2f} s "
            f"of {details['decoded_duration_seconds']:.2f} s.  \\n"
            f"[Source]({row.source_url}) · [{row.license}]({row.license_url}) · {row.creator}"
        ))
        display(Audio(waveform, rate=SAMPLE_RATE, normalize=False))

def search_audio_with_text(query, top_k=5):
    inputs = clap_processor(text=[query], return_tensors="pt", padding=True).to(DEVICE)
    with torch.inference_mode():
        features = feature_tensor(clap_model.get_text_features(**inputs))
    return ranking(manifest, audio_embeddings, features.cpu().float().numpy()[0], top_k)

AUDIO_QUERIES = [
    "the sound of children playing in a playground",
    "the sound of a squeaky playground swing",
    "the sound of birds and wind in a public park",
]
audio_text_results = []
for query in AUDIO_QUERIES:
    results = search_audio_with_text(query)
    results["query"] = query
    audio_text_results.append(results)
    display_audio_results(results, query)

pd.concat(audio_text_results, ignore_index=True).to_csv(OUTPUTS_DIR / "text_search.csv", index=False)
'''),
md('''
## 5. Find acoustically similar recordings

For a fixed example from each collection group, retrieve five other recordings. A nearby result may share background activity, texture or rhythm even when its title and original group differ. The query recording is excluded from its own neighbour list.
'''),
code('''
audio_neighbor_results = []
# Merge added timing columns, so look up the fixed examples by filename.
for filename in example_rows.filename:
    index = manifest.index[manifest.filename == filename][0]
    example = manifest.loc[index]
    display_audio_results(manifest.loc[[index]], f"Query: {filename}")
    neighbors = ranking(manifest, audio_embeddings, audio_embeddings[index], 5, exclude_index=index)
    neighbors["query_sound_id"] = example["sound_id"]
    audio_neighbor_results.append(neighbors)
    display_audio_results(neighbors, f"Nearest recordings to {filename}")

pd.concat(audio_neighbor_results, ignore_index=True).to_csv(OUTPUTS_DIR / "nearest_audio.csv", index=False)
write_json(OUTPUTS_DIR / "nearest_audio.json", {
    str(key): rows.sound_id.astype(int).tolist()
    for key, rows in pd.concat(audio_neighbor_results).groupby("query_sound_id", sort=False)
})
'''),
md('''
## 6. See the soundscape with PCA

This is the same projection method as the teacher's CLIP example, applied to CLAP audio features. Colours show original collection groups, not new classifications. Overlap is plausible because several kinds of sound can occur in one recording.
'''),
code('''
manifest = plot_projection(manifest, audio_embeddings, "group", "clap", OUTPUTS_DIR)
manifest.to_csv(OUTPUTS_DIR / "audio_features.csv", index=False)
del clap_model
gc.collect()
if DEVICE == "cuda":
    torch.cuda.empty_cache()
'''),
md('''
## 7. Observations and limitations

These tables summarize model rankings against source-metadata groups; they do not establish what a listener hears. Review players alongside source descriptions before making stronger claims. No recording is marked as listening-reviewed merely because it was decoded or processed by CLAP.
'''),
code('''
display(pd.concat(audio_text_results).groupby(["query", "group"]).size().unstack(fill_value=0))
neighbor_summary = []
for rows in audio_neighbor_results:
    query_id = rows.query_sound_id.iloc[0]
    original_group = manifest.set_index("sound_id").loc[query_id, "group"]
    neighbor_summary.append({"query_sound_id": query_id, "collection_group": original_group,
                             "same_group_in_top_5": int((rows.group == original_group).sum())})
display(pd.DataFrame(neighbor_summary))
variance = json.loads((OUTPUTS_DIR / "pca.json").read_text())["explained_variance_ratio"]
display(Markdown(f"The two PCA axes retain **{sum(variance):.1%}** of feature variance. "
                 "They provide an approximate overview, not proof of separate sound categories."))

write_json(OUTPUTS_DIR / "model_manifest.json", {
    "clap": audio_config, "count": len(manifest),
    "versions": {name: package_metadata.version(name) for name in
                 ["torch", "transformers", "numpy", "pandas", "scipy", "soundfile", "scikit-learn"]},
    "teacher_reference": "Workshop 2 retrieval and PCA structure; CLAP replaces CLIP for audio",
    "sample_scope": "one fixed middle segment of at most 10 seconds per recording",
    "listening_review": "not performed by automated analysis",
    "cache_reused": audio_cache_reused,
})
print("Analysis outputs:", OUTPUTS_DIR)
'''),
md('''
<!-- REVIEW_NOTES -->
**Interpretation notes will be completed from the generated outputs.**

CLAP and CLIP use separate feature spaces. Their vectors and similarity scores are not compared directly. Images and sounds are thematically connected, not recordings of the same locations. No emotional labels such as "happy" or "frightening" are inferred automatically.
'''),
]


def main():
    backup_dir = ROOT / "_processing/backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for filename, cells in [("image_analysis.ipynb", IMAGE_CELLS), ("audio_analysis.ipynb", AUDIO_CELLS)]:
        target = ROOT / filename
        backup = backup_dir / (filename + ".before_analysis")
        if target.exists() and not backup.exists():
            shutil.copy2(target, backup)
        notebook = nbf.v4.new_notebook(cells=cells)
        observations = ROOT / "outputs" / ("images" if filename.startswith("image") else "audio") / "observations.md"
        if observations.is_file():
            notebook.cells[-1] = md(observations.read_text(encoding="utf-8"))
        notebook.metadata["kernelspec"] = {
            "name": "playground-project", "display_name": "Playground Project (Python 3.12)", "language": "python",
        }
        notebook.metadata["language_info"] = {"name": "python", "version": "3.12.10"}
        notebook.metadata["workshop_reference"] = "Workshop 2_APIs_CLIP_YOLO_SAM.ipynb"
        nbf.validate(notebook)
        for index, cell in enumerate(notebook.cells):
            if cell.cell_type == "code":
                compile(cell.source, f"{filename}:cell{index}", "exec")
        nbf.write(notebook, target)
        print("Created", target.name, "with", len(cells), "cells")


if __name__ == "__main__":
    main()
