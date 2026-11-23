# Playground / Point-cloud studies

Three isolated samples compare rendering coverage, single-image depth relief and deliberately separated particles before any change to the live forest.

## Reproduce

From the project root, run:

```powershell
.\.venv\Scripts\python.exe instrument\point_cloud_study.py
```

This uses the existing project environment with PyTorch, Transformers, Pillow, NumPy, SciPy and OpenCV. It downloads Depth Anything V2 Small into `instrument/_processing/point-cloud-study/models/`, then runs inference locally. Images are not uploaded. The pinned model revision is `5426e4f0f36572d16453bbda7a8389317b1bef99`; the manifest records the checkpoint SHA256 and source-image hashes. The model is [Apache 2.0 licensed](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf). Raw depth is cached per sample; remove that sample's raw depth cache when replacing its source photograph.

Run `td_cloud_study.py` in TD's Python textport with its absolute path supplied as `__file__`. It creates or updates only `/playground_cloud_study`; it does not replace `/playground_forest`, save over the main project, or control Ableton. It exports its own `Playground-Point-Cloud-Study.tox` component and 90 lossless 960 × 960 PNGs. The component's `finish_shader` TOP is the preview output.

Finally run:

```powershell
.\.venv\Scripts\python.exe instrument\package_cloud_study.py
```

Open `instrument/_processing/point-cloud-study/index.html` in Chrome. It switches between light/dark backgrounds and three stages; click any view for the native PNG. All generated assets, weights, comparison sheets and validation reports remain in `_processing/point-cloud-study/`.

## Comparison

| Stage | Geometry and rendering |
| --- | --- |
| Existing / 6K | Existing shell geometry and colors, 6,000 points, tiny crossed triangles. The isolated object is centered and scaled for review. |
| Coverage / original shape | The same old geometry and colors at full point count, rendered as circular camera-facing splats. |
| Dense surface / depth | Reviewed source-space masks, regularized relative-depth estimates, a narrow synthetic back layer, circular splats, restrained midtone/shape shading and highlight diffusion. |

| Separated particles | The same estimated relief, sampled into screen-space cells with gaps between circular particles, a sparse rear layer and restrained glow.  |

| Particles / depth ×3 | Identical separated particles, colors and sizes; only local Z is scaled threefold around its depth midpoint. This is an intentional deformation and the default gallery stage. |

Both backgrounds share the same framing, geometry, point size and exposure for each stage. Front, 45-degree and 90-degree views use one fixed camera; side views are not enlarged. The study isolates rendering in the first two stages. The depth stage changes masks, geometry and shading together, so it is not a controlled benchmark of the model alone.

The samples use photographs 0010 (swing seat and chains), 0410 (seesaw) and 0004 (slide chute). Sources, creators and licenses remain in the generated manifest and gallery. The swing and seesaw use corrected source-space traces with RGB edge refinement; the slide starts from its existing equipment segmentation. The depth stage contains approximately 67K, 129K and 114K points respectively, including its synthetic back layers.

## Observations and limits

- Full surface coverage was too continuous for a visibly granular look. The separated-particle stage keeps approximately 3.8K, 7.1K and 12.3K points for the swing, seesaw and slide; screen-space spacing, rather than raw count, controls the visible grain.
- Circular surface coverage makes the original geometry substantially more continuous without changing its shape.
- Corrected masking removes much of the background contamination around the swing seat and chains. Some seesaw edge contamination remains.
- Unregularized per-pixel depth tears thin chains and rails into ribbons. A robust low-frequency fit suppresses these artifacts; the slide retains more local depth variation than the thin structures.
- Light backgrounds retain dark material detail; dark backgrounds give bright edges stronger separation but lose some dark parts. A dark background alone does not restore missing geometry.
- Side views still expose a thin single-view relief. The rear layer is synthetic; neither hidden surfaces nor a complete swing support are reconstructed.
- These isolated static renders do not establish performance for 150 facilities or the quality of the browser frame stream. No full-forest deployment is implied.

Packaging verifies 90 decodable images, matching resolutions and distinct frame hashes, then creates light/dark angle sheets and stage-comparison sheets. Python scripts are syntax checked. No main dataset, arrangement, notebook or live-forest file is changed by the study.

## Threefold-depth comparison

Run `point_cloud_study.py --thickness-only` to reuse the existing particle samples without rerunning depth inference. The new local depth span is exactly three times the original; X/Y coordinates, point count, colors and particle radii remain unchanged. Both backgrounds include a sheet comparing original 90-degree, exaggerated 90-degree and exaggerated 45-degree views with one fixed camera. This stretches estimated depth and the synthetic rear layer; it does not add side walls, infer hidden surfaces or create a complete model.
