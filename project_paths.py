"""Shared paths for Playground collection and analysis notebooks.

Paths come from this file's location, rather than the notebook working directory.
Importing this module does not create files or directories.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = PROJECT_ROOT.parent

IMAGE_DATASET_DIR = PROJECT_ROOT / 'image_dataset'
IMAGE_FILES_DIR = IMAGE_DATASET_DIR / 'images'
IMAGE_METADATA_PATH = IMAGE_DATASET_DIR / 'metadata.csv'
IMAGE_COLLECTION_NOTEBOOK = IMAGE_DATASET_DIR / 'collect_images.ipynb'

AUDIO_DATASET_DIR = PROJECT_ROOT / 'audio_dataset'
AUDIO_FILES_DIR = AUDIO_DATASET_DIR / 'audio'
AUDIO_METADATA_PATH = AUDIO_DATASET_DIR / 'metadata.csv'
AUDIO_COLLECTION_NOTEBOOK = AUDIO_DATASET_DIR / 'collect_audio.ipynb'

ANALYSIS_DIR = PROJECT_ROOT / 'analysis'
ANALYSIS_OUTPUTS_DIR = ANALYSIS_DIR / 'outputs'
IMAGE_ANALYSIS_OUTPUTS_DIR = ANALYSIS_OUTPUTS_DIR / 'images'
AUDIO_ANALYSIS_OUTPUTS_DIR = ANALYSIS_OUTPUTS_DIR / 'audio'
