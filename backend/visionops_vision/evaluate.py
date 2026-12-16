"""Fits and evaluates both methods on one dataset category."""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

import numpy as np

from visionops_data.images import read_image, render
from visionops_data.preprocess import SIZE, image_array, mask_array

from .detectors import PaDiM, PatchCore
from .explain import heatmap, jpeg
from .metrics import image_metrics, pixel_metrics
from .service import Inspector, save_model

SEED = 0
# Both chosen before any test result was seen, from held-out normal images only
IMAGE_QUANTILE = 0.95  # about 1 in 20 normal images is expected to be flagged
PIXEL_QUANTILE = 0.999  # about 1 in 1,000 normal pixels is expected to be outlined


def thresholds(scores: list[float], maps: np.ndarray) -> tuple[float, float]:
    return float(np.quantile(scores, IMAGE_QUANTILE)), float(np.quantile(maps, PIXEL_QUANTILE))


def run_category(dataset: str, category: str, rows: list[dict], root: Path, models: Path, key: str,
                 detectors=None) -> dict:
    """Returns one result per method, plus three pictures of the first defective test image."""
    mine = [r for r in rows if r["category"] == category]
    splits = {name: [r for r in mine if r["split"] == name] for name in ("train", "validation", "test")}
    if any(r["label"] != "normal" for r in splits["train"] + splits["validation"]):
        raise ValueError("Fitting data must be normal images only")
    with ThreadPoolExecutor(8) as pool:
        train, held, test = (np.stack(list(pool.map(lambda r: image_array(root / r["path"]), splits[name])))
                             for name in ("train", "validation", "test"))
    masks = np.stack([mask_array(root / r["mask_path"]) if r["mask_path"] else np.zeros((SIZE, SIZE), np.uint8)
                      for r in splits["test"]])
    labels = np.array([r["label"] == "anomaly" for r in splits["test"]])

    results, samples = [], []
    for detector in detectors or (PatchCore(), PaDiM()):
        started = time.perf_counter()
        detector.fit(train, SEED)
        fit_seconds = time.perf_counter() - started
        normal = [detector.predict(image) for image in held]
        normal_scores = sorted(score for score, _ in normal)
        image_threshold, pixel_threshold = thresholds(normal_scores, np.stack([m for _, m in normal]))

        scores, maps, times = [], [], []
        for image in test:
            started = time.perf_counter()
            score, scored = detector.predict(image)
            times.append((time.perf_counter() - started) * 1000)
            scores.append(score)
            maps.append(scored)
        maps = np.stack(maps).astype(np.float32)
        metrics = {
            **image_metrics(labels, np.array(scores), image_threshold),
            **pixel_metrics(masks, maps, pixel_threshold),
            "latency_ms": round(median(times), 1), "fit_seconds": round(fit_seconds, 1),
        }
        result = {
            "dataset": dataset, "category": category, "method": detector.name, "seed": SEED, "metrics": metrics,
            "config": {**detector.config, "size": SIZE, "image_quantile": IMAGE_QUANTILE,
                       "pixel_quantile": PIXEL_QUANTILE, **{name: len(found) for name, found in splits.items()}},
            "model": None,
        }
        if isinstance(detector, PatchCore):
            path = f"{dataset}/{category}/patchcore-{key}.npz"
            save_model(models / path, detector, {
                "dataset": dataset, "category": category, "size": SIZE, "image_threshold": image_threshold,
                "pixel_threshold": pixel_threshold, "normal_scores": normal_scores})
            result["model"] = {"weights_path": path, "threshold": image_threshold,
                               "memory_patches": len(detector.memory)}
            check_serving(models, path, root, splits["test"], scores, image_threshold, detector.backbone)
            first = int(np.argmax(labels))  # always the first, so the report cannot show only good examples
            row = splits["test"][first]
            photo = root / row["path"]
            mask = root / row["mask_path"] if row["mask_path"] else None
            samples = [render(photo, None, "original", 300), render(photo, mask, "overlay", 300),
                       jpeg(heatmap(read_image(photo), maps[first], pixel_threshold,
                                    scores[first] >= image_threshold, 300))]
            result["sample"] = {"path": row["path"], "flagged": bool(scores[first] >= image_threshold)}
        results.append(result)
    return {"results": results, "samples": samples}


def check_serving(models: Path, path: str, root: Path, rows: list[dict], scores: list[float], threshold: float,
                  backbone, count: int = 6) -> None:
    """The saved model, used the way the website uses it, must give the evaluated verdicts."""
    inspector = Inspector(models.joinpath, backbone)
    for i in np.linspace(0, len(rows) - 1, count).astype(int):
        found = inspector.inspect((root / rows[i]["path"]).read_bytes(), path)
        close = abs(found["details"]["distance"] - scores[i]) <= 0.001 * max(1.0, scores[i])
        if not close or (abs(scores[i] / threshold - 1) > 0.001 and found["is_anomaly"] != (scores[i] >= threshold)):
            raise ValueError(f"Serving and evaluation disagree on {rows[i]['path']}")
