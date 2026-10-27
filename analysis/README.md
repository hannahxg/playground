# Playground: spaces and soundscapes

**Question:** What does a playground look like, and what activities, equipment and surroundings make up its soundscape?

| Notebook | Input and method | Main results |
| --- | --- | --- |
| [Image analysis](image_analysis.ipynb) | 500 images; CLIP features, three text queries, image neighbours, PCA; YOLOE on five fixed examples | Ranked image grids, a distribution plot and detection overlays |
| [Audio analysis](audio_analysis.ipynb) | 300 Freesound MP3 previews; CLAP on one middle segment of up to 10 seconds each | Text-to-audio search, playable neighbours and a distribution plot |

The notebooks reuse the CLIP, normalized similarity search, PCA and YOLOE patterns from the teacher's `Workshop 2_APIs_CLIP_YOLO_SAM.ipynb`. The teacher's notebook is kept separately, not redistributed here. CLAP replaces CLIP for the audio input, following the [CLAP model card](https://huggingface.co/laion/clap-htsat-unfused) and [Transformers documentation](https://huggingface.co/docs/transformers/model_doc/clap). No models are trained.

## Run or inspect

Open either notebook and select **Playground Project (Python 3.12)**. Saved outputs can be viewed without rerunning the models. Use **Run All** for a complete rerun; the existing collection notebooks and API key are not needed.

From `playground_project`, install into its isolated environment if necessary:

```powershell
.\.venv\Scripts\python.exe -m pip install -r analysis\requirements.txt
.\.venv\Scripts\python.exe analysis\_processing\download_clap.py --include-clip
.\.venv\Scripts\python.exe -u analysis\_processing\run_notebooks.py
.\.venv\Scripts\python.exe analysis\_processing\check_analysis.py --deliverables
```

The runner provides a project-local kernel specification inside `.venv/share/jupyter/kernels/`. Start Jupyter using this project's interpreter if the kernel does not appear in an older server. Model inference runs locally; collection files and API credentials are not sent to a model service.

## Files and reproducibility

- `outputs/images/`: normalized CLIP features with ordered filenames and a cache manifest; enriched metadata; text-search and nearest-image CSVs; PCA PNG/JSON; five YOLOE overlays, masks and detection records; model manifest and observations.
- `outputs/audio/`: normalized CLAP features with ordered sound IDs and a cache manifest; segment start/end times and enriched metadata; ranked retrieval CSVs; selected WAV snippets; PCA PNG/JSON; model manifest and observations.
- `_processing/`: helper scripts, model cache, notebook backups, runtime files and validation reports. `reports/acceptance.json` records final checks.

The notebooks import the existing `project_paths.py`. Media paths in exported CSVs are relative to `playground_project`; overlay paths are relative to the image output directory. Input hashes are checked against collection metadata. Feature caches include model-weight hashes, ordered IDs, input hashes, library versions and audio sampling settings. A changed query reuses media features; changed media or settings invalidate the corresponding cache. Invalid inputs stop with a named error instead of being omitted.

Original license fields are preserved. Twenty-five Wikimedia public-domain records have no separate license URL; the added `license_reference_url` points to the source page documenting their status, with `license_reference_type` explaining this fallback. This does not assign a Creative Commons license to those photographs.

CLIP and YOLOE weights are reused from `../w2_class/` when available locally. In a fresh clone, CLIP and CLAP download into `_processing/model_cache/`; YOLOE and its text encoder download into that same ignored cache when their cell is run. The class folder is not required. Models are loaded sequentially and use small batches on CPU. The class environment and raw media are unchanged.

## Interpretation limits

Collection groups are reference metadata, not ground truth. Similarity is a relative ranking, not a probability or accuracy score. PCA retains only part of the feature variation. YOLOE covers five examples and does not estimate object counts across all 500 images.

Audio uses the downloaded high-quality **MP3 previews**, not original Freesound master files. Resampling to 48 kHz satisfies CLAP's input requirement; it does not restore missing source detail. A middle segment can omit events elsewhere in a recording. Short segments are padded internally by CLAP. Decoding and model processing do not constitute a listening review; original listening status is retained, and no automated emotional labels are assigned.

Four source previews (24056, 24057, 24058 and 61503) produce recoverable decoder warnings but yield finite, non-silent centre segments. Their rows are explicitly flagged in `audio_segments.csv` and `audio_features.csv`; see `_processing/reports/audio_decoder_audit.json`. They remain available for inspection and are not described as warning-free audio.

The images describe equipment, layout and visual context. The recordings add activities, mechanical textures and environmental context. This thematic relationship supports a shared playground narrative, while the two datasets come from different locations. CLIP and CLAP are analysed separately: their vectors and scores are not compared directly.

## Findings to inspect

See [image observations](outputs/images/observations.md) and [audio observations](outputs/audio/observations.md). The image examples include a swing seat mislabelled as a bench by YOLOE. Audio text retrieval follows the intended themes when compared with source metadata, while the neighbour lists and PCA show overlap between groups. These observations support a critical discussion of the tools rather than a claim that their labels are always correct.
