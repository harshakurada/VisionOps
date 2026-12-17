"""Builds one record per image from the dataset's own folders and annotation files."""
import csv
import hashlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from multiprocessing import get_context
from pathlib import Path

import numpy as np
from PIL import Image

from .catalog import DATASETS
from .images import read_mask
from .preprocess import mask_array

VALIDATION_SHARE = 0.2
SEED = 0


def scan_mvtec(root: Path) -> list[dict]:
    """Folders carry the labels: <category>/<train|test>/<good|defect name>/<number>.png"""
    rows = []
    for category in DATASETS["mvtec_ad"]["categories"]:
        for file in sorted((root / category).glob("t*/*/*.png")):
            split, kind = file.parts[-3], file.parts[-2]
            normal = kind == "good"
            mask = None if normal else f"{category}/ground_truth/{kind}/{file.stem}_mask.png"
            rows.append({"path": file.relative_to(root).as_posix(), "category": category, "official_split": split,
                         "label": "normal" if normal else "anomaly", "defect_type": None if normal else kind,
                         "mask_path": mask})
    return rows


def scan_visa(root: Path, split_file: Path) -> list[dict]:
    """The split file gives split and label. Each category's image_anno.csv names the defects."""
    rows = []
    defects = {}
    for category in DATASETS["visa"]["categories"]:
        with open(root / category / "image_anno.csv", encoding="utf-8-sig", newline="") as file:
            defects.update({row["image"]: row["label"] for row in csv.DictReader(file)})
    with open(split_file, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            normal = row["label"] == "normal"
            if normal != (defects[row["image"]] == "normal"):
                raise ValueError(f"The two VisA annotation files disagree about {row['image']}")
            rows.append({"path": row["image"], "category": row["object"], "official_split": row["split"],
                         "label": row["label"], "defect_type": None if normal else defects[row["image"]],
                         "mask_path": row["mask"] or None})
    return rows


def measure(row: dict, root: Path) -> dict:
    """Open the files and add what can only be known by reading them."""
    content = (root / row["path"]).read_bytes()
    row = {**row, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "problems": []}
    try:
        with Image.open(root / row["path"]) as image:
            image.load()
            row.update(width=image.width, height=image.height, mode=image.mode)
            if image.getexif().get(274, 1) != 1:
                row["problems"].append("rotated by a camera tag")
    except (OSError, SyntaxError):
        return {**row, "width": None, "height": None, "mode": None, "mask_share": None,
                "problems": ["image cannot be read"]}
    row["mask_share"] = None
    if row["mask_path"]:
        try:
            mask = read_mask(root / row["mask_path"])
        except (OSError, SyntaxError):
            row["problems"].append("mask missing or unreadable")
        else:
            row["mask_share"] = float((np.asarray(mask) > 0).mean())
            if mask.size != (row["width"], row["height"]):
                row["problems"].append("mask and image sizes differ")
            if row["mask_share"] == 0:
                row["problems"].append("mask is empty")
            elif not mask_array(root / row["mask_path"]).any():
                row["problems"].append("defect disappears at 256 pixels")
    elif row["label"] == "anomaly":
        row["problems"].append("no mask listed")
    return row


def add_validation(rows: list[dict], share: float = VALIDATION_SHARE, seed: int = SEED) -> None:
    """Hold out part of each category's training images, for choosing thresholds.

    Neither dataset ships a validation split. The order comes from a hash of the file contents, so
    it never changes, and identical copies of a picture always land on the same side.
    """
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        row["split"] = row["official_split"]
        if row["split"] == "train":
            groups[row["category"]][row["sha256"]].append(row)
    for copies in groups.values():
        wanted = round(share * sum(map(len, copies.values())))
        for sha in sorted(copies, key=lambda sha: hashlib.sha256(f"{seed}:{sha}".encode()).hexdigest()):
            if wanted <= 0:
                break
            for row in copies[sha]:
                row["split"] = "validation"
            wanted -= len(copies[sha])


def build(dataset: str, root: Path, split_file: Path | None = None, workers: int = 8) -> list[dict]:
    rows = scan_mvtec(root) if dataset == "mvtec_ad" else scan_visa(root, split_file)
    # Copying this process (the default before Python 3.14) can freeze if it has background threads
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        rows = list(pool.map(partial(measure, root=root), rows, chunksize=16))
    add_validation(rows)
    return rows


def check_totals(dataset: str, rows: list[dict]) -> None:
    """Stop if the files do not match what the publisher describes."""
    facts = DATASETS[dataset]
    found = {split: sum(r["official_split"] == split for r in rows) for split in ("train", "test")}
    if found != facts["expected"]:
        raise ValueError(f"{facts['name']} should have {facts['expected']} images but has {found}")
    if sorted({r["category"] for r in rows}) != sorted(facts["categories"]):
        raise ValueError(f"{facts['name']} has unexpected categories")
    if any(r["label"] != "normal" for r in rows if r["official_split"] == "train"):
        raise ValueError(f"{facts['name']} has defective images in its training split")
