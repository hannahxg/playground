# Playground Image Dataset

500 playground photographs collected from Wikimedia Commons with Selenium, Requests and
the public Imageinfo API. The collection includes slides, swings, climbing structures,
overall playground spaces, seesaws and roundabouts, with 100 images per source group.

## Files

- `collect_images.ipynb`: scraping code, explanations and a dataset preview.
- `images/`: 500 downloaded photographs.
- `metadata.csv`: 500 corresponding records; the first columns are filename, description and tags.
- `gallery.html`: open in a browser to browse the collection.
- `requirements.txt`: Python package versions.
- `_processing/`: caches, logs, contact sheets, checks, backups and historical scripts.

## Run the notebook

Keep the notebook, images folder and CSV together. Open the notebook in Jupyter and run
the cells in order with Shift+Enter. Chrome is required for Selenium. If packages are missing,
install them with the commented %pip command in the first code cell.

The notebook imports its dataset directory from `../project_paths.py`, independently of its working directory. With TARGET_COUNT = 500,
an existing complete collection is verified without downloading another 500 images.
Support files are created in _processing/; the existing complete dataset can be opened
and checked without those caches.

## Metadata and attribution

Descriptions come from the website, preferring English where available. Missing values
remain blank. Source-group tags are broad collection labels rather than detailed object
annotations. Historical and contemporary photographs are mixed without inferred dates.

The CSV retains source pages, download URLs, original-file URLs, creator information,
licenses, dimensions and file hashes. Most downloads are source-provided standard previews
around 1280 pixels wide, with a minimum long edge of 1000 pixels; they are not necessarily
full-resolution originals. Use the source and license fields when reusing individual images.

Filename numbers may have gaps because unsuitable candidates were removed during screening.
Each retained image has one CSV record. Exact and perceptual hashes were checked, and
contact sheets were inspected for relevance; similar designs and different viewpoints can occur.

## Analysis

Use `../analysis/image_analysis.ipynb` for model analysis and save its results in
`../analysis/outputs/images/`. Keep the original dataset here and read it through
the shared paths in `../project_paths.py`. Earlier duplicate notebooks and
checkpoints are preserved in `_processing/backups/`.
