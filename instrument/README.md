# Playground

A local instrument built from field recordings and fragments of playground photographs. The clearing is a place to collect sounds. The arrangement turns them into rhythms and loops.

## Run locally

From the project directory on Windows, use the existing Python environment and cached analysis models.

```powershell
npm.cmd ci --prefix instrument
.\.venv\Scripts\python.exe -m pip install -r instrument\requirements.txt
.\.venv\Scripts\python.exe instrument\install_live.py
.\.venv\Scripts\python.exe instrument\server.py
```

Open **http://127.0.0.1:8766** in desktop Chrome. Use `--port 8768` to select a different port. If the analysis models are missing, follow the [analysis setup](../analysis/README.md). Model weights and media stay local during use. The first search can take longer while the model loads.

Use Ableton Live 12.0.5 or later. After installing the Control Surface, restart Live and select **PlaygroundLive** in an unused row under **Settings > Tempo & MIDI > Control Surface**. Leave its MIDI input and output set to None. Existing AbletonMCP can remain enabled. Keep Live open with its audio output configured. Use a dedicated Live Set for Playground: the instrument controls the shared tempo and 4/4 meter, and only manages its own named audio tracks. Save this Set in Live to preserve its editable clips between sessions.

Click a fragment to listen, drag empty space to orbit, and scroll to move closer. Drag a fragment onto the arrangement or use **Add to Arrangement**. Each addition automatically joins a rhythmic collage at the next bar, with up to eight voices. Equipment receives a short transient-based trim and a complementary 16-step pattern. People and environmental recordings begin as sustained layers. This is a rule-based arrangement of the original recordings.

Suggestions remain editable. Drag either waveform handle, select **Step** or **Loop**, change the pattern, level or mute state, or choose **Variation** to rotate the pattern. Changes are prepared in the background and switch together at a bar boundary. Tempo changes regenerate the four-bar loops without pitch shifting. Listen is a separate browser preview and does not alter the ensemble or visuals. Stop silences the ensemble; Play resumes it. The local draft survives a page refresh; restarting the service restores it stopped. Retry prepares the latest draft after a connection or rendering failure.

## Arrangement and Live MCP

The Python service suggests sample windows, renders four-bar 48 kHz WAV clips, and acts as an MCP client of `live_mcp.py`. That MCP server calls the dedicated `PlaygroundLive` Control Surface over loopback port 9878. The existing generic AbletonMCP bridge is left unchanged. Live is the sole ensemble audio engine and playback clock. The browser only decodes waveforms and plays previews. Multiple voices can use the same source with independent settings.

Draft settings and content-addressed rendered clips live in `instrument/_processing/arrangement/`. Valid rendered versions are reused. A new version is prepared in a non-playing clip slot before replacing the current one. Rapid edits supersede older preparation jobs; a failed edit leaves the previous playing version in place. At most eight named Playground tracks are managed per draft owner. Four reusable clip slots per track prevent unbounded accumulation in Live. Do not rename managed tracks or clips while connected.

The default is 100 BPM, 4/4, with four-bar cycles. Rendering includes small boundary fades and restrained peak normalization. A Loop repeats the selection with short overlaps; it is not stretched into an inferred musical phrase. Transient suggestions use signal energy and can be adjusted manually. Source provenance remains in the library. Refreshing or closing the browser leaves Live playing until Stop is used. The service reconnects automatically and reports when Retry is needed.

## Live TouchDesigner forest

Open the saved Playground Particles project in TouchDesigner 2025.33230 and keep its timeline playing. The forest view automatically displays rendered frames as they arrive. The browser view acts as a fallback while TouchDesigner is closed.

The service reads actual playing clip positions and applied settings from Live. It combines these with the browser camera and shares Step hits and Loop levels with TouchDesigner. Pending edits and previews do not animate the forest. Each equipment silhouette is made of up to 12,000 colored particles sampled from its mask. Rounded depth profiles give rails and seats thickness, and a soft blur is mixed with the sharp render. A Step hit spreads its particles in three dimensions and they regroup over 0.9 seconds. A Loop moves its silhouette while the sound plays. The local demo returns 1,280-pixel-wide JPEG frames at up to about ten updates per second.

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

## Validation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s instrument/tests -v
node instrument/tests/check_interface.mjs http://127.0.0.1:8766
```

The Python checks cover four-bar rendering, source-hash invalidation, corrupt-cache repair, independent voices, draft recovery, superseded changes and failed preparation. The Chrome integration check requires the local service, Live with PlaygroundLive enabled, and the TouchDesigner forest. It temporarily replaces the local draft, exercises actual playback and editing, then restores the previous draft. Run it in the dedicated Playground Live Set. Its report and screenshot are saved under `_processing/live-check/`.

The Control Surface uses Live's quantized clip launch for bar transitions. Mixer and tempo updates are applied by its main-thread callback at the boundary; their control-rate timing and the approximately ten-frame-per-second forest are not sample-accurate. See the [Live ClipSlot API](https://docs.cycling74.com/apiref/lom/clipslot/) for launch quantization.

