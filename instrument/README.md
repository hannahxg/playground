# Playground

A local instrument built from field recordings and fragments of playground photographs. The clearing is a place to collect sounds. The arrangement turns them into rhythms and loops.

## Run locally

From the project directory on Windows, use the existing Python environment and cached analysis models.

```powershell
npm.cmd ci --prefix instrument
.\.venv\Scripts\python.exe -m pip install -r instrument\requirements.txt
.\.venv\Scripts\python.exe instrument\server.py
```

Open **http://127.0.0.1:8766** in desktop Chrome. Use `--port 8768` to select a different port. If the analysis models are missing, follow the [analysis setup](../analysis/README.md). Model weights and media stay local during use. The first search can take longer while the model loads.

Click a fragment to listen, drag empty space to orbit, and scroll to move closer. Drag a fragment onto the arrangement or use **Add to Arrangement**. The library also lets you add a sound without a picture. Drag either vertical waveform handle to adjust the start or end of the sample. Select **Step** to sequence short gestures or **Loop** to sustain a layer. Each track has independent trim, level and mute controls.

## Live TouchDesigner forest

Open the saved Playground Particles project in TouchDesigner 2025.33230 and keep its timeline playing. The forest view automatically displays rendered frames as they arrive. The browser view acts as a fallback while TouchDesigner is closed.

The browser plays and schedules the audio. It shares the camera position, recent Step hits and active Loop levels with the TouchDesigner network. Each equipment silhouette is made of up to 12,000 colored particles sampled from a hand-traced mask. Rounded depth profiles give rails and seats thickness, and a soft blur is mixed with the sharp render. A Step hit spreads its particles in three dimensions and they regroup over 0.9 seconds. A Loop moves the corresponding silhouette while the sound plays. The local demo returns 1,280-pixel-wide JPEG frames at up to about ten updates per second.

To rebuild the editable network, start the web server to generate the source textures. Run `td_forest.py` inside TouchDesigner with its absolute path set as `__file__`. The builder embeds `td_driver.py` in an Execute DAT and creates the `/playground_forest` network.

## Material and retrieval

The library exposes all 500 source images and 300 recordings. The live forest uses 50 facilities and 50 distinct recordings. Sixteen masks were hand traced. The other 34 were selected from equipment segmentation results and are stored in forest_assets. The camera slowly orbits when idle and each facility has a small independent breathing motion. Each has an editable preset sample range and a source-type or associative pairing in `curate.py`. A source-type match describes the kind of object, since photos and recordings come from different sources. Credits and license links are available in the library. Audio files are Freesound previews.

CLIP and CLAP use the project’s existing normalized media indexes. Equipment filters use source metadata to suggest facility types and sound gestures. Unclear cases remain unknown. Preset windows were selected from source descriptions and checked for decoding and signal; those checks do not establish listening review. See [retrieval notes](retrieval-notes.md) for the comparison and its limitations.

To regenerate the local retrieval comparison and full media decode audit:

```powershell
.\.venv\Scripts\python.exe instrument\evaluate.py
.\.venv\Scripts\python.exe instrument\audit_media.py
```

Reports and generated PNGs are written under `instrument/_processing/`.

