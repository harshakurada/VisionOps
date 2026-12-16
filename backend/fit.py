"""Fits and evaluates the anomaly models on GitHub's free machines. Run by .github/workflows/models.yml.

    python fit.py run --dataset visa --share 1/4 --out out    one machine's share of the categories
    python fit.py report --out out --docs ../docs             after every share has finished
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import time
from base64 import b64decode, b64encode
from datetime import date, datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from visionops_data import report as dataset_report
from visionops_data.catalog import DATASETS
from visionops_vision.report import COLUMNS, averages, write

HERE = Path(__file__).parent
# A change to any of these changes the results, so it gives the run a new name
SOURCES = ["visionops_vision/detectors.py", "visionops_vision/metrics.py", "visionops_vision/evaluate.py",
           "visionops_data/preprocess.py"]


def run_key() -> str:
    digest = hashlib.sha256()
    for name in SOURCES:
        digest.update((HERE / name).read_text(encoding="utf-8").encode())
    return digest.hexdigest()[:10]


def share_of(categories: list[str], share: str) -> list[str]:
    """Share 2/3 is every third category, starting with the second."""
    part, parts = map(int, share.split("/"))
    return categories[part - 1::parts]


def run(dataset: str, share: str, out: Path, work: Path) -> None:
    from visionops_data.fetch import unpack
    from visionops_data.index import build, check_totals
    from visionops_data.pack import pack
    from visionops_vision.evaluate import run_category

    root, key = unpack(dataset, work), run_key()
    print("Reading every image and mask", flush=True)
    rows = build(dataset, root, root / "split.csv", os.cpu_count())
    check_totals(dataset, rows)
    (out / "runs").mkdir(parents=True, exist_ok=True)
    (out / "files").mkdir(exist_ok=True)
    if share.startswith("1/"):  # one copy is enough
        (out / "files" / f"index-{dataset}.json").write_text(json.dumps({
            "id": dataset, "prepared_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "summary": dataset_report.summary(rows), "images": rows}), encoding="utf-8")
    for category in share_of(DATASETS[dataset]["categories"], share):
        started = time.time()
        pack(out / "files" / f"{dataset}-{category}.zip", root, [r for r in rows if r["category"] == category])
        found = run_category(dataset, category, rows, root, out / "models", key)
        found.update(dataset=dataset, category=category, key=key, seconds=round(time.time() - started),
                     samples=[b64encode(s).decode() for s in found["samples"]])
        (out / "runs" / f"{dataset}-{category}.json").write_text(json.dumps(found), encoding="utf-8")
        scores = ", ".join(f"{r['method']} image AUROC {r['metrics']['image_auroc']:.4f}" for r in found["results"])
        print(f"::notice::{dataset} {category}: {scores} ({found['seconds']} s)", flush=True)


def collect(out: Path) -> list[dict]:
    """Every category exactly once and all from the same code, or no report at all."""
    found = [json.loads((out / "runs" / f"{dataset}-{category}.json").read_text(encoding="utf-8"))
             for dataset, facts in DATASETS.items() for category in facts["categories"]]
    if {f["key"] for f in found} != {run_key()}:
        raise ValueError("These results come from different versions of the code")
    return found


def contact_sheet(found: list[dict]) -> Image.Image:
    """One row per category: the photo, the ground truth and our heatmap."""
    cell, text = 300, 24
    sheet = Image.new("RGB", (3 * (cell + 8) + 8, len(found) * (cell + text + 8) + 8), "white")
    draw = ImageDraw.Draw(sheet)
    for i, f in enumerate(found):
        flagged = next(r["sample"]["flagged"] for r in f["results"] if "sample" in r)
        titles = (f["category"], "ground truth", "heatmap: " + ("flagged" if flagged else "missed"))
        for j, (content, title) in enumerate(zip(f["samples"], titles)):
            picture = Image.open(io.BytesIO(b64decode(content)))
            x, y = 8 + j * (cell + 8), 8 + i * (cell + text + 8)
            sheet.paste(picture, (x + (cell - picture.width) // 2, y + text + (cell - picture.height) // 2))
            draw.text((x, y + 5), title, fill="black", font_size=13)
    return sheet


def report(out: Path, docs: Path, manifest: Path, url: str) -> None:
    """Writes the reports, and gathers the files to publish with a list of their fingerprints."""
    found, key, commit = collect(out), run_key(), os.environ.get("GITHUB_SHA", "local")
    results = [{**r, "commit_sha": commit} for f in found for r in f["results"]]
    files = out / "files"
    # The file an admin loads into the database from the app
    (files / "results.json").write_text(json.dumps({"run": key, "commit_sha": commit, "items": results}),
                                        encoding="utf-8")
    for r in results:
        if r["model"]:  # a release has no folders, so the path becomes one name
            shutil.copyfile(out / "models" / r["model"]["weights_path"],
                            files / r["model"]["weights_path"].replace("/", "-"))
    manifest.write_text(json.dumps({"url": url, "files": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files.iterdir())}}, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    indexes = {name: json.loads((files / f"index-{name}.json").read_text(encoding="utf-8"))["images"]
               for name in DATASETS}
    (docs / "dataset-report.md").write_text(dataset_report.write(indexes, date.today().isoformat()), encoding="utf-8")
    (docs / "model-report.md").write_text(write(results, key, commit, date.today().isoformat()), encoding="utf-8")
    for dataset in DATASETS:
        contact_sheet([f for f in found if f["dataset"] == dataset]).save(docs / f"heatmaps-{dataset}.jpg", quality=82)
        for method in ("PatchCore", "PaDiM"):
            scores = averages([r for r in results if r["dataset"] == dataset and r["method"] == method])
            print(f"::notice::{method} on {dataset}: " + ", ".join(f"{n} {scores[n]:.4f}" for n, _ in COLUMNS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["run", "report"])
    parser.add_argument("--dataset", choices=list(DATASETS))
    parser.add_argument("--share", default="1/1")
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument("--docs", type=Path, default=HERE.parent / "docs")
    parser.add_argument("--url", default="", help="where the files will be published")
    options = parser.parse_args()
    if options.step == "run":
        run(options.dataset, options.share, options.out, options.work)
    else:
        report(options.out, options.docs, HERE / "release.json", options.url)
