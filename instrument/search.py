"""Local semantic search over the existing media embeddings."""
import csv
import json
import os
from functools import lru_cache
from threading import Lock

import numpy as np

LOCK = Lock()
os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


class Search:
    def __init__(self, root):
        self.analysis = root / "analysis"
        cache = self.analysis / "_processing" / "model_cache"
        self.paths = {
            "audio": cache / "clap-htsat-unfused",
            "images": cache / "clip-vit-base-patch32",
        }
        if not self.paths["images"].exists():
            self.paths["images"] = next(
                root.parent.glob("*/workshop2_data/checkpoints/clip-vit-base-patch32"),
                self.paths["images"],
            )

    @lru_cache(maxsize=2)
    def index(self, kind):
        name = {"images": "clip_image_embeddings", "audio": "clap_audio_embeddings"}[kind]
        path = self.analysis / "outputs" / kind / name
        return json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["ids"], np.load(
            path.with_suffix(".npy"), allow_pickle=False
        )

    @lru_cache(maxsize=1)
    def model(self, kind):
        from transformers import CLIPModel, CLIPProcessor, ClapModel, ClapProcessor
        model, processor = (ClapModel, ClapProcessor) if kind == "audio" else (CLIPModel, CLIPProcessor)
        path = self.paths[kind]
        return model.from_pretrained(path, local_files_only=True).eval(), processor.from_pretrained(
            path, local_files_only=True
        )

    @lru_cache(maxsize=64)
    def vector(self, kind, query):
        import torch
        with LOCK, torch.inference_mode():
            model, processor = self.model(kind)
            output = model.get_text_features(**processor(text=[query], return_tensors="pt", padding=True))
            features = output if isinstance(output, torch.Tensor) else output.pooler_output
            return torch.nn.functional.normalize(features.float(), dim=-1).cpu().numpy()[0]

    def rank(self, kind, query):
        ids, features = self.index(kind)
        scores = features @ self.vector(kind, query)
        return [str(ids[i]) for i in np.argsort(-scores, kind="stable")]

