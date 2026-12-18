"""The published research files: fitted models, results and dataset previews.

The Fit models workflow puts them in a GitHub release and writes their fingerprints to backend/release.json.
Each file is downloaded when first needed, so the server starts quickly.
"""
import io
import json
import logging
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

import httpx

from .fetch import download
from .images import render

log = logging.getLogger("visionops")


class NotPrepared(Exception):
    """The file was not published, or cannot be downloaded right now."""


class Release:
    def __init__(self, manifest: Path, folder: Path):
        found = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {"url": "", "files": {}}
        self._url, self._files, self._folder = found["url"], found["files"], folder
        self._lock = Lock()

    def path(self, name: str) -> Path:
        """Where the file is on this machine. Only names listed in the manifest are ever used."""
        if name not in self._files:
            raise NotPrepared(name)
        path = self._folder / name
        if not path.is_file():
            with self._lock:
                if not path.is_file():  # another request may have fetched it meanwhile
                    path.parent.mkdir(parents=True, exist_ok=True)
                    part = path.with_name(f"{path.name}.part")
                    try:
                        download(self._url + name, part, self._files[name])
                    except (httpx.HTTPError, ValueError) as error:
                        log.error("Could not download %s: %s", name, error)
                        raise NotPrepared(name) from None
                    part.replace(path)
        return path

    def model(self, weights_path: str) -> Path:
        return self.path(weights_path.replace("/", "-"))


class ResearchFiles:
    """Reads results, image records and pictures from a release."""

    def __init__(self, release: Release):
        self._release = release

    def results(self) -> dict:
        return json.loads(self._release.path("results.json").read_text(encoding="utf-8"))

    def index(self, dataset: str) -> dict:
        return json.loads(self._release.path(f"index-{dataset}.json").read_text(encoding="utf-8"))

    def _member(self, dataset: str, kind: str, path: str) -> bytes:
        with ZipFile(self._release.path(f"{dataset}-{path.split('/')[0]}.zip")) as pack:
            try:
                return pack.read(f"{kind}/{path}")
            except KeyError:
                raise NotPrepared(path) from None

    def picture(self, dataset: str, path: str, mask_path: str | None, view: str, size: int) -> bytes:
        mask = self._member(dataset, "mask", mask_path) if mask_path and view != "original" else None
        return render(io.BytesIO(self._member(dataset, "preview", path)), mask and io.BytesIO(mask), view, size)

    def test_image(self, dataset: str, path: str) -> tuple[bytes, bytes]:
        """The exact model input of a test image, and a larger preview to draw the heatmap on."""
        return self._member(dataset, "input", path), self._member(dataset, "preview", path)


class VideoLibrary:
    """Replay videos made from public test images by backend/make_videos.py."""

    def __init__(self, release: Release):
        self._release = release

    def items(self) -> list[dict]:
        return json.loads(self._release.path("videos.json").read_text(encoding="utf-8"))["items"]

    def path(self, video_id: str) -> Path:
        return self._release.path(f"{video_id}.mp4")
