# Data sources and attribution

This coursework combines third-party media under their original item-specific terms. No single license is assigned to the entire dataset.

## Images

- Source: Wikimedia Commons.
- Collection: 500 playground photographs.
- Attribution and provenance: `image_dataset/metadata.csv` records the creator, source page, source URLs, license label and available license URL for each file.
- Some public-domain records document their status on the Wikimedia source page instead of providing a separate license URL. The analysis exports add `license_reference_url` and `license_reference_type` to make this explicit without changing the original metadata.

## Audio

- Source: Freesound.
- Collection: 300 high-quality MP3 previews, not original master recordings.
- Recorded licenses: 163 CC BY and 137 CC0 items.
- Attribution and provenance: `audio_dataset/metadata.csv` retains creator, source page, exact license URL, attribution and hashes. `audio_dataset/attributions.txt` provides an additional attribution list.
- Analysis snippets and detection images are derived outputs. Use the corresponding source record to identify the original media and its terms.

The original media creators retain their credits. Consult each item's recorded source and license when reusing it. The teacher's workshop files and model weights are not included in this repository.
