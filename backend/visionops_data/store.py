"""Reads prepared datasets from the cloud volume for the API."""
import json
from pathlib import Path

from .images import render


class NotPrepared(Exception):
    """The pipeline has not produced this file yet."""


class DatasetStore:
    def __init__(self, root, refresh=lambda: None):
        self._root, self._refresh = Path(root).resolve(), refresh

    def _file(self, *parts: str) -> Path:
        path = self._root.joinpath(*parts).resolve()
        if not path.is_relative_to(self._root):
            raise NotPrepared(path.name)
        if not path.is_file():
            try:
                self._refresh()  # the volume may have been filled after this server started
            except RuntimeError:  # another request is reading a file; a retry will work
                raise NotPrepared(path.name) from None
            if not path.is_file():
                raise NotPrepared(path.name)
        return path

    def index(self, dataset: str) -> dict:
        return json.loads(self._file("index", f"{dataset}.json").read_text(encoding="utf-8"))

    def picture(self, dataset: str, path: str, mask_path: str | None, view: str, size: int) -> bytes:
        mask = self._file(dataset, mask_path) if mask_path and view != "original" else None
        return render(self._file(dataset, path), mask, view, size)
