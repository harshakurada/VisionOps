"""Live inspection: loads a fitted PatchCore model and checks one photo."""
import io
import json
import time
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch

from visionops_data.images import read_image
from visionops_data.preprocess import image_array

from .detectors import PatchCore
from .explain import display_score, find_regions, heatmap, jpeg


def save_model(path: Path, model: PatchCore, facts: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, memory=model.memory.half().numpy(), facts=json.dumps(facts))


class Inspector:
    def __init__(self, find, backbone=None):
        self._find = find  # weights path -> file on this machine
        self._backbone = backbone or PatchCore().backbone  # shared by every category
        self._model = lru_cache(maxsize=3)(self._load)  # up to 50 MB each

    def _load(self, weights_path: str) -> tuple[PatchCore, dict]:
        with np.load(self._find(weights_path), allow_pickle=False) as saved:
            memory = torch.from_numpy(saved["memory"].astype(np.float32))
            return PatchCore(self._backbone, memory), json.loads(str(saved["facts"]))

    def inspect(self, content: bytes, weights_path: str, picture: bytes | None = None) -> dict:
        """The heatmap is drawn on the picture if there is one, otherwise on the photo itself."""
        model, facts = self._model(weights_path)
        started = time.perf_counter()
        distance, scores = model.predict(image_array(io.BytesIO(content), facts["size"]))
        latency = round((time.perf_counter() - started) * 1000)
        anomaly = distance >= facts["image_threshold"]
        normal = facts["normal_scores"]
        return {
            "score": float(display_score(distance, facts["image_threshold"])), "threshold": 0.5,
            "is_anomaly": anomaly, "latency_ms": latency,
            "details": {
                "distance": distance, "distance_threshold": facts["image_threshold"],
                # Share of the held-out normal images that looked less unusual than this photo
                "above_normal": bisect_left(normal, distance) / len(normal), "normal_images": len(normal),
                "regions": find_regions(scores, facts["pixel_threshold"]) if anomaly else [],
            },
            "heatmap": jpeg(heatmap(read_image(io.BytesIO(picture or content)), scores, facts["pixel_threshold"],
                                    anomaly)),
        }
