# Playground

**Play a playground. Assemble a memory. Let it become a place to play.**

Playground is an interactive art project that turns playground photographs and field recordings into a playable spatial collage. Visitors explore a forest of colored point clouds, listen to the sounds associated with each facility, and collect fragments to build an imagined playground of their own.

Sound leads the experience. A creaking swing, a metal impact, distant voices or wind can become material for an evolving composition. Trimming a recording also reshapes its photographic point cloud. When the arrangement plays, the retained fragments join into a new three-dimensional structure: part instrument, part reconstructed memory. Six local AI camera players can then explore and play inside it.

**Author:** [hannahxg](https://github.com/hannahxg)

[Run the instrument](instrument/README.md) · [Explore the analysis](analysis/README.md) · [Media credits and licenses](DATA_ATTRIBUTION.md)

## From listening to a spatial collage

1. **Explore and listen.** Travel between 300 photographic facilities. Hover to pause the tour and inspect a source card; click to audition its sound and bring it closer. Listening does not add a track.
2. **Collect a fragment.** Drag a facility into the floating arrangement window. The collapsible Field Library also offers word searches across the full image and audio collections, group filters, credits and links back to the forest.
3. **Trim and shape.** Edit the selected recording on its full waveform while the corresponding facility is enlarged above. An adaptive visual region follows the cut: a diagonal ramp, a seat-like square, an organic joint fragment or a curved sector. Choose **Back to Forest** when ready to collect another sound.
4. **Play the assembly.** Press Play to hear the composition through Ableton Live and see the selected fragments interlock at different positions, depths and angles. Openings remain between them, creating a space to look through and move around.
5. **Invite the players.** With at least two photographic fragments assembled, start Tag, Hide and Seek or Musical Statues. Switch between an overview and the six players' first-person views.

The interface uses a full-screen charcoal forest, fine monochrome controls and translucent panels. The arrangement window can be resized and scrolled without replacing the visual space. Source colors, soft highlight diffusion and short motion trails give the photographic fragments a granular, dreamlike presence.

## An evolving sound composition

There is no fixed ten-member selection limit. A collage can contain many sounds and photographic fragments; actual capacity depends on local hardware. All selected visual fragments remain in the assembly, including those waiting for their next musical turn.

New members default to **Loop**. Each turn plays the complete selected interval at its original speed and pitch, then rests before returning to the beginning on a later turn. A conductor in Live staggers the recordings, aiming for seven sounding channels and allowing an eighth during transitions. Less frequently heard members receive priority. Different selection lengths and rest intervals create changing encounters rather than a single fixed whole-piece loop.

**Step** provides an optional sixteen-step pattern that repeats over a four-bar passage. BPM affects these patterns and musical-game timing, while field-recording playback keeps its natural speed. **Variation** changes Step positions and accents; **Listen** auditions the source cut rather than its rhythmic pattern. Volume and Mute remain available for each member. Especially quiet selections receive a limited gain lift; usable recordings retain their existing level.

## Collections and machine learning

| Collection | Contents | Analysis and use |
| --- | --- | --- |
| Images | 500 Wikimedia Commons photographs | CLIP text and image retrieval; PCA; YOLOE detection on five examples |
| Audio | 300 Freesound high-quality MP3 previews | CLAP text and audio retrieval; PCA; source-based people, equipment and environment groups |
| Forest | 300 distinct photographs paired with all 300 distinct recordings | Masked photographic depth reliefs, playable sound associations and spatial assembly |

The remaining 200 photographs are available in the library as additional visual material. Equipment recordings also have metadata-derived facility and gesture filters, such as swing, seesaw, creak, rattle and scrape.

CLIP and CLAP search their own collections using separately normalized embeddings. The audio index represents one middle segment of up to ten seconds per recording, so a search can miss events elsewhere in a longer file. Image–sound pairing combines source metadata with model-assisted shared text themes: the first 150 associations use metadata, and the additional 150 use CLIP and CLAP projected onto 16 common themes. Their original vectors are not compared directly. The associations are thematic and do not imply that a photograph and recording share a location; not every pair has received individual listening review.

Facility masks combine hand traces and reviewed segmentation outputs. Depth Anything V2 Small estimates the visible surface, with depth deliberately exaggerated threefold and a thin synthetic rear layer. These are artistic photographic reliefs, not complete reconstructed models of hidden surfaces. Audio-to-shape cropping is a designed translation based on category and silhouette, not evidence that a particular visible part made the sound.

## The local software system

| Component | Role |
| --- | --- |
| Chrome interface and Python service | Browsing, retrieval, waveform editing, scene state and coordination |
| TouchDesigner | Live colored point-cloud rendering, depth, restrained glow and sound-responsive motion, streamed back into the interface |
| Ableton Live and PlaygroundLive | Sample playback, reusable audio channels, the rotating collage conductor and musical-game gates, controlled through the project's local MCP bridge |
| Ollama and Qwen | Local visual decisions for six camera players, each with separate observations and memory |

MCP connects the project to creative software for building and controlling its tool-side processes. The resulting visuals and playback are experienced through the interface. Continuous scene updates use the local runtime connection rather than a separate MCP call for every particle or frame. A Three.js particle view remains available when the TouchDesigner stream is unavailable; full ensemble playback requires Live.

The camera players share one local `qwen3.5:4b` model. They receive individual views and choose high-level actions; Python controls navigation, collision, visibility and game rules. **Tag** exchanges seeker and runner roles after a catch. **Hide and Seek** alternates hiding and searching, rotating the seeker between rounds. **Musical Statues** automatically alternates music-led movement and stillness through acknowledged Live playback control. These are moving camera viewpoints, not animated human bodies, and the model is not listening directly to the music.

## Run locally

The current installation is designed for Windows, desktop Chrome and Python 3.12, with Node.js for browser dependencies, TouchDesigner and Ableton Live for the complete audiovisual experience. Ollama is needed for the AI games, not ordinary browsing or arranging.

Follow the [instrument setup and controls](instrument/README.md) for PlaygroundLive installation, the TouchDesigner scene and local connections. A fresh clone also needs the [analysis checkpoints](analysis/README.md) and the pinned depth checkpoint described in the [point-cloud preparation notes](instrument/cloud-study.md). Generated point clouds, model weights, software projects and Python environments are local assets rather than a ready-to-run hosted installation.

With the environment and assets prepared, start the service from the repository root:

```powershell
.\.venv\Scripts\python.exe instrument\server.py --port 8773
```

Open [Playground locally](http://127.0.0.1:8773/) in Chrome. Keep the prepared TouchDesigner scene playing and enable PlaygroundLive in Live. For AI games, start Ollama with `qwen3.5:4b` available. Loading the webpage restores the saved draft without automatically starting stopped music. GitHub shows the project files and saved notebook outputs; it does not run the connected local installation.

## Process, notebooks and results

| Stage | Entry point |
| --- | --- |
| Image collection | [Collection notebook](image_dataset/collect_images.ipynb) and [dataset notes](image_dataset/README.md) |
| Audio collection and validation | [Collection notebook](audio_dataset/collect_audio.ipynb) and [dataset notes](audio_dataset/README.md) |
| Image analysis | [CLIP and YOLOE notebook](analysis/image_analysis.ipynb), [observations](analysis/outputs/images/observations.md) and [PCA figure](analysis/outputs/images/pca.png) |
| Audio analysis | [CLAP notebook](analysis/audio_analysis.ipynb), [observations](analysis/outputs/audio/observations.md) and [PCA figure](analysis/outputs/audio/pca.png) |
| Interactive system | [Instrument documentation](instrument/README.md) and [retrieval evaluation notes](instrument/retrieval-notes.md) |

`image_dataset/` and `audio_dataset/` retain the media, metadata and galleries. `analysis/outputs/` contains saved feature indexes, retrieval rankings, figures and findings. `instrument/` contains the interface, spatial and audio translation scripts, local bridges and game rules. `project_paths.py` resolves shared dataset paths. Processing caches, credentials, downloaded weights and temporary outputs stay local.

Saved results can be inspected without rerunning inference. Repeating Freesound collection requires a personal API key through hidden input or `FREESOUND_API_KEY`; viewing the existing collection does not. Source files remain unchanged by performance editing. Retrieval scores are relative rankings, collection groups are reference labels, and PCA is a projection rather than proof of semantic separation. Point-cloud navigation uses approximate geometry, and coordination between applications is not sample-accurate synchronization.

## Sources and attribution

Photographs come from Wikimedia Commons; recordings are Freesound MP3 previews rather than original master files. Each item retains its creator, source and license in [image metadata](image_dataset/metadata.csv) or [audio metadata](audio_dataset/metadata.csv). Audio credits are also available in [attributions.txt](audio_dataset/attributions.txt). See [data attribution notes](DATA_ATTRIBUTION.md) before reusing source or derived media; there is no single license covering the entire collection.

The collections are convenience samples of playground spaces and sounds. Their gaps, ambiguous associations and differing viewpoints are part of the material being explored, rather than a complete account of playground life.
