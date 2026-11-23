# Playground

A local instrument for playing and assembling playground memories from field recordings and photographic point clouds.

## Open the instrument

From the project directory on Windows:

```powershell
npm.cmd ci --prefix instrument
.\.venv\Scripts\python.exe -m pip install -r instrument\requirements.txt
.\.venv\Scripts\python.exe instrument\install_live.py
.\.venv\Scripts\python.exe instrument\server.py --port 8773
```

Open **http://127.0.0.1:8773** in desktop Chrome. Keep TouchDesigner and Ableton Live open for the live particle view and ensemble playback. Model weights and media stay local. The first semantic search can take longer while its model loads; see the [analysis setup](../analysis/README.md).

After installing or updating PlaygroundLive, save your current Live Set and restart Live once. Choose **PlaygroundLive** in an unused row under **Settings > Tempo & MIDI > Control Surface**, leaving MIDI input and output as None. Existing AbletonMCP can remain enabled. Use a dedicated Playground Live Set: the interface controls its shared tempo and meter while managing only its own named audio tracks. Save the Set to keep editable clips between sessions.

## Explore, edit, perform

| State | Visual space | Sound and interaction |
| --- | --- | --- |
| Explore | An 80-second camera tour between 150 photographic facilities | Hover to inspect without sound. Click to listen and keep its identity card visible. Drag a facility into the arrangement to create a voice. Auditioning leaves the arrangement unchanged. |
| Edit | One enlarged facility, with a faint complete reference and a clear retained slice | Drag a trim handle, enter sample times or use arrow keys. Starting an edit stops the ensemble. Release a handle or leave the trim controls to return to the forest. |
| Perform | The audible facility slices intersect in one spatial assembly | Press Play explicitly. Step rhythms and Loop layers run together in Live. Stop returns to the forest. |

Choose up to **ten independent voices**. The forest reaches the top and both sides of the viewport, with the arrangement below. The right-hand library starts collapsed; its three-line button opens a drawer and resizes the working space. The arrangement and library scroll independently. Controls use filled pills and circles; panels have soft corners. Forest controls and facility cards use translucent fills, while the lower workspace and library use opaque fills.

Hovering over a facility holds the camera and shows an anchored identity card with the original photograph, a cleaned source title, associated recording information and credits. Hover never starts audio. Clicking the facility only auditions its sound and pins the card: it does not add a panel, scroll or create a voice below. Dragging the facility into the arrangement creates a track with its waveform and trim controls. Dropping elsewhere or cancelling a drag leaves the draft unchanged. The card follows the facility's projected position, stays within the viewport and hides outside Explore. Source titles supply location or date only when present; image and sound associations do not imply that both were recorded at the same place.

The closed tour follows a nearly level route through the inner grove. Its clearances are prepared once from the facility bounds; a cached curve provides constant-speed travel without runtime pathfinding, video storage or new models. The camera stays upright. Drag empty space to look around; scroll to lean slightly forward or back. Interaction pauses travel for five seconds, and auditioning pauses it until five seconds after the sample ends. Pause tour keeps the viewpoint still; Resume tour continues the route. Reduced-motion preferences start the tour paused. Editing and performance retain their focused views; returning to Explore continues from the previous point. The browser and TD receive the same camera position and look target.

Dragging a waveform boundary maps the selected portion of the **full original recording** to the occupied local X extent of the facility. A 25–75% sample retains its middle half. This is a spatial translation of time, not recognition of which physical part produced a sound. During editing, the complete facility remains as a 12% opacity reference; the camera frames that complete shape and does not chase the shrinking slice. Very short samples can retain tiny fragments, or no points in a gap. The reference never enters the performance collage.

Mouse release, pointer cancellation and window focus loss end a drag. Numeric or keyboard editing ends when focus leaves the trim controls, or with Enter/Escape; the last valid values are retained. Editing during performance stops the music and switches to the single facility. Leaving Edit returns to Explore; it does not restart music. Use each track's Listen button to audition its current trim on the independent browser preview channel.

Repeated additions of a facility produce independent tracks, cuts and spatial poses. Muted or zero-level voices do not contribute to the performance collage. Audio-only library tracks remain usable without inventing a visual source. A pending edit is temporary and is not saved as a persistent scene mode.

## Automatic rhythms and Live MCP

Equipment receives short transient-based sample suggestions and original 16-step patterns inspired by tech house, electro and breakbeat phrasing. People and environment begin as sustained Loop layers. Suggestions remain editable. The first audible rhythmic role establishes hits on **1, 5, 9, 13**, followed by backbeat, offbeat and syncopated answers. Loop layers do not consume rhythm roles. Variation preserves the role's important accents instead of rewriting other voices.

The Python service renders four-bar 48 kHz WAVs and uses `live_mcp.py` as its MCP client/server bridge to the dedicated PlaygroundLive Control Surface on loopback port 9878. Live is the ensemble audio engine and clock; the browser decodes waveforms and plays previews. Clips share 4/4 meter, with a default 100 BPM. A Loop repeats the selection with short overlaps rather than inferring or time-stretching a musical phrase.

Stopped edits are rendered in the background even when Live is offline. Selecting or editing never launches a clip. Play reuses matching content-addressed clips already present in Live and imports changed or missing versions. Changes made with the manual rhythm/level controls during performance join at a bar boundary. A crop edit instead stops the performance immediately. Stop takes priority over unfinished preparation and does not wait for background rendering. Saving another stopped edit does not send a redundant Stop command.

Drafts and rendered versions live under `instrument/_processing/arrangement/`. Each voice uses up to four reusable Live clip slots. Rapid edits supersede older preparation; failures retain the last valid version. Do not rename managed tracks or clips. A normal service restart restores the draft stopped; `--resume` is available for deliberate service reloads. Loading the interface reflects an already-running Live ensemble but never starts a stopped draft.

The control-rate bridge and approximately ten-frame-per-second visual stream are not sample-accurate. For Live launch quantization, see the [ClipSlot API](https://docs.cycling74.com/apiref/lom/clipslot/). Groove design references include Ableton's [backbeats](https://learningmusic.ableton.com/make-beats/backbeats.html) and [drum programming](https://www.ableton.com/en/blog/get-swing-drum-programming-tips/).

## Particle forest and material

The full library contains **500 images and 300 recordings**. The forest contains **150 different photographs paired with 150 different recordings**. Sixteen masks are hand traced; the remaining masks come from equipment segmentation followed by contact-sheet review. See `forest_assets/expansion_review.json` for the expansion's model and review record. Audio associations use source metadata and are not all individually listening-reviewed. A source-type match refers to an object category; the recordings and photographs do not necessarily come from the same place. Credits and license links remain in the library. The recordings are Freesound MP3 previews.

Each complete source contains up to 36,000 fine particles on coherent front and back shells. Edge-aware sampling preserves narrow rails and silhouette detail. Browsing uses 6,000/12,000/36,000-point distance tiers under a 2M visible-point budget. Distance-dependent particle sizing maintains silhouette coverage in the reduced-density forest. The focused editor and performance keep the smaller particle size and full source precision; low-detail display never changes the crop calculation. Static channel data is reused; the browser avoids rendering an obscured duplicate scene while TD frames are available. The palette is neutral, with 1.8% soft diffusion. These are depth-enhanced photographs, not complete reconstructed 3D models.

Open `Playground-Performance.toe` in TouchDesigner 2025.33230 and keep the timeline playing. Disable **Preferences > General > Stop Playing when Minimized** so switching to Chrome does not pause rendering. The browser displays TD's 1,280-pixel-wide frame stream and falls back to its local renderer when TD is unavailable. Both renderers share scene modes, crop ranges and spatial transforms.

The original facility IDs and draft voice IDs remain stable. Source masks, point clouds and preview images use generation signatures and are reused on later startups. Run `curate.py` to prepare the cached sources. Run `td_update.py` in TD's Python textport, with its absolute path supplied as `__file__`, to synchronize source nodes, ten assembly voices and the edit reference while preserving the MCP network. `td_forest.py` builds a fresh editable scene. Save the updated TD project after synchronization.

For new candidate masks, `expand_forest.py` accepts `--weights` and `--text-weights` pointing at your existing YOLOE and MobileCLIP checkpoints. It produces review sheets and candidate masks locally; it does not automatically publish or add unreviewed candidates. CLIP/CLAP retrieval continues to use the existing normalized analysis indexes; see [retrieval notes](retrieval-notes.md).

## Checks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s instrument/tests -v
node instrument/tests/check_workflow.mjs http://127.0.0.1:8773
node instrument/tests/check_tour.mjs http://127.0.0.1:8773
node instrument/tests/check_layout.mjs http://127.0.0.1:8773
```

The focused browser check requires TD and Live with the ten-voice PlaygroundLive script enabled. It temporarily adds voices around the existing draft, verifies manual playback, single-object editing and restoration, checks real ten-track playback, then samples 30 seconds of the full forest stream. Original voice IDs, slots, settings and playback intent are restored afterwards. Use the dedicated Playground Set. Reports and screenshots go to `_processing/workflow-check/`. The older interface and slice-check entry points invoke this same check.

The shorter tour check validates the closed route, smooth seam, camera travel and target forwarding, pause/resume, audition hold, editing transitions and reduced-motion behavior. It keeps the draft unchanged and writes its report to `_processing/tour-check/`.

The layout check verifies the full-width forest, resizing library drawer, borderless controls, anchored hover card, silent hover, audition without changes below, drag-to-add, cancelled drops and narrow layout. It briefly pauses playback, removes its temporary track, restores the existing draft and playback intent, and writes screenshots to `_processing/layout-check/`. Keep at least one voice slot free for this check.
