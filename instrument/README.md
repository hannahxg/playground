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

## Visual editions

The original dark edition remains at **http://127.0.0.1:8773/**. Open **http://127.0.0.1:8773/?theme=light** for paper white, graphite controls, translucent panels and colored particles. TouchDesigner renders photographic vertex colors into a transparent core. A gentle reduction in the brightest values keeps light surfaces visible, with the same scale applied to each color channel. A fine edge derived from particle coverage separates pale silhouettes from the paper. The soft color halo and motion trails sit behind the core. The browser fallback and Camera Tag use the same highlight curve on light surfaces. The light edition remembers its arrangement-window height separately.

Both editions use the same local catalogues, audio engine and saved arrangement. Editing a voice in either edition changes that shared arrangement. Their TD networks, cameras, frame files and glow histories are independent: `/playground_forest` uses `_processing/td/`, while `/playground_light` uses `_processing/td-light/`. Light requests explicitly select that second runtime; dark requests retain their original default. The original dark material, effect scripts and saved TD project are unchanged.

The local `Playground-Light.toe` project contains both isolated networks. To install or refresh only the light network in an open Playground TD project, run `td_light.py` from the TD Textport with its absolute path:

```python
from pathlib import Path
p = 'D:/DFPI/skills_coding/playground_project/instrument/td_light.py'
exec(compile(Path(p).read_text(encoding='utf-8'), p, 'exec'), dict(globals(), __file__=p))
```

The installer verifies that the dark network's material, background parameters and DAT scripts remain unchanged. It does not save over the dark project. Save a separate TD project to retain the light network between sessions.

## Explore, edit, perform

| State | Visual space | Sound and interaction |
| --- | --- | --- |
| Explore | An 80-second camera tour between 300 photographic facilities | Hover to inspect without sound. Click to listen and keep its identity card visible. Drag a facility into the arrangement to create a voice. Auditioning leaves the arrangement unchanged. |
| Edit | One enlarged facility, with a faint complete reference and an adaptive retained region | Drag a trim handle, enter sample times or use arrow keys. Starting an edit stops the ensemble. Release or blur keeps the view open; Back to Forest returns to browsing. |
| Perform | The audible facility slices form a staggered, edge-connected spatial assembly | Press Play explicitly. Step rhythms and Loop layers run together in Live. Stop returns to the forest. |

Choose up to **ten independent voices**. The charcoal forest fills the entire viewport behind a rounded, translucent arrangement window in the lower portion of the screen. Tracks scroll inside this window, clip at its upper edge and remain behind a sticky transport row. Drag the unobtrusive upper edge up or down to resize the window. The edge also supports arrow keys (Shift for larger steps), Home for compact and End for expanded; the height preference is remembered locally. The forest remains full-screen while its optical centre follows the unobscured area above the window. Browsing, focused orbit, zoom, performance and Camera Tag use the same shifted projection in the browser and TD. Player observation thumbnails retain their original unshifted camera framing. The right-hand library starts collapsed; its three-line button opens a dark drawer and resizes both the forest and floating arrangement. All interface surfaces use neutral black, white and grey, while photographs and point clouds retain their source colors. Trim handles have one-pixel boundary lines and slim outlined grips with wider invisible drag targets. Volume uses a fine line and outlined thumb. The waveform uses separated vertical strokes, redrawn at the displayed width and screen pixel density so it stays crisp when the drawer or window changes size.

Hovering over a facility holds the camera and shows an anchored identity card with the original photograph, a cleaned source title, associated recording information and credits. Hover never starts audio. Clicking auditions the sound, pins the card and smoothly brings the camera closer, centering the complete facility while keeping all 300 facilities in the scene. The approach takes about 1.2 seconds and frames the selected object at a comfortable scale. Reduced-motion preferences skip the animated approach. Focus stays in place after the sound ends; drag empty space to orbit and use the wheel to zoom. Manual input takes over the approach without restarting its animation on every mouse event. Click empty space, press Escape or choose Return to forest to return to the previous tour position. Selecting another facility retargets the camera from its current position.

Clicking does not add a panel, scroll or create a voice below. Dragging the facility into the arrangement creates a track with its waveform and trim controls. Dropping elsewhere or cancelling a drag leaves the draft unchanged. Edit and Perform clear the browsing focus and retain their existing isolated or assembled views. The card follows the facility's projected position, stays within the viewport and hides outside Explore. Source titles supply location or date only when present; image and sound associations do not imply that both were recorded at the same place.

The closed tour follows a nearly level route through the inner grove. Its clearances include the turning facilities' depth; a cached curve provides constant-speed travel without runtime pathfinding or video storage. Each facility slowly follows the camera with an individual oblique offset, keeping its yaw within about 44 degrees of the viewer instead of exposing a thin side. The camera stays upright. Drag empty space to look around; scroll to move forward or back in the viewing direction. Shift-drag or right-drag pans the camera in any view. Wheel input supports pixel, line and page deltas; focused and arrangement zoom scale proportionally with viewing distance. Manual controls use a fast response, while automatic travel and click-to-focus remain smooth. Hovering pauses travel while inspecting a facility; leaving it or finishing a camera gesture resumes after a brief settling interval (under one second). Auditioning holds the view until the sample ends. Empty-space pointer movement does not interrupt travel, and a stationary pointer does not select passing facilities. The button shows Pause tour only during active travel; every temporary or manual pause shows Resume tour, with a tooltip explaining the hold. One click resumes immediately, overriding the earlier inspection or audition hold. A later interaction pauses travel again. Returning from a browsing focus also resumes immediately when the tour is enabled. Reduced-motion preferences start the tour paused. Editing and performance retain their focused views; returning to Explore continues from the previous point. Performance uses a restrained front-to-oblique camera sweep. The browser and TD receive the same camera position, look target and facility poses.

Waveform handles still trim the **full original recording**. The visual region now adapts to the facility's source category and reviewed point-cloud silhouette: slides use an oriented rectangle along a detected diagonal, swings use a square near a lower central seat candidate, seesaws use an uneven organic region around a central joint candidate, and roundabouts use a curved sector. Other structures receive a contour fragment. The region's position responds to the sample midpoint, while its area grows with the square root of the selected recording fraction so short beats retain coherent, visible pieces. Full-range selection restores all points. Users do not draw masks or choose a shape manually.

This is an artistic time-to-shape translation. Category and silhouette heuristics do not guarantee recognition of an actual seat or pivot, and do not identify which part emitted the sound. No new segmentation model is trained or downloaded. A faint complete facility remains as a 12% opacity reference; the camera frames that shape without chasing the shrinking region. Only existing source points are selected, including their depth, and the same region enters the performance collage. The reference itself never enters performance.

Mouse release, pointer cancellation and window focus loss end a drag and retain the last valid values, while the focused Edit view stays open. Enter saves the value without closing the view; changing fields or clicking Listen also keeps it open. The lower-right Back to Forest button (or Escape) explicitly returns to Explore. Editing another track switches the focused facility. Editing during performance stops the music; returning to the forest never restarts it. Use each track's Listen button to audition its current trim on the independent browser preview channel.

Repeated additions of a facility produce independent tracks, cuts and spatial poses. Muted or zero-level voices do not contribute to the performance collage. Audio-only library tracks remain usable without inventing a visual source. A pending edit is temporary and is not saved as a persistent scene mode.

The forest's redundant facility dropdown has been removed. Use the image library's Find in forest action for named or keyboard-accessible discovery, or click and drag directly in the forest.

Performance arranges the actual cropped shapes rather than placing every fragment near a shared origin. Successive fragments dock at sampled surface edges and branch forward, upward, sideways and behind their neighbors. Candidate positions limit deep overlap with other pieces while retaining local contact. Three-axis rotations use varied small and large angles, with a stable variation for each voice. They are not quantized to 45-degree increments and do not face the camera as a group. The result is deterministic for the same voices and cuts; audio controls do not continuously recalculate the geometry. The camera frames the assembled bounds, sweeps slowly through a wider oblique arc and allows a full manual orbit during performance.

## Automatic rhythms and Live MCP

Equipment receives short transient-based sample suggestions and original 16-step patterns inspired by tech house, electro and breakbeat phrasing. People and environment begin as sustained Loop layers. Suggestions remain editable. The first audible rhythmic role establishes hits on **1, 5, 9, 13**, followed by backbeat, offbeat and syncopated answers. Loop layers do not consume rhythm roles. Variation preserves the role's important accents instead of rewriting other voices.

The Python service renders four-bar 48 kHz WAVs and uses `live_mcp.py` as its MCP client/server bridge to the dedicated PlaygroundLive Control Surface on loopback port 9878. Live is the ensemble audio engine and clock; the browser decodes waveforms and plays previews. Clips share 4/4 meter, with a default 100 BPM. A Loop repeats the selection with short overlaps rather than inferring or time-stretching a musical phrase.

Audition and Live use the same selective quiet-sample gain policy on the actual chosen time range. Recordings at a usable level stay unchanged. Active 100 ms blocks exclude long gaps between audible events; below -36 dBFS active RMS, a gradual 6 dB transition lifts especially quiet material toward -30 dBFS. Gain is capped at +30 dB and further limited by transient headroom. Silence is not amplified. This is conservative energy-based assistance, not uniform LUFS normalization or noise removal. Source recordings and metadata remain untouched, and manual track levels still work. Live applies this gain before the existing musical envelopes and mono mix; overlapping hits use uniform peak protection rather than hard clipping. Render cache keys include the gain policy so older unadjusted clips are not reused.

Stopped edits are rendered in the background even when Live is offline. Selecting or editing never launches a clip. Play reuses matching content-addressed clips already present in Live and imports changed or missing versions. Changes made with the manual rhythm/level controls during performance join at a bar boundary. A crop edit instead stops the performance immediately. Stop takes priority over unfinished preparation and does not wait for background rendering. Saving another stopped edit does not send a redundant Stop command.

Drafts and rendered versions live under `instrument/_processing/arrangement/`. Each voice uses up to four reusable Live clip slots. Rapid edits supersede older preparation; failures retain the last valid version. Do not rename managed tracks or clips. A normal service restart restores the draft stopped; `--resume` is available for deliberate service reloads. Loading the interface reflects an already-running Live ensemble but never starts a stopped draft.

The control-rate bridge and approximately ten-frame-per-second visual stream are not sample-accurate. For Live launch quantization, see the [ClipSlot API](https://docs.cycling74.com/apiref/lom/clipslot/). Groove design references include Ableton's [backbeats](https://learningmusic.ableton.com/make-beats/backbeats.html) and [drum programming](https://www.ableton.com/en/blog/get-swing-drum-programming-tips/).

## Particle forest and material

The full library contains **500 images and 300 recordings**. The black forest contains **300 different photographs paired with all 300 different recordings**. Sixteen masks are hand traced; the remaining masks come from equipment segmentation followed by contact-sheet review. See `forest_assets/expansion_review.json` for the expansion's model and review record. The first 150 audio associations use source metadata. The additional 150 use CLIP image and CLAP audio embeddings projected onto 16 shared text themes, followed by a unique image–audio assignment. See `forest_assets/expansion_300_review.json` for per-pair model scores, theme prompts and mask-review exclusions. These theme associations are not all individually listening-reviewed. A source-type match refers to an object category; the recordings and photographs do not necessarily come from the same place. Credits and license links remain in the library. The recordings are Freesound MP3 previews.

Every source uses the particle study's masked depth-relief method. A locally cached Depth Anything V2 Small checkpoint (`5426e4f0f36572d16453bbda7a8389317b1bef99`) supplies relative visible-surface depth. Robust surface fitting keeps thin chains and rails coherent, while broad surfaces retain more local variation. Depth is exaggerated **three times**, including a thin darker back layer; this is an artistic relief and does not reconstruct unseen geometry. Swing, seesaw and slide retain their reviewed study masks. The remaining source masks retain their existing reviewed outlines.

Screen-space sampling leaves visible gaps between fine circular particles instead of filling each photograph as an opaque plane. A source contains at most 27,000 points; browsing keeps 6,000/12,000/full-source distance tiers within the 2M point budget. TD renders native point sprites with per-point radius variation and depth testing. The focused editor and performance use full source precision; display tiers never change the crop calculation. Static channel data is reused, and the browser avoids rendering an obscured duplicate scene while TD frames are available. Its fallback also renders actual circular points.

The forest background is charcoal (`#121619`). A separate highlight halo adds soft diffusion around a sharp particle core. Only this halo feeds a short decaying history, with stronger persistence during audition or music and less during camera travel. Mode and crop changes clear the history, and Edit disables persistence so a previous scene cannot obscure the retained slice. The image is not blurred as a whole.

Open `Playground-Performance.toe` in TouchDesigner 2025.33230 and keep the timeline playing. Disable **Preferences > General > Stop Playing when Minimized** so switching to Chrome does not pause rendering. The browser displays TD's 1,280-pixel-wide frame stream and falls back to its local renderer when TD is unavailable. Both renderers share scene modes, crop ranges and spatial transforms.

The original facility IDs and draft voice IDs remain stable. Source masks, point clouds and preview images use generation signatures and are reused on later startups. Prepare the pinned local depth checkpoint with `point_cloud_study.py` before the first uncached forest build, then run `curate.py` to prepare the sources. Depth estimates are cached independently from particle generation. Run `td_update.py` in TD's Python textport, with its absolute path supplied as `__file__`, to synchronize source nodes, ten assembly voices and the edit reference while preserving the MCP network. `td_forest.py` builds a fresh editable scene. Save the updated TD project after synchronization.

For new candidate masks, `expand_forest.py` accepts `--weights` and `--text-weights` pointing at your existing YOLOE and MobileCLIP checkpoints. It produces review sheets and candidate masks locally; it does not automatically publish or add unreviewed candidates. CLIP/CLAP retrieval continues to use the existing normalized analysis indexes; see [retrieval notes](retrieval-notes.md).

## Local camera Tag

Assemble at least two audible photographic fragments, then use **Camera Tag > Start Tag**. Every round has six players: one colored camera seeks and five escape. Starting Tag freezes the current crop geometry for that round; it does not start music. A catch exchanges roles, adds an event, and protects the newly caught player briefly. The same pair must separate before another catch.

**Pause / Resume** preserves the round; **Reset** rebuilds it from the current arrangement and leaves it paused. **Close** returns to the original forest/editor/performance view. Overview supports orbit and zoom. Select a player or thumbnail for its first-person view. Enable **Paths** in Overview to inspect colored movement traces in the browser renderer; otherwise TD supplies the main particle image and markers when available. Each card shows its own decision, reason and model latency.

Install Ollama and download `qwen3.5:4b` before starting. The service uses Ollama at `http://localhost:11434/api/chat`; no cloud key is required. A 320 × 180 JPEG from an independent browser renderer, local visible opponents, recent memory and legal actions are sent for each decision. All six players share one local model, with separate memories and requests processed sequentially to fit laptop GPU memory. The browser must remain open: losing its heartbeat pauses the round after 12 seconds. Model errors pause the affected player and appear on its card; Pause / Resume retries.

Qwen chooses high-level actions such as following a surface, curling around an edge, turning or pursuing a visible runner. Python owns movement, collision, visibility and catches; old replies cannot move players after pause/reset. Navigation uses a finer voxel approximation restricted to a connected shell near the retained fragments. Diagonal routes cannot cut blocked corners. Surface-distance costs favor nearby contours, and collision-checked shortcuts and rounded corners remove the grid staircase from the actual route. Acceleration, braking and camera turning are gradual. The next decision can be requested near the end of a leg while the previous authorized movement continues; the resulting route is rebuilt from the player's current position. Paths record actual motion, without a decorative spline that could pass through geometry.

When a narrow corner prevents progress, the blocked leg is cancelled and Qwen receives local feedback to choose another route. Recently failed goals are temporarily avoided. These are artistic depth reliefs, not closed architectural meshes, so this is a spatial play prototype rather than precise physical simulation. Agents fly beside the voxelized surfaces with clearance, not directly on reconstructed equipment. The connected shell can exclude isolated pockets. Players have no human bodies and cannot inspect global opponent coordinates. Browser overview data is for the human observer and is not included in model prompts.

When the existing ensemble is playing, a catch briefly lowers one audible managed track and restores it after approximately 0.65 seconds. It never starts transport. Manual mixer changes take precedence. Update PlaygroundLive with `install_live.py` and restart Live to load this operation. Synchronize TD with `td_update.py`, or reload its `browser_input` driver, then save the project. Keep the TD timeline playing. The browser view remains available without TD or Live; Ollama is required for AI decisions.

Implementation: `tag_game.py` owns the round and Ollama calls; `tag.js` owns camera observations and controls. `GET /api/game`, `POST /api/game/control` and `POST /api/game/observe` are loopback endpoints. Runtime rounds and memories are in memory only. The `--port` option can select another port if the normal instrument port is already occupied.

## Checks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s instrument/tests -v
node instrument/tests/check_workflow.mjs http://127.0.0.1:8773
node instrument/tests/check_tour.mjs http://127.0.0.1:8773
node instrument/tests/check_camera.mjs http://127.0.0.1:8773
node instrument/tests/check_layout.mjs http://127.0.0.1:8773
```

The focused browser check requires TD and Live with the ten-voice PlaygroundLive script enabled. It temporarily adds voices around the existing draft, verifies manual playback, single-object editing and restoration, checks real ten-track playback, then samples 30 seconds of the full forest stream. Original voice IDs, slots, settings and playback intent are restored afterwards. Use the dedicated Playground Set. Reports and screenshots go to `_processing/workflow-check/`. The older interface and slice-check entry points invoke this same check.

The isolated camera check exercises real browser pointer and wheel events, immediate resume during an audition hold, sustained focused zoom, pan, orbit and edit-view zoom. It uses three real facilities with a simulated frame response, does not send camera requests to TD or modify playback, and saves timing results in `_processing/camera-check/`.

The shorter tour check validates the closed route, smooth seam, camera travel and target forwarding, pause/resume, audition hold, editing transitions and reduced-motion behavior. It keeps the draft unchanged and writes its report to `_processing/tour-check/`.

The layout check verifies the full-width forest, resizing library drawer, borderless controls, anchored hover card, silent hover, audition without changes below, drag-to-add, cancelled drops and narrow layout. It briefly pauses playback, removes its temporary track, restores the existing draft and playback intent, and writes screenshots to `_processing/layout-check/`. Keep at least one voice slot free for this check.
