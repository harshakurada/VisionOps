"""Fits and evaluates the anomaly models inside Modal. Run by .github/workflows/models.yml.

Finished categories are kept on the models volume, so a repeated run only does what is missing.
"""
import modal

from visionops_vision.cloud import image

app = modal.App("visionops-train", image=image)
datasets = modal.Volume.from_name("visionops-datasets")
models = modal.Volume.from_name("visionops-models", create_if_missing=True)
THREADS = 8
# A change to any of these changes the results, so it starts a new run
SOURCES = ["visionops_vision/detectors.py", "visionops_vision/metrics.py", "visionops_vision/evaluate.py",
           "visionops_data/preprocess.py"]


@app.function(volumes={"/data": datasets.with_mount_options(read_only=True), "/models": models},
              cpu=THREADS, memory=16384, timeout=2 * 3600, retries=1, max_containers=9)
def fit(dataset: str, category: str, key: str) -> dict:
    import json
    import time
    from base64 import b64encode
    from pathlib import Path

    import torch

    from visionops_vision.evaluate import run_category

    done = Path(f"/models/runs/{key}/{dataset}-{category}.json")
    if done.exists():
        return json.loads(done.read_text())
    started = time.time()
    torch.set_num_threads(THREADS)  # the machine shows more cores than this job may use
    rows = json.loads(Path(f"/data/index/{dataset}.json").read_text(encoding="utf-8"))["images"]
    found = run_category(dataset, category, rows, Path("/data") / dataset, Path("/models"), key)
    found["samples"] = [b64encode(s).decode() for s in found["samples"]]
    found["seconds"] = round(time.time() - started)
    done.parent.mkdir(parents=True, exist_ok=True)
    done.write_text(json.dumps(found))
    models.commit()
    return found


@app.function(volumes={"/models": models})
def publish(results: dict) -> None:
    """The file an admin loads into the database from the app."""
    import json
    from pathlib import Path

    Path("/models/results.json").write_text(json.dumps(results))
    models.commit()


@app.local_entrypoint()
def main():
    """Runs on GitHub's machine: starts the jobs and writes the report into docs/."""
    import hashlib
    import io
    import os
    from base64 import b64decode
    from datetime import date
    from pathlib import Path

    from PIL import Image, ImageDraw

    from visionops_data.catalog import DATASETS
    from visionops_vision.report import COLUMNS, averages, write

    here = Path(__file__).parent
    digest = hashlib.sha256()
    for name in SOURCES:
        digest.update((here / name).read_text(encoding="utf-8").encode())
    key = digest.hexdigest()[:10]
    commit = os.environ.get("GITHUB_SHA", "local")

    jobs = [(dataset, category, key) for dataset, facts in DATASETS.items() for category in facts["categories"]]
    found = list(fit.starmap(jobs))
    results = [{**r, "commit_sha": commit} for f in found for r in f["results"]]
    publish.remote({"run": key, "commit_sha": commit, "items": results})

    docs = here.parent / "docs"
    (docs / "model-report.md").write_text(write(results, key, commit, date.today().isoformat()), encoding="utf-8")
    cell, text = 300, 24
    for dataset in DATASETS:
        mine = [(job[1], f) for job, f in zip(jobs, found) if job[0] == dataset]
        sheet = Image.new("RGB", (3 * (cell + 8) + 8, len(mine) * (cell + text + 8) + 8), "white")
        draw = ImageDraw.Draw(sheet)
        for i, (category, f) in enumerate(mine):
            flagged = next(r["sample"]["flagged"] for r in f["results"] if "sample" in r)
            titles = (category, "ground truth", "heatmap: " + ("flagged" if flagged else "missed"))
            for j, (content, title) in enumerate(zip(f["samples"], titles)):
                picture = Image.open(io.BytesIO(b64decode(content)))
                x, y = 8 + j * (cell + 8), 8 + i * (cell + text + 8)
                sheet.paste(picture, (x + (cell - picture.width) // 2, y + text + (cell - picture.height) // 2))
                draw.text((x, y + 5), title, fill="black", font_size=13)
        sheet.save(docs / f"heatmaps-{dataset}.jpg", quality=82)
        for method in ("PatchCore", "PaDiM"):
            scores = averages([r for r in results if r["dataset"] == dataset and r["method"] == method])
            print(f"::notice::{method} on {dataset}: " + ", ".join(f"{n} {scores[n]:.4f}" for n, _ in COLUMNS))
    print(f"::notice::Run {key}: {sum(f['seconds'] for f in found) / 3600:.2f} container hours in total, "
          f"longest job {max(f['seconds'] for f in found)} s")
