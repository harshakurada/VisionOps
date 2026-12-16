"""Packs one category for the website: small previews, masks, and the exact model input of every test image.

The originals take over 7 GB, too much for a free server.
"""
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from .images import read_image, read_mask, shrink_mask
from .preprocess import SIZE

PREVIEW = 640


def encoded(image: Image.Image, kind: str, **options) -> bytes:
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def prepare(row: dict, root: Path) -> dict[str, bytes]:
    photo, files = read_image(root / row["path"]), {}
    if row["split"] == "test":
        # Already at the model's size and saved without loss, so verdicts match the evaluation exactly
        files[f"input/{row['path']}"] = encoded(photo.resize((SIZE, SIZE), Image.Resampling.BILINEAR), "PNG")
    photo.thumbnail((PREVIEW, PREVIEW))
    files[f"preview/{row['path']}"] = encoded(photo, "JPEG", quality=85)
    if row["mask_path"]:
        files[f"mask/{row['mask_path']}"] = encoded(shrink_mask(read_mask(root / row["mask_path"]), photo.size), "PNG")
    return files


def pack(target: Path, root: Path, rows: list[dict]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w") as archive, ThreadPoolExecutor(4) as pool:
        for start in range(0, len(rows), 64):  # a few at a time, to save memory
            for files in pool.map(lambda row: prepare(row, root), rows[start:start + 64]):
                for name, content in files.items():
                    archive.writestr(name, content)
