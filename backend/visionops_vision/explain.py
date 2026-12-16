"""Turns raw model distances into a display score, regions and a heatmap."""
import io

import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion, label

MAX_REGIONS = 5
# Dark blue, purple, orange, yellow: readable for colour-blind people and in grey
STOPS = np.array([[0, 0, 60], [90, 10, 120], [200, 60, 80], [250, 150, 30], [255, 250, 120]], dtype=np.float32)


def display_score(distance, threshold: float):
    """Squeeze a distance into 0 to 1, with the decision threshold at exactly 0.5.

    The order never changes, so this affects no metric and no decision. It is not a probability.
    """
    power = (np.asarray(distance, dtype=np.float64) / threshold) ** 4
    return power / (1 + power)


def find_regions(scores: np.ndarray, threshold: float) -> list[dict]:
    """Connected areas at or above the threshold, strongest first. Positions are shares of the image."""
    marked, count = label(scores >= threshold, structure=np.ones((3, 3)))
    height, width = scores.shape
    regions = []
    for number in range(1, count + 1):
        rows, columns = np.nonzero(marked == number)
        regions.append({
            "x": float(columns.min() / width), "y": float(rows.min() / height),
            "width": float((columns.max() - columns.min() + 1) / width),
            "height": float((rows.max() - rows.min() + 1) / height),
            "area": float(len(rows) / scores.size),
            "score": float(display_score(scores[rows, columns].max(), threshold)),
        })
    return sorted(regions, key=lambda r: r["score"], reverse=True)[:MAX_REGIONS]


def heatmap(image: Image.Image, scores: np.ndarray, threshold: float, outline: bool, size: int = 1024) -> Image.Image:
    """Colours over the photo. The scale is fixed by the threshold, so a normal photo stays dark.

    Stretching each map to its own highest value would paint a red spot on every normal photo.
    """
    image = image.convert("RGB")
    image.thumbnail((size, size))
    large = np.asarray(Image.fromarray(scores.astype(np.float32)).resize(image.size, Image.Resampling.BILINEAR))
    level = display_score(large, threshold)[..., None]
    position = level[..., 0] * (len(STOPS) - 1)
    colours = np.stack([np.interp(position, range(len(STOPS)), STOPS[:, c]) for c in range(3)], axis=-1)
    share = 0.35 + 0.35 * level  # stronger colour where the score is higher
    mixed = np.asarray(image, dtype=np.float32) * (1 - share) + colours * share
    if outline:
        inside = large >= threshold
        mixed[inside & ~binary_erosion(inside, iterations=2)] = 255
    return Image.fromarray(mixed.clip(0, 255).astype(np.uint8))


def jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return out.getvalue()
