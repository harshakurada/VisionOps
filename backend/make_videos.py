"""Makes one replay video per product category from public test images, checks each with the fitted model,
and writes docs/video-report.md. Runs on GitHub's machines: see .github/workflows/videos.yml.

These are replays: a still test image is shown for two seconds, then the next. Nothing was filmed. The right
answer is known at every moment, which no free factory footage offers.
"""
import argparse
import hashlib
import io
import json
import os
import random
from datetime import date
from fractions import Fraction
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import av
from PIL import Image

from visionops_data.catalog import DATASETS
from visionops_data.report import table
from visionops_data.store import Release, ResearchFiles

HERE = Path(__file__).parent
EACH, HOLD_MS, FPS = 6, 2000, 10


def choose(rows: list[dict], category: str) -> list[dict]:
    """Six normal and six defective test images in a fixed random order, picked without looking at results."""
    draw = random.Random(f"visionops {category}")
    test = sorted((r for r in rows if r["category"] == category and r["split"] == "test"), key=lambda r: r["path"])
    chosen = [r for kind in ("normal", "anomaly") for r in draw.sample([r for r in test if r["label"] == kind], EACH)]
    draw.shuffle(chosen)
    return chosen


def encode(target: Path, pictures: list[Image.Image]) -> None:
    size = tuple(side // 2 * 2 for side in pictures[0].size)  # the format needs even sides
    repeat = HOLD_MS * FPS // 1000
    with av.open(str(target), "w", options={"movflags": "faststart"}) as container:
        stream = container.add_stream("libx264", rate=FPS, options={"crf": "18"})
        settings = stream.codec_context
        settings.width, settings.height = size
        settings.pix_fmt, settings.gop_size = "yuv420p", repeat  # a full picture at every change, so jumps are exact
        count = 0
        for picture in pictures:
            image = picture.convert("RGB").resize(size, Image.Resampling.BILINEAR)
            for _ in range(repeat):
                frame = av.VideoFrame.from_image(image)
                frame.pts, frame.time_base = count, Fraction(1, FPS)
                container.mux(stream.encode(frame))
                count += 1
        container.mux(stream.encode())


def make(out: Path, release: Release) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    research, items = ResearchFiles(release), []
    for dataset, facts in DATASETS.items():
        rows = research.index(dataset)["images"]
        for category in facts["categories"]:
            chosen = choose(rows, category)
            with ZipFile(release.path(f"{dataset}-{category}.zip")) as pack:
                pictures = [Image.open(io.BytesIO(pack.read(f"preview/{r['path']}"))) for r in chosen]
                name = f"{dataset}-{category}"
                encode(out / f"{name}.mp4", pictures)
            items.append({
                "id": name, "dataset": dataset, "category": category, "seconds": len(chosen) * HOLD_MS / 1000,
                "title": f"Replay of {facts['name']} test images: {category.replace('_', ' ')}",
                "credit": f"{facts['citation']} {facts['license']}, resized and joined into a video by us.",
                "segments": [{"start_ms": i * HOLD_MS, "end_ms": (i + 1) * HOLD_MS, "path": r["path"],
                              "is_anomaly": r["label"] == "anomaly", "defect_type": r["defect_type"]}
                             for i, r in enumerate(chosen)]})
    (out / "videos.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    return items


def measure(out: Path, items: list[dict], release: Release) -> list[dict]:
    """The verdict on each product in the video, and on the same test image without video compression."""
    from visionops_vision.service import Inspector
    from visionops_vision.video import sampled_frames

    research, inspector = ResearchFiles(release), Inspector(release.model)
    weights = {(r["dataset"], r["category"]): r["model"]["weights_path"] for r in research.results()["items"]
               if r["model"]}
    measured = []
    for item in items:
        path = weights[item["dataset"], item["category"]]
        frames = list(sampled_frames(out / f"{item['id']}.mp4", HOLD_MS))
        if [now for now, _ in frames] != [s["start_ms"] for s in item["segments"]]:
            raise ValueError(f"{item['id']}: frames came at {[now for now, _ in frames]}")
        video = [inspector.inspect(content, path) for _, content in frames]
        still = [inspector.inspect(research.test_image(item["dataset"], s["path"])[0], path)["is_anomaly"]
                 for s in item["segments"]]
        truth, found = [s["is_anomaly"] for s in item["segments"]], [v["is_anomaly"] for v in video]
        measured.append({
            "dataset": item["dataset"], "category": item["category"], "count": len(truth),
            "caught": sum(t and f for t, f in zip(truth, found)), "defective": sum(truth),
            "false_alarms": sum(f and not t for t, f in zip(truth, found)), "normal": len(truth) - sum(truth),
            "same": sum(a == b for a, b in zip(found, still)), "latency": median(v["latency_ms"] for v in video)})
        print(measured[-1], flush=True)
    return measured


def report(measured: list[dict], commit: str) -> str:
    def total(name: str) -> int:
        return sum(m[name] for m in measured)

    def line(m: dict) -> list:
        return [DATASETS[m["dataset"]]["name"], m["category"], f"{m['caught']} of {m['defective']}",
                f"{m['false_alarms']} of {m['normal']}", f"{m['same']} of {m['count']}", f"{m['latency']:.0f}"]

    return "\n".join([
        "# Replay video report", "",
        f"Generated by `backend/make_videos.py` on {date.today().isoformat()}, from commit `{commit[:7]}`. "
        "Every number was measured with the fitted PatchCore models.", "",
        f"There is one video for each of the {len(measured)} product categories. Each shows {EACH} normal and {EACH} "
        f"defective public test images, {HOLD_MS // 1000} seconds each, picked at random before any result was seen. "
        "**These are replays of still images. They were not filmed, and they are not a live factory feed.** They "
        "test the video pipeline, not how the model copes with motion blur, changing light or a moving camera.", "",
        f"- Defective products flagged: **{total('caught')} of {total('defective')}**",
        f"- Normal products flagged by mistake: **{total('false_alarms')} of {total('normal')}**",
        f"- Same verdict as on the original test image: **{total('same')} of {total('count')}**. The rest changed "
        "because a video holds a smaller, compressed copy of the image.", "",
        f"{2 * EACH} products per category are too few to compare categories. Use [model-report.md](model-report.md) "
        "for that. Latency is the model's time for one frame on GitHub's machine, in milliseconds (median).", "",
        table(["Dataset", "Category", "Defects flagged", "False alarms", "Same as still image", "Latency (ms)"],
              [line(m) for m in measured]), "",
        *(f"{facts['citation']} {facts['license']}, resized and joined into videos by us.\n"
          for facts in DATASETS.values())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--url", required=True, help="where the videos will be published")
    options = parser.parse_args()
    published = Release(HERE / "release.json", options.work)
    made = make(options.out, published)
    text = report(measure(options.out, made, published), os.environ.get("GITHUB_SHA", "local"))
    (HERE.parent / "docs" / "video-report.md").write_text(text, encoding="utf-8", newline="\n")
    (HERE / "videos.json").write_text(json.dumps({"url": options.url, "files": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(options.out.iterdir())}}, indent=1) + "\n",
        encoding="utf-8", newline="\n")
