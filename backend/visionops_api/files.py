"""Reads and writes private files on a Modal volume."""
from pathlib import Path
from threading import Lock

from .errors import Problem


class FileStore:
    def __init__(self, root, refresh=lambda: None, commit=lambda: None):
        self._root, self._refresh, self._commit = Path(root).resolve(), refresh, commit
        self._lock = Lock()  # a refresh during a write could lose the new file

    def _path(self, name: str) -> Path:
        path = (self._root / name).resolve()
        if not path.is_relative_to(self._root):
            raise Problem(404, "not_found", "That file does not exist.")
        return path

    def save(self, contents: dict[str, bytes]) -> None:
        with self._lock:
            for name, content in contents.items():
                path = self._path(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            self._commit()

    def read(self, name: str) -> bytes:
        path = self._path(name)
        if not path.is_file():
            try:
                with self._lock:
                    self._refresh()  # another server may have written it
            except RuntimeError:  # the volume is busy
                raise Problem(503, "file_busy", "The file is not ready yet. Try again.") from None
            if not path.is_file():
                raise Problem(404, "not_found", "That file does not exist.")
        return path.read_bytes()
