# Playground: spaces and soundscapes

A project exploring what playgrounds look like and what they sound like. The repository contains two scraped datasets, collection notebooks and model analysis. Images and recordings are connected by theme, not matched to the same locations.

**Author:** [hannahxg](https://github.com/hannahxg)

## Where to start

| Task | Notebook |
| --- | --- |
| Collect or inspect images | [collect_images.ipynb](image_dataset/collect_images.ipynb) |
| Collect audio | [collect_audio.ipynb](audio_dataset/collect_audio.ipynb) |
| Analyse images with CLIP and YOLOE | [image_analysis.ipynb](analysis/image_analysis.ipynb) |
| Analyse audio with CLAP | [audio_analysis.ipynb](analysis/audio_analysis.ipynb) |

The image dataset contains 500 photographs. The audio dataset contains 300 validated Freesound MP3 previews, with source, license and attribution records. The collection notebook implements candidate searches, downloads, deduplication, decoding checks and a listening gallery. The analysis notebooks apply CLIP to all images, YOLOE to five image examples, and CLAP to one middle segment of up to 10 seconds from every recording. See [analysis instructions and limitations](analysis/README.md).

## File organization

- `image_dataset/`: image collection code, images, metadata, gallery and processing history.
- `audio_dataset/`: audio collection code, recordings, metadata and listening gallery.
- `_processing/` inside each dataset: caches, logs, previews, backups and validation reports.
- `analysis/`: notebooks that read the existing datasets.
- `analysis/outputs/images/` and `analysis/outputs/audio/`: analysis results.
- `project_paths.py`: the shared path configuration, resolved from its own location.

The repository includes all **500 photographs** and **300 MP3 previews**, their metadata and attribution, and the saved analysis results. Python environments, downloaded model weights, checkpoints, credentials, temporary files and historical processing archives stay local.

## Set up a fresh clone

Use Python 3.12. From the repository root on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe analysis\_processing\download_clap.py --include-clip
.\.venv\Scripts\python.exe -u analysis\_processing\run_notebooks.py
.\.venv\Scripts\python.exe -m notebook
```

Choose **Playground Project (Python 3.12)** in Jupyter after the runner creates its local kernel. Saved notebook outputs can be inspected without rerunning inference. The analysis downloads missing public model weights into an ignored local cache; no external reference files or Freesound key are required for analysis. Repeating online audio collection requires your own Freesound API key through hidden input or `FREESOUND_API_KEY`.

GitHub displays notebooks as static previews; embedded audio players and the HTML galleries are best opened locally in Jupyter or a browser after cloning. The overview below also links directly to exported figures and written findings.

## Results overview

| Result | Images | Audio |
| --- | --- | --- |
| Feature coverage | 500 CLIP vectors | 300 CLAP vectors |
| Text queries | Swings, children playing, empty playgrounds | Children playing, squeaky swings, birds and wind |
| Similarity examples | Five fixed images, five neighbours each | Three fixed recordings, five neighbours each |
| PCA figure | [Image distribution](analysis/outputs/images/pca.png) | [Sound distribution](analysis/outputs/audio/pca.png) |
| Written findings | [Image observations](analysis/outputs/images/observations.md) | [Audio observations](analysis/outputs/audio/observations.md) |

YOLOE is demonstrated on five images. Its errors, including a swing seat labelled as a bench, are discussed rather than treated as correct annotations. Audio analysis uses one fixed middle segment of up to 10 seconds per recording. Four source previews have recoverable decoder warnings and are marked for listening inspection. Automated checks are separate from human listening review.

![CLIP image features projected with PCA](analysis/outputs/images/pca.png)

![CLAP audio features projected with PCA](analysis/outputs/audio/pca.png)

## Sources and attribution

Photographs come from Wikimedia Commons; recordings are Freesound high-quality MP3 previews. Each media item retains its source, creator and license in the corresponding `metadata.csv`; audio also has [attributions.txt](audio_dataset/attributions.txt). See [data attribution notes](DATA_ATTRIBUTION.md). Collection groups are metadata-based references, not ground-truth model labels. The datasets are convenience samples and do not represent all playgrounds or soundscapes.

Open this project folder when working. Notebook initialization also supports the workspace, dataset and analysis folders. Analysis reads the original datasets directly. A future `video_dataset/` can be added through the shared path configuration.

## Environments and history

Image collection requires Selenium, Requests, Pillow, BeautifulSoup and Chrome; see `image_dataset/requirements.txt`.
Audio collection uses `.venv/Scripts/python.exe` (Playground Project, Python 3.12); see `audio_dataset/requirements.txt`. Enter the API key through the hidden notebook prompt or an environment variable; do not save it in project files.
Analysis uses the same project environment with `analysis/requirements.txt`; no Freesound key is required. Generated results are stored in `analysis/outputs/` and model caches and checks in `analysis/_processing/`.
A fresh clone uses the repository's own `.venv`.

Earlier notebook copies, checkpoints, migration scripts and historical collection logs remain in the local `_processing/` archives and are excluded from Git. Reproducible helper scripts and selected final verification reports are included. No API key is required to view the datasets and saved outputs.

## Interactive instrument

[Run Playground locally](instrument/README.md) to explore 150 photographic facilities in a TouchDesigner particle forest. Select up to ten sounds, focus on one facility while trimming, then press Play to hear the automatically suggested ensemble through Ableton Live MCP and see the retained fragments assemble in three dimensions.
