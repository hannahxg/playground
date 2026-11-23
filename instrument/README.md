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

Suggestions remain editable. Drag either waveform handle, select **Step** or **Loop**, change the pattern, level or mute state, or choose **Variation** in Step mode to generate another pattern with the same musical role. Changes are prepared in the background and switch together at a bar boundary. Tempo changes regenerate the four-bar loops without pitch shifting. Listen is a separate browser preview: its matching facility responds gently without changing the arrangement. Stop silences the ensemble; Play resumes it. The local draft survives a page refresh; restarting the service restores it stopped. Retry prepares the latest draft after a connection or rendering failure.

## Groove guidelines

Automatic rhythmic suggestions build a danceable foundation before adding syncopated layers. The patterns are original arrangements inspired by tech house, electro and breakbeat phrasing. Their sources remain playground recordings; these musical roles do not classify a recording as a kick, snare or hi-hat.

| Priority | Musical role | Default hits on the 16-step grid |
| --- | --- | --- |
| 1 | Four-on-the-floor foundation | 1, 5, 9, 13 |
| 2 | Backbeat response | 5, 13 |
| 3 | Offbeat response | 3, 7, 11, 15 |
| 4 | House-inspired percussion | 4, 8, 11, 16 |
| 5 | Electro-inspired answer | 1, 7, 11, 15 |
| 6 | Broken-beat percussion | 1, 4, 7, 11, 15 |

Loop layers do not consume a rhythm role. Muted, zero-level and empty Step voices do not count as audible anchors. A new Step voice fills a missing foundation, backbeat or offbeat before adding another syncopated layer. Existing patterns are never rewritten by an addition. Removing or editing an anchor leaves that decision intact; a later addition can fill the gap. Rapid additions are planned in sequence to avoid several voices choosing the same role simultaneously.

Variation preserves the quarter-note hits of a foundation and the essential accents of backbeat and offbeat voices, while adding alternative pickups. Secondary layers use lower suggested levels, and new sample windows are kept shorter than their rhythmic spacing to reduce smearing. Timing remains on the sixteenth-note grid; this version derives its groove from placement, space and layering rather than a global swing control. Manual edits remain available throughout.

For the rhythmic principles, see Ableton's [backbeats](https://learningmusic.ableton.com/make-beats/backbeats.html) and [drum programming](https://www.ableton.com/en/blog/get-swing-drum-programming-tips/) resources. These references inform the design rather than supplying copied song patterns.

## Arrangement and Live MCP

The Python service suggests sample windows, renders four-bar 48 kHz WAV clips, and acts as an MCP client of `live_mcp.py`. That MCP server calls the dedicated `PlaygroundLive` Control Surface over loopback port 9878. The existing generic AbletonMCP bridge is left unchanged. Live is the sole ensemble audio engine and playback clock. The browser only decodes waveforms and plays previews. Multiple voices can use the same source with independent settings.

Draft settings and content-addressed rendered clips live in `instrument/_processing/arrangement/`. Valid rendered versions are reused. A new version is prepared in a non-playing clip slot before replacing the current one. Rapid edits supersede older preparation jobs; a failed edit leaves the previous playing version in place. At most eight named Playground tracks are managed per draft owner. Four reusable clip slots per track prevent unbounded accumulation in Live. Do not rename managed tracks or clips while connected.

Play reuses matching content-addressed clips already present in Live instead of preparing every voice again. Only changed or missing clips need preparation. Status is polled for the ensemble rather than after every individual import. Stop takes priority over unfinished preparation and publishes Live's stop acknowledgement before waiting for the next status poll. New content may still take time to render and import; changes during playback remain quantized to a bar boundary.

The default is 100 BPM, 4/4, with four-bar cycles. Rendering includes small boundary fades and restrained peak normalization. A Loop repeats the selection with short overlaps; it is not stretched into an inferred musical phrase. Transient suggestions use signal energy and can be adjusted manually. Source provenance remains in the library. Refreshing or closing the browser leaves Live playing until Stop is used. The service reconnects automatically and reports when Retry is needed.

Normal service restarts restore the draft stopped. For a deliberate reload while performing, start the service with `--resume` to retain the saved playback intent and reuse the currently playing clips.

## Live TouchDesigner forest

Open `Playground-Performance.toe` in TouchDesigner 2025.33230 and keep its timeline playing. Disable **Preferences > General > Stop Playing when Minimized** and save the preference so switching to Chrome does not pause rendering. The forest view automatically displays rendered frames as they arrive. The browser view acts as a fallback while TouchDesigner is closed.

The service reads actual playing clip positions and applied settings from Live. It combines these with the browser camera and shares Step hits, Loop levels and browser preview activity with TouchDesigner. While browsing, all 50 facilities remain available. Preview motion begins when the browser sound starts and ends with it.

Dragging either sample boundary also cuts the matching facility from left to right along its local X axis. The full original recording maps to the entire occupied point-cloud width: selecting 25–75% of the waveform keeps the middle half of the facility. This is a spatial translation of time, not recognition of which physical part made the sound. The retained points stay at their original size; short samples may leave a very small fragment, or no points where a slice passes through a gap. The interface shows the selected source percentages. Selecting another forest object clears the editing preview.

During ensemble playback, each audible track contributes its own cropped fragment to one central three-dimensional assembly. Nearby attachment positions and different rotations make the fragments intersect across depth rather than line up on a flat stage. Repeated uses of a facility have independent cuts and motion. Pure sound tracks remain audible without inventing a facility. The assembly turns slowly and can also be orbited with the mouse. Changes follow the applied clip settings at Live's bar boundary, so a pending trim does not replace the currently audible slice early. Muted voices disappear after the change is applied. Stop restores the complete forest. Browser point-cloud geometry and TD share crop bounds, centers and transformation matrices.

Each silhouette uses up to 36,000 source particles sampled from the masked photograph. Up to a third of the available pixel budget is reserved for edges and narrow rails, with the remaining samples filling surfaces. Each sampled pixel contributes a front and back point on coherent rounded shells. Particle primitives are 40% smaller along each axis, and previews and performance use these source points without displaced duplicate specks. Restrained color variation preserves the photographic texture. Seven eighths of the structure stays stable while a small outer layer disperses. A shallow ripple and restrained motion reveal the sound without dissolving the object. The background is neutral, the green fog overlay is removed, and only 1.8% soft diffusion is mixed with the sharp render. Static geometry reuses its existing channel data instead of recalculating all particle positions on each update. The local demo returns 1,280-pixel-wide JPEG frames at up to about ten updates per second. Fine detail is easier to see when moving closer; these remain depth-enhanced photographic silhouettes rather than reconstructed, complete 3D models.

To rebuild the editable network, start the web server to generate the source textures. Run `td_forest.py` inside TouchDesigner with its absolute path set as `__file__`. The builder embeds `td_driver.py` in an Execute DAT and creates the `/playground_forest` network.

For an existing particle scene, run `td_update.py` in TD's Python textport to update the driver and add a reusable pool of eight assembly geometries without rebuilding the source forest. The updated scene is saved as `Playground-Performance.toe` or its next numbered version. A fresh `td_forest.py` build includes the same assembly pool.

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
node instrument/tests/check_slices.mjs http://127.0.0.1:8766
```

The Python checks cover four-bar rendering, source-hash invalidation, corrupt-cache repair, independent voices, draft recovery, superseded changes and failed preparation. The Chrome integration check requires the local service, Live with PlaygroundLive enabled, and the TouchDesigner forest. It temporarily replaces the local draft, exercises actual playback and editing, then restores the previous draft. Run it in the dedicated Playground Live Set. Its report and screenshot are saved under `_processing/live-check/`.

The focused slice check edits one existing waveform, checks its full-source spatial range, plays the actual ensemble, checks TD and browser geometry, and restores the previous settings and playback intent. It requires an existing arrangement with at least one facility. Its screenshots and report are saved under `_processing/slice-check/`.

The Control Surface uses Live's quantized clip launch for bar transitions. Mixer and tempo updates are applied by its main-thread callback at the boundary; their control-rate timing and the approximately ten-frame-per-second forest are not sample-accurate. See the [Live ClipSlot API](https://docs.cycling74.com/apiref/lom/clipslot/) for launch quantization.

