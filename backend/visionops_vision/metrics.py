"""Evaluation metrics. Scores: higher means more unusual. Labels and masks: 1 means defective."""
import numpy as np
from scipy.ndimage import label
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

FPR_LIMIT = 0.3  # the usual limit for PRO, from the MVTec AD paper


def ratio(top: float, bottom: float) -> float:
    return float(top / bottom) if bottom else 0.0


def image_metrics(labels: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    """Precision, recall and F1 use the given threshold. image_f1_best uses the best one for the test set."""
    labels, flagged = np.asarray(labels).astype(bool), np.asarray(scores) >= threshold
    hits, false_alarms = int((flagged & labels).sum()), int((flagged & ~labels).sum())
    missed = int((~flagged & labels).sum())
    precision, recall, _ = precision_recall_curve(labels, scores)
    return {
        "image_auroc": float(roc_auc_score(labels, scores)),
        "image_ap": float(average_precision_score(labels, scores)),
        "image_precision": ratio(hits, hits + false_alarms),
        "image_recall": ratio(hits, hits + missed),
        "image_f1": ratio(2 * hits, 2 * hits + false_alarms + missed),
        "image_f1_best": float(np.max(2 * precision * recall / np.maximum(precision + recall, 1e-12))),
        "true_positives": hits, "false_positives": false_alarms, "false_negatives": missed,
        "true_negatives": int((~flagged & ~labels).sum()),
    }


def aupro(masks: np.ndarray, maps: np.ndarray, limit: float = FPR_LIMIT, steps: int = 300) -> float:
    """Area under the per-region overlap curve, up to a false positive rate of `limit`.

    Every connected defect counts equally, however small. Pixel AUROC is dominated by large ones.
    """
    normal = np.sort(maps[masks == 0])
    rates = np.linspace(0, limit, steps + 1)
    # At each threshold, at most that share of normal pixels lies strictly above it
    thresholds = normal[len(normal) - 1 - np.minimum((rates * len(normal)).astype(int), len(normal) - 1)]
    overlaps = []
    for mask, scores in zip(masks, maps):
        regions, count = label(mask, structure=np.ones((3, 3)))
        for number in range(1, count + 1):
            inside = np.sort(scores[regions == number])
            overlaps.append(1 - np.searchsorted(inside, thresholds, side="right") / len(inside))
    if not overlaps:
        return float("nan")
    return float(np.trapezoid(np.mean(overlaps, axis=0), rates) / limit)


def pixel_metrics(masks: np.ndarray, maps: np.ndarray, threshold: float) -> dict:
    """pixel_f1 uses the given threshold, so it describes the regions the app outlines."""
    truth, scores = masks.reshape(-1).astype(bool), maps.reshape(-1)
    flagged = scores >= threshold
    both = int((flagged & truth).sum())
    return {
        "pixel_auroc": float(roc_auc_score(truth, scores)),
        "pixel_ap": float(average_precision_score(truth, scores)),
        "pixel_aupro": aupro(masks, maps),
        "pixel_f1": ratio(2 * both, int(flagged.sum()) + int(truth.sum())),
    }
