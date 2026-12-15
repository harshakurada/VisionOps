"""Prepares the public datasets inside Modal. Run by .github/workflows/datasets.yml.

Images go from the publisher to a private Modal volume. They never touch a laptop or the repository.
"""
import modal

VOLUME = "visionops-datasets"
volume = modal.Volume.from_name(VOLUME, create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("xz-utils")
    .pip_install("httpx==0.28.1", "numpy==2.5.2", "pillow==12.3.0")
    .add_local_python_source("visionops_data")
)
app = modal.App("visionops-data", image=image)


def download(url: str, target, sha256: str) -> None:
    import hashlib

    import httpx

    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response, open(target, "wb") as file:
        response.raise_for_status()
        for chunk in response.iter_bytes(1 << 20):
            digest.update(chunk)
            file.write(chunk)
    if digest.hexdigest() != sha256:
        raise ValueError(f"{url} is not the expected file. Its fingerprint is {digest.hexdigest()}")


@app.function(volumes={"/data": volume}, cpu=8, memory=8192, timeout=3 * 3600, retries=1)
def prepare(dataset: str) -> dict:
    """Download once, then index. Returns the records, report numbers and sample pictures."""
    import json
    import shutil
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone
    from pathlib import Path

    from visionops_data.catalog import DATASETS
    from visionops_data.images import render
    from visionops_data.index import build, check_totals
    from visionops_data.report import summary

    facts, home, done = DATASETS[dataset], Path("/data") / dataset, Path(f"/data/{dataset}.complete")
    root = home
    if not done.exists():
        archive, root = Path("/tmp/archive.tar"), Path("/tmp") / dataset
        root.mkdir(exist_ok=True)
        print(f"Downloading {facts['name']}")
        download(facts["archive_url"], archive, facts["archive_sha256"])
        print("Fingerprint matches. Unpacking")
        subprocess.run(["tar", "xf", str(archive), "-C", str(root), "--no-same-owner"], check=True,
                       env={"XZ_OPT": "-T0", "PATH": "/usr/bin:/bin"})
        archive.unlink()
        if "split_url" in facts:
            download(facts["split_url"], root / "split.csv", facts["split_sha256"])
        # Some archives wrap everything in one folder
        first = facts["categories"][0]
        if not (root / first).is_dir():
            inner = next(p.parent for p in root.glob(f"*/{first}") if p.is_dir())
            if (root / "split.csv").exists():
                shutil.move(root / "split.csv", inner / "split.csv")
            root = inner

    print("Reading every image and mask")
    rows = build(dataset, root, root / "split.csv")
    check_totals(dataset, rows)

    if not done.exists():
        print("Saving to the volume")
        files = [p for p in root.rglob("*") if p.is_file()]
        for folder in {p.parent for p in files}:
            (home / folder.relative_to(root)).mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda p: shutil.copyfile(p, home / p.relative_to(root)), files))
        done.write_text(facts["archive_sha256"])
    index = {"id": dataset, "prepared_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "summary": summary(rows), "images": rows}
    Path("/data/index").mkdir(exist_ok=True)
    Path(f"/data/index/{dataset}.json").write_text(json.dumps(index), encoding="utf-8")
    volume.commit()

    # For three categories: a normal test image, a defective one, and its ground truth
    samples = []
    for category in facts["categories"][:3]:
        test = [r for r in rows if r["category"] == category and r["split"] == "test"]
        good = next(r for r in test if r["label"] == "normal")
        bad = next(r for r in test if r["label"] == "anomaly")
        for row, view in ((good, "original"), (bad, "original"), (bad, "overlay")):
            mask = root / row["mask_path"] if row["mask_path"] else None
            samples.append((f"{category}: {row['defect_type'] or 'normal'}", view,
                            render(root / row["path"], mask, view, 300)))
    return {"rows": rows, "samples": samples}


def contact_sheet(samples: list[tuple[str, str, bytes]]):
    """Rows of three pictures: normal, defective, ground truth."""
    import io

    from PIL import Image, ImageDraw

    cell, text = 300, 24
    sheet = Image.new("RGB", (3 * (cell + 8) + 8, -(-len(samples) // 3) * (cell + text + 8) + 8), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (title, view, content) in enumerate(samples):
        x, y = 8 + i % 3 * (cell + 8), 8 + i // 3 * (cell + text + 8)
        picture = Image.open(io.BytesIO(content))
        sheet.paste(picture, (x + (cell - picture.width) // 2, y + text + (cell - picture.height) // 2))
        draw.text((x, y + 5), title + (" (marked)" if view == "overlay" else ""), fill="black", font_size=13)
    return sheet


@app.local_entrypoint()
def main():
    """Runs on GitHub's machine: writes the report and one sample picture into docs/."""
    import json
    from datetime import date
    from pathlib import Path

    from visionops_data.catalog import DATASETS
    from visionops_data.report import summary, write

    results = dict(zip(DATASETS, prepare.map(DATASETS)))
    docs = Path(__file__).parents[1] / "docs"
    indexes = {name: result["rows"] for name, result in results.items()}
    (docs / "dataset-report.md").write_text(write(indexes, date.today().isoformat()), encoding="utf-8")
    for name, result in results.items():
        contact_sheet(result["samples"]).save(docs / f"samples-{name}.jpg", quality=85)
        print(f"::notice::{name}: {json.dumps(summary(result['rows']))}")
