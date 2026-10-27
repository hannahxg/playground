# Playground Soundscape Dataset

Collect at least **300 distinct, playable recordings** of playgrounds and surrounding public play spaces, thematically connected to the image dataset.
The collector is implemented. Actual progress is recorded in `_processing/reports/summary.json`. Online collection requires an API key.

## Getting started

1. Select the project interpreter `.venv/Scripts/python.exe`: Playground Project (Python 3.12).
2. Open `collect_audio.ipynb` and run the cells from top to bottom. Dependencies are listed in `requirements.txt`.
3. Register or sign in at [Freesound](https://freesound.org/apiv2/apply) and apply for an API application. Suggested name: `Playground Soundscape Coursework`. Explain that it is for non-commercial university coursework collecting and analysing soundscapes.
4. Use **Client secret / API key**, not Client ID. Enter it through the hidden notebook prompt, or set `FREESOUND_API_KEY`. Do not put it in code, outputs or GitHub. OAuth is not required.
5. Inspect the search preflight, collect about 30 sample recordings, listen to examples and then run batch collection. Rerun after interruption to resume.
6. Open `gallery.html` in a browser to filter, search and play recordings.

If the Jupyter HTML route refuses the preview, run `.venv/Scripts/python.exe audio_dataset/_processing/serve_gallery.py` from the project directory and open the URL printed in the terminal. This loopback-only server exposes only the gallery, metadata, attribution list and validated MP3 files. Processing files and Jupyter runtime credentials remain inaccessible.

To reinstall dependencies, run this from `playground_project`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\audio_dataset\requirements.txt
```

## Scope and limitations

- **People and activity:** playing, laughter, shouting and running.
- **Equipment movement:** swings, chains, seesaws, rotating and bouncing equipment.
- **Environmental ambience:** wind, birds, rain and distant traffic in public parks.

Titles, descriptions or tags must support a playground or public-park context. Search terms alone are not evidence.
Groups are assigned by metadata rules and do not imply listening review. Environmental ambience cannot exceed one third of registered recordings.
The default duration range is 1-600 seconds. Downloads use the official `preview-hq-mp3` version (approximately 128 kbps), not original-quality files.
Only CC0 and versioned CC BY licenses are accepted, with attribution retained. If the API returns only `Attribution`, the collector looks for an unambiguous CC BY version on the public source page; unresolved items are skipped.
Unknown licenses, music, explicitly generated or staged effects and recordings without relevant context are excluded.
Every file is decoded. Corrupt, non-MP3, empty and entirely silent files are rejected; quiet recordings are retained and flagged.

Deduplication uses the sound ID, source MD5 and downloaded preview SHA256. Re-encoded or near-duplicate recordings may still need manual listening checks.
Candidate capacity is an upper bound before downloads. Shortfalls are reported without splitting recordings or adding unrelated material.
Authentication failures stop collection. Short rate limits wait for the server delay; longer limits stop with a resume message. Requests and interrupted transfers each have at most three attempts.

## Files

- `collect_audio.ipynb`: the collection notebook, with English explanations.
- `audio_scraper.py`: search, download, validation and export functions.
- `audio/freesound_<ID>.mp3`: validated MP3 preview recordings.
- `metadata.csv`: one recording per row, with provenance, creator, license, queries, grouping evidence and hashes.
- `gallery.html`: the local listening gallery; an empty collection is clearly shown as incomplete.
- `attributions.txt`: attribution details for each recording.
- `_processing/cache/`: search pages and candidates, cached for 24 hours by default; no API keys.
- `_processing/collection_state.json`: resumable collection state.
- `_processing/reports/`: preflight, progress, validation and offline test reports.
- `_processing/logs/`: download events and exclusion reasons.
- `_processing/quarantine/`: invalid existing recordings or duplicates retained for inspection.

`local_path` is relative to this dataset directory. `source_duration_seconds` is the source recording duration; `duration_seconds` is the decoded preview duration.
Tags and search queries are JSON arrays stored as CSV strings. `quiet_flag` indicates low volume, not emotion or context.
`metadata_review_status=rule_matched` is separate from `listening_review_status=not_listened`.
Only put IDs in the notebook's `LISTENED_IDS` after actually playing and checking those recordings.

## Offline tests

Run from the project directory:

```powershell
.\.venv\Scripts\python.exe .\audio_dataset\_processing\test_audio_scraper.py
```

Tests use temporary synthetic audio and simulated responses. Test recordings are never added to the real dataset.
CLAP analysis belongs in `../analysis/audio_analysis.ipynb`. This stage does not run models, collect video or upload to GitHub.

References: [API](https://freesound.org/docs/api/resources_apiv2.html), [Authentication](https://freesound.org/docs/api/authentication.html), [Licenses](https://freesound.org/help/faq/).

Collection prefers eligible recordings near 30 seconds, while retaining the 1-600 second range. Up to four isolated, anonymous CDN download sessions run concurrently; validation, deduplication and manifest commits remain serialized.

## Completed collection

Collected and automatically validated on 2026-10-27: **300 distinct MP3 previews**, with **100 people/activity, 100 equipment/movement and 100 environmental recordings**. All 300 have unique source IDs, source MD5 hashes and preview SHA256 hashes. Total audio size: 338.1 MiB.

The executed notebook and final verification are saved. Full statistics are in `_processing/reports/collection_completion.json`. The image dataset remains separate; all 500 image hashes were checked.

This is a convenience sample from keyword searches and metadata screening, with shorter eligible recordings preferred for manageable collection. It is thematically related to the image archive, not a set of recordings matched to each photographed location. Automated validation is separate from manual listening review.
