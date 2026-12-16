"""Checks the dataset pipeline on tiny generated pictures. No real dataset image is used here."""
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from visionops_data import catalog, images, index, preprocess, report  # noqa: E402
from visionops_data.pack import pack  # noqa: E402
from visionops_data.store import NotPrepared, Release, ResearchFiles  # noqa: E402


def save(path: Path, shade: int, size=(64, 48), defect=0, mode="RGB") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    picture = np.full((size[1], size[0]), shade, dtype=np.uint8)
    if mode == "L":
        picture[:] = 0
        picture[10:20, 10:30] = defect
    Image.fromarray(picture).convert(mode).save(path)


@pytest.fixture
def mvtec(tmp_path, monkeypatch):
    monkeypatch.setitem(catalog.DATASETS["mvtec_ad"], "categories", ["bottle"])
    monkeypatch.setitem(catalog.DATASETS["mvtec_ad"], "expected", {"train": 10, "test": 2})
    for i in range(10):
        save(tmp_path / f"bottle/train/good/{i:03}.png", 100 + i)
    save(tmp_path / "bottle/test/good/000.png", 50)
    save(tmp_path / "bottle/test/crack/000.png", 60)
    save(tmp_path / "bottle/ground_truth/crack/000_mask.png", 0, defect=255, mode="L")
    return tmp_path


@pytest.fixture
def visa(tmp_path, monkeypatch):
    monkeypatch.setitem(catalog.DATASETS["visa"], "categories", ["candle"])
    good, bad, mask = ("candle/Data/Images/Normal/0.JPG", "candle/Data/Images/Anomaly/0.JPG",
                       "candle/Data/Masks/Anomaly/0.png")
    save(tmp_path / good, 50)
    save(tmp_path / bad, 60)
    save(tmp_path / mask, 0, defect=2, mode="L")
    (tmp_path / "candle/image_anno.csv").write_text(
        f'image,label,mask\n{good},normal,\n{bad},"wick,spot",{mask}\n')
    (tmp_path / "split.csv").write_text(
        f"object,split,label,image,mask\ncandle,train,normal,{good},\ncandle,test,anomaly,{bad},{mask}\n")
    return tmp_path


def test_mvtec_labels_come_from_the_folders(mvtec):
    rows = index.build("mvtec_ad", mvtec, workers=1)
    index.check_totals("mvtec_ad", rows)
    bad = next(r for r in rows if r["label"] == "anomaly")
    assert (bad["split"], bad["defect_type"], bad["mask_path"]) == (
        "test", "crack", "bottle/ground_truth/crack/000_mask.png")
    assert bad["mask_share"] == pytest.approx(200 / (64 * 48)) and bad["problems"] == []
    assert (bad["width"], bad["height"]) == (64, 48)


def test_validation_is_stable_and_normal_only(mvtec):
    first, second = (index.build("mvtec_ad", mvtec, workers=1) for _ in range(2))
    held = [r for r in first if r["split"] == "validation"]
    assert len(held) == 2 and [r["split"] for r in first] == [r["split"] for r in second]
    assert all(r["label"] == "normal" and r["official_split"] == "train" for r in held)


def test_copies_stay_on_one_side():
    rows = [{"category": "x", "official_split": "train", "sha256": str(i // 2)} for i in range(20)]
    index.add_validation(rows)
    assert all(a["split"] == b["split"] for a, b in zip(rows[::2], rows[1::2]))
    assert {r["split"] for r in rows} == {"train", "validation"}


def test_wrong_totals_stop_the_pipeline(mvtec):
    (mvtec / "bottle/train/good/000.png").unlink()
    with pytest.raises(ValueError, match="should have"):
        index.check_totals("mvtec_ad", index.build("mvtec_ad", mvtec, workers=1))


def test_visa_labels_and_masks(visa):
    rows = index.build("visa", visa, visa / "split.csv", workers=1)
    bad = next(r for r in rows if r["label"] == "anomaly")
    assert bad["defect_type"] == "wick,spot"
    assert bad["mask_share"] == pytest.approx(200 / (64 * 48))  # class number 2 counts as a defect


def test_visa_files_must_agree(visa):
    text = (visa / "split.csv").read_text().replace("test,anomaly", "test,normal")
    (visa / "split.csv").write_text(text)
    with pytest.raises(ValueError, match="disagree"):
        index.scan_visa(visa, visa / "split.csv")


def test_problems_are_reported(mvtec):
    mask = mvtec / "bottle/ground_truth/crack/000_mask.png"

    def problems():
        return next(r["problems"] for r in index.build("mvtec_ad", mvtec, workers=1) if r["label"] == "anomaly")

    save(mask, 0, size=(32, 32), defect=255, mode="L")
    assert problems() == ["mask and image sizes differ"]
    save(mask, 0, defect=0, mode="L")
    assert problems() == ["mask is empty"]
    mask.unlink()
    assert problems() == ["mask missing or unreadable"]


def test_report_uses_measured_numbers(mvtec):
    rows = index.build("mvtec_ad", mvtec, workers=1)
    text = report.write({"mvtec_ad": rows}, "2026-01-01")
    assert "| bottle | 8 | 2 | 1 | 1 | 1 | 64 x 48 |" in text
    rows[-1]["sha256"] = rows[0]["sha256"]
    assert report.duplicates(rows)["groups"] == 1


def test_palette_masks_use_the_stored_numbers():
    mask = Image.new("P", (4, 4), 0)
    mask.putpalette([0, 0, 0] * 256)  # every number is drawn black
    mask.putpixel((1, 1), 3)
    file = io.BytesIO()
    mask.save(file, "PNG")
    assert np.asarray(images.read_mask(io.BytesIO(file.getvalue()))).sum() == 255


def test_small_defects_survive_shrinking():
    mask = Image.new("L", (1000, 1000), 0)
    mask.putpixel((501, 501), 255)
    assert np.asarray(images.shrink_mask(mask, (100, 100))).max() == 255


def test_preprocessing(mvtec):
    pixels = preprocess.image_array(mvtec / "bottle/test/good/000.png")
    assert pixels.shape == (3, 256, 256) and pixels.dtype == np.float32
    assert pixels[0, 0, 0] == pytest.approx((50 / 255 - 0.485) / 0.229, abs=1e-4)
    mask = preprocess.mask_array(mvtec / "bottle/ground_truth/crack/000_mask.png")
    assert mask.shape == (256, 256) and set(np.unique(mask)) == {0, 1}


def test_overlay_marks_only_the_defect(mvtec):
    picture, mask = mvtec / "bottle/test/crack/000.png", mvtec / "bottle/ground_truth/crack/000_mask.png"
    plain, marked = (np.asarray(Image.open(io.BytesIO(images.render(picture, mask, view, 64)))).astype(int)
                     for view in ("original", "overlay"))
    assert marked[15, 20, 0] > plain[15, 20, 0] + 30
    assert abs(marked[40, 50] - plain[40, 50]).max() < 6


def publish(folder, manifest, **extra):
    """Write a manifest for the files in a folder."""
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()} | extra
    manifest.write_text(json.dumps({"url": "https://files.test/", "files": files}))


def test_published_files(mvtec, tmp_path, monkeypatch):
    rows = index.build("mvtec_ad", mvtec, workers=1)
    shelf, calls = tmp_path / "shelf", []
    pack(shelf / "mvtec_ad-bottle.zip", mvtec, rows)
    (shelf / "results.json").write_text('{"items": []}')
    publish(shelf, tmp_path / "release.json", **{"broken.npz": "0"})

    def download(url, target, sha256):
        calls.append(url)
        content = (shelf / url.removeprefix("https://files.test/")).read_bytes() if "broken" not in url else b"cut"
        target.write_bytes(content)
        if hashlib.sha256(content).hexdigest() != sha256:
            raise ValueError("not the expected file")

    monkeypatch.setattr("visionops_data.store.download", download)
    release = Release(tmp_path / "release.json", tmp_path / "cache")
    files = ResearchFiles(release)
    bad = next(r for r in rows if r["label"] == "anomaly")
    for view in images.VIEWS:
        assert files.picture("mvtec_ad", bad["path"], bad["mask_path"], view, 64)[:2] == b"\xff\xd8"
    assert files.results() == {"items": []} and len(calls) == 2  # each file is fetched once

    # The packed model input gives exactly the same numbers as the original file
    small, _ = files.test_image("mvtec_ad", bad["path"])
    assert (preprocess.image_array(io.BytesIO(small)) == preprocess.image_array(mvtec / bad["path"])).all()
    fitted = next(r for r in rows if r["split"] == "train")
    with pytest.raises(NotPrepared):
        files.test_image("mvtec_ad", fitted["path"])

    for name in ("../release.json", "unknown.zip", "broken.npz"):
        with pytest.raises(NotPrepared):
            release.path(name)
    assert not (tmp_path / "cache/broken.npz").exists()  # a damaged download is never used
    with pytest.raises(NotPrepared):
        Release(tmp_path / "missing.json", tmp_path / "cache").path("results.json")


def test_copy_is_used_only_when_the_publisher_refuses(tmp_path, monkeypatch):
    import httpx

    from visionops_data import fetch

    asked = []

    def refuse(url, target, sha256):
        asked.append((url, sha256))
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("refused", request=request, response=httpx.Response(403, request=request))

    monkeypatch.setattr(fetch, "download", refuse)
    with pytest.raises(httpx.HTTPStatusError):
        fetch.unpack("mvtec_ad", tmp_path)
    facts = fetch.DATASETS["mvtec_ad"]
    assert asked == [(facts["archive_url"], facts["archive_sha256"]), (facts["mirror_url"], facts["archive_sha256"])]
