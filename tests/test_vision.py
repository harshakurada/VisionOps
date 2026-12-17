"""Checks metrics, heatmaps and both detectors on generated data. Real results come from fit.py."""
import hashlib
import io
import json
import sys
from base64 import b64encode
from pathlib import Path
from zipfile import ZipFile

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
from PIL import Image  # noqa: E402
from scipy.ndimage import label  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
import fit  # noqa: E402
from visionops_vision import explain, metrics, report  # noqa: E402


def test_image_metrics_by_hand():
    found = metrics.image_metrics(np.array([0, 0, 1, 1, 1]), np.array([0.1, 0.6, 0.4, 0.7, 0.9]), 0.5)
    assert (found["true_positives"], found["false_positives"], found["false_negatives"],
            found["true_negatives"]) == (2, 1, 1, 1)
    assert found["image_precision"] == found["image_recall"] == found["image_f1"] == pytest.approx(2 / 3)
    assert found["image_auroc"] == pytest.approx(5 / 6)  # 5 of 6 normal-defective pairs are in the right order
    assert found["image_f1_best"] == pytest.approx(6 / 7)


def test_nothing_flagged_gives_zero_not_an_error():
    found = metrics.image_metrics(np.array([0, 1]), np.array([0.1, 0.2]), 5)
    assert found["image_precision"] == found["image_recall"] == found["image_f1"] == 0


def slow_pro(masks, maps, limit=0.3):
    """The definition, followed step by step at every threshold."""
    points = []
    regions = []
    for mask, scores in zip(masks, maps):
        marked, count = label(mask, structure=np.ones((3, 3)))
        regions += [scores[marked == n] for n in range(1, count + 1)]
    for threshold in np.unique(maps)[::-1]:
        points.append(((maps[masks == 0] >= threshold).mean(), np.mean([(r >= threshold).mean() for r in regions])))
    rates, overlaps = np.array([(0, 0), *points]).T
    grid = np.linspace(0, limit, 3001)
    return np.trapezoid(np.interp(grid, rates, overlaps), grid) / limit


def test_pro_matches_its_definition():
    rng = np.random.default_rng(0)
    masks = np.zeros((4, 48, 48), np.uint8)
    masks[0, 5:15, 5:15] = masks[0, 30:33, 30:33] = masks[1, 20:40, 10:12] = 1
    maps = rng.random((4, 48, 48)) + masks * rng.random((4, 48, 48))
    assert metrics.aupro(masks, maps) == pytest.approx(slow_pro(masks, maps), abs=0.005)
    assert metrics.aupro(masks, masks + maps / 100) == pytest.approx(1)
    many = np.zeros((20, 48, 48), np.uint8)
    many[:, 4:44:8, 4:44:8] = 1
    guesses = [metrics.aupro(many, np.random.default_rng(seed).random(many.shape)) for seed in range(40)]
    assert np.mean(guesses) == pytest.approx(0.15, abs=0.01)  # guessing scores half the limit


def test_pro_counts_small_defects_equally():
    masks = np.zeros((1, 40, 40), np.uint8)
    masks[0, :20, :20] = masks[0, 30, 30] = 1
    maps = masks.astype(float)
    maps[0, 30, 30] = -1  # the one-pixel defect is missed completely
    assert metrics.aupro(masks, maps) == pytest.approx(0.5)
    assert metrics.pixel_metrics(masks, maps, 0.5)["pixel_auroc"] > 0.99


def test_display_score_keeps_order_and_threshold():
    scores = explain.display_score(np.array([0, 1, 2, 3, 100]), 2)
    assert scores[0] == 0 and scores[2] == 0.5 and (np.diff(scores) > 0).all() and scores[-1] < 1


def test_regions_and_heatmap():
    scores = np.full((64, 64), 0.5)
    scores[10:20, 30:50], scores[40:42, 5:7] = 3, 2
    first, second = explain.find_regions(scores, 1)
    assert (first["x"], first["y"], first["width"], first["height"]) == (30 / 64, 10 / 64, 20 / 64, 10 / 64)
    assert first["area"] == 200 / 64 ** 2 and first["score"] > second["score"] > 0.5
    picture = np.asarray(explain.heatmap(Image.new("RGB", (128, 96), "grey"), scores, 1, True)).astype(int)
    assert picture.shape == (96, 128, 3)
    assert picture[22, 80].sum() > picture[80, 100].sum() + 150  # the defect is brighter
    normal = np.asarray(explain.heatmap(Image.new("RGB", (64, 64), "grey"), np.full((64, 64), 0.5), 1, False))
    assert normal.max() < 130  # a normal photo stays dark


def test_report():
    row = {"dataset": "visa", "category": "candle", "method": "PatchCore", "metrics": {
        **{name: 0.5 for name, _ in report.COLUMNS}, "image_auroc": 0.987, "latency_ms": 120.4,
        "true_positives": 3, "false_negatives": 1, "false_positives": 2, "true_negatives": 4}}
    text = report.write([row], "key", "abcdef123", "2026-01-01")
    assert "| candle | 98.7 | 50.0 |" in text and "3 flagged, 1 missed" in text and "| 120 |" in text


def test_shares_cover_every_category_once():
    for facts in fit.DATASETS.values():
        for parts in (1, 3, 4):
            shares = [c for part in range(1, parts + 1) for c in fit.share_of(facts["categories"], f"{part}/{parts}")]
            assert sorted(shares) == sorted(facts["categories"])


def test_report_needs_every_category_from_the_same_code(tmp_path):
    out, docs = tmp_path / "out", tmp_path / "docs"
    (out / "runs").mkdir(parents=True)
    docs.mkdir()
    photo = io.BytesIO()
    Image.new("RGB", (300, 200)).save(photo, "JPEG")
    scores = {name: 0.5 for name, _ in report.COLUMNS} | dict.fromkeys(
        ("true_positives", "false_negatives", "false_positives", "true_negatives"), 1)
    (out / "files").mkdir()
    for dataset, facts in fit.DATASETS.items():
        image = {"split": "test", "official_split": "test", "label": "anomaly", "defect_type": "d", "width": 9,
                 "height": 9, "mask_share": 0.1, "bytes": 1, "problems": []}
        (out / "files" / f"index-{dataset}.json").write_text(json.dumps({"images": [
            {**image, "category": c, "sha256": c} for c in facts["categories"]]}))
        for category in facts["categories"]:
            weights = out / "models" / dataset / category / "m.npz"
            weights.parent.mkdir(parents=True)
            weights.write_bytes(category.encode())
            same = {"dataset": dataset, "category": category, "metrics": scores}
            (out / "runs" / f"{dataset}-{category}.json").write_text(json.dumps({
                **same, "key": fit.run_key(), "seconds": 1, "samples": [b64encode(photo.getvalue()).decode()] * 3,
                "results": [{**same, "method": "PatchCore", "sample": {"flagged": True},
                             "model": {"weights_path": f"{dataset}/{category}/m.npz"}},
                            {**same, "method": "PaDiM", "model": None}]}))
    made = out, docs, tmp_path / "release.json", "https://files.test/"
    fit.report(*made)
    listed = json.loads(made[2].read_text())
    assert len(json.loads((out / "files/results.json").read_text())["items"]) == 2 * 27
    assert len(listed["files"]) == 27 + 2 + 1
    assert listed["files"]["visa-candle-m.npz"] == hashlib.sha256(b"candle").hexdigest()
    assert {p.name for p in docs.iterdir()} == {"model-report.md", "dataset-report.md", "heatmaps-mvtec_ad.jpg", "heatmaps-visa.jpg"}

    last = out / "runs" / "visa-candle.json"
    last.write_text(json.dumps({**json.loads(last.read_text()), "key": "older"}))
    with pytest.raises(ValueError, match="different versions"):
        fit.report(*made)
    last.unlink()
    with pytest.raises(FileNotFoundError):
        fit.report(*made)


# The detectors --------------------------------------------------------------

@pytest.fixture(scope="module")
def torch():
    return pytest.importorskip("torch")


@pytest.fixture
def small_networks(torch, monkeypatch):
    """Untrained networks: enough to test the steps without downloading weights."""
    from visionops_vision import detectors

    torch.manual_seed(0)
    original = detectors.Backbone.__init__
    monkeypatch.setattr(detectors.Backbone, "__init__", lambda self, name, stages, weights=None: original(
        self, "resnet18", stages, None))
    return detectors


def picture(seed: int, defect=False) -> np.ndarray:
    image = np.random.default_rng(seed).normal(0, 0.05, (3, 256, 256)).astype(np.float32)
    if defect:
        image[:, 64:128, 160:224] += 3
    return image


def test_coreset_spreads_out(torch):
    from visionops_vision.detectors import greedy_coreset

    centres = torch.tensor([[0.0] * 8, [100.0] * 8, [-100.0] * 8])
    points = centres.repeat_interleave(50, 0) + torch.randn(150, 8, generator=torch.Generator().manual_seed(0))
    chosen = greedy_coreset(points, 3, seed=0)
    assert sorted((chosen // 50).tolist()) == [0, 1, 2]  # one from each group
    assert len(set(greedy_coreset(points, 150, seed=0).tolist())) == 150
    same = torch.ones(20, 8)
    assert len(set(greedy_coreset(same, 5, seed=0).tolist())) == 5


@pytest.mark.parametrize("name", ["PatchCore", "PaDiM"])
def test_detector_finds_and_locates_a_defect(small_networks, name):
    detector = getattr(small_networks, name)()
    detector.fit(np.stack([picture(i) for i in range(12)]))
    normal, _ = detector.predict(picture(100))
    score, found = detector.predict(picture(101, defect=True))
    assert found.shape == (256, 256) and score > 1.5 * normal
    row, column = np.unravel_index(found.argmax(), found.shape)
    assert 50 <= row <= 142 and 146 <= column <= 238


def test_stages_have_the_expected_size(small_networks):
    model = small_networks.PatchCore()
    assert model.features(np.stack([picture(0)])).shape == (1, 128 + 256, 32, 32)
    assert small_networks.PaDiM(None).config["features"] <= 64 + 128 + 256


def test_whole_run_and_live_service(small_networks, tmp_path):
    from visionops_vision import evaluate
    from visionops_vision.service import Inspector

    rows = []
    for split, kind, count in (("train", "good", 8), ("validation", "good", 4), ("test", "good", 3), ("test", "dot", 3)):
        for i in range(count):
            path = f"bottle/{split}/{kind}/{i}.png"
            pixels = np.random.default_rng(len(rows)).normal(128, 6, (80, 80, 3))
            mask = np.zeros((80, 80), np.uint8)
            if kind == "dot":
                pixels[10:30, 40:60], mask[10:30, 40:60] = 255, 255
            for target, content in ((path, pixels.clip(0, 255).astype(np.uint8)), (path + "_mask.png", mask)):
                (tmp_path / target).parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(content).save(tmp_path / target)
            bad = kind == "dot"
            rows.append({"path": path, "category": "bottle", "split": split, "label": "anomaly" if bad else "normal",
                         "mask_path": path + "_mask.png" if bad else None})
    found = evaluate.run_category("mvtec_ad", "bottle", rows, tmp_path, tmp_path / "models", "k")
    json.dumps(found["results"])  # everything must be plain numbers
    patchcore, padim = found["results"]
    assert patchcore["metrics"]["image_auroc"] == 1 and patchcore["metrics"]["pixel_auroc"] > 0.9
    assert padim["model"] is None and len(found["samples"]) == 3

    inspector = Inspector((tmp_path / "models").joinpath)
    weights = patchcore["model"]["weights_path"]
    bad = inspector.inspect((tmp_path / "bottle/test/dot/0.png").read_bytes(), weights)
    json.dumps({k: v for k, v in bad.items() if k != "heatmap"})
    assert bad["is_anomaly"] and bad["score"] > 0.5 and bad["details"]["above_normal"] == 1
    region = bad["details"]["regions"][0]
    assert region["x"] < 50 / 80 < region["x"] + region["width"]
    assert region["y"] < 20 / 80 < region["y"] + region["height"]
    assert Image.open(io.BytesIO(bad["heatmap"])).size == (80, 80)

    # The website checks test images from their packed copies. The verdict must not change at all
    from visionops_data.pack import pack

    pack(tmp_path / "pack.zip", tmp_path, rows)
    with ZipFile(tmp_path / "pack.zip") as packed:
        small, preview = (packed.read(f"{kind}/bottle/test/dot/0.png") for kind in ("input", "preview"))
    same = inspector.inspect(small, weights, preview)
    assert same["details"] == bad["details"] and same["score"] == bad["score"]

    rows[0]["label"] = "anomaly"
    with pytest.raises(ValueError, match="normal images only"):
        evaluate.run_category("mvtec_ad", "bottle", rows, tmp_path, tmp_path / "models", "k")


# Video ----------------------------------------------------------------------

def test_video_frames_come_at_the_chosen_times(tmp_path):
    from make_videos import encode
    from visionops_vision.video import clip_facts, sampled_frames

    shades = [40, 120, 200]  # each shown for 2 seconds
    encode(tmp_path / "v.mp4", [Image.new("RGB", (101, 64), (s, s, s)) for s in shades])
    assert clip_facts(tmp_path / "v.mp4") == {"seconds": pytest.approx(5.9), "frames": 60, "width": 100, "height": 64}
    for every in (500, 1000, 2000):
        frames = list(sampled_frames(tmp_path / "v.mp4", every))
        assert [now for now, _ in frames] == list(range(0, 6000, every))
        for now, content in frames:  # the frame at a change already shows the new picture
            shade = np.asarray(Image.open(io.BytesIO(content)).convert("L")).mean()
            assert shade == pytest.approx(shades[now // 2000], abs=3)
    assert len(list(sampled_frames(tmp_path / "v.mp4", 10_000))) == 1


def test_unusable_videos_are_refused(tmp_path):
    from make_videos import encode
    from visionops_vision.video import BadVideo, clip_facts

    good = tmp_path / "good.mp4"
    encode(good, [Image.new("RGB", (64, 64))])
    cases = {
        "text": b"not a video at all",
        "playlist": b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n",  # must never be followed
        "cut": good.read_bytes()[:400],
        "header only": b"\0\0\0\x18ftypisom" + b"\0" * 50,
        "empty": b"",
    }
    for name, content in cases.items():
        (tmp_path / "bad").write_bytes(content)
        with pytest.raises(BadVideo):
            clip_facts(tmp_path / "bad")
            pytest.fail(name)
    encode(tmp_path / "long.mp4", [Image.new("RGB", (64, 64))] * 31)
    with pytest.raises(BadVideo, match="62 seconds"):
        clip_facts(tmp_path / "long.mp4")


def test_video_events_join_neighbouring_frames():
    from visionops_vision.video import find_events

    flags = [(0, .2), (1, .6), (2, .9), (3, .7), (4, .1), (5, .8)]
    frames = [{"timestamp_ms": s * 1000, "score": score, "is_anomaly": score >= 0.5} for s, score in flags]
    assert find_events(frames) == [
        {"start_ms": 1000, "end_ms": 3000, "peak_ms": 2000, "peak_score": .9, "frames": 3},
        {"start_ms": 5000, "end_ms": 5000, "peak_ms": 5000, "peak_score": .8, "frames": 1}]
    assert find_events([]) == []


def test_replay_video_products_are_chosen_fairly():
    from make_videos import choose

    rows = [{"path": f"{kind}/{i}", "category": "bottle", "split": "test", "label": kind}
            for kind in ("normal", "anomaly") for i in range(20)]
    first = choose(rows, "bottle")
    assert first == choose(rows[::-1], "bottle")  # always the same choice
    assert sum(r["label"] == "anomaly" for r in first) == 6 and len({r["path"] for r in first}) == 12
