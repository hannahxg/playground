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

## Blender

Open Blender and start the MCP add-on server on loopback port 9876. The web server uses the existing Blender MCP executable in the sibling `blender_codex` environment by default. Set `PLAYGROUND_BLENDER_MCP` to its executable path before starting the web server if your installation is elsewhere.

**Send to Blender** updates a dedicated **Playground Arrangement** scene. For image tracks, the collection contains editable textured planes and a series of offsets based on the selected steps. Sound-only tracks appear as named markers. Switch the viewport to Material Preview to see the textures. Repeated sends replace the generated collection. The browser remains the audio instrument.

## Material and retrieval

The library exposes all 500 source images and 300 recordings. The 16 forest fragments are hand-shaped crops from distinct photos. Each has an editable preset sample range and a source-type or associative pairing in `curate.py`. A source-type match describes the kind of object, since photos and recordings come from different sources. Credits and license links are available in the library. Audio files are Freesound previews.

CLIP and CLAP use the project’s existing normalized media indexes. Equipment filters use source metadata to suggest facility types and sound gestures. Unclear cases remain unknown. Preset windows were selected from source descriptions and checked for decoding and signal; those checks do not establish listening review. See [retrieval notes](retrieval-notes.md) for the comparison and its limitations.

To regenerate the local retrieval comparison and full media decode audit:

```powershell
.\.venv\Scripts\python.exe instrument\evaluate.py
.\.venv\Scripts\python.exe instrument\audit_media.py
```

Reports and generated PNGs are written under `instrument/_processing/`.

