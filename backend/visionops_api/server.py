"""Runs the whole backend inside the website's own process. Only this machine can reach it."""
import socket
import tempfile
import time
from pathlib import Path
from threading import Lock, Thread

import uvicorn

from visionops_data.store import Release, ResearchFiles, VideoLibrary
from visionops_knowledge.embedder import Embedder

from .auth import TokenVerifier
from .db import Database
from .files import FileStore
from .llm import Groq
from .main import create_app

MANIFEST = Path(__file__).parents[1] / "release.json"
VIDEOS = MANIFEST.with_name("videos.json")
MODELS = MANIFEST.with_name("models.json")


class LazyInspector:
    """Loads PyTorch at the first inspection, so the website itself starts quickly."""

    def __init__(self, release: Release):
        self._release, self._inspector, self._lock = release, None, Lock()

    def __call__(self, content: bytes, weights_path: str, picture: bytes | None = None) -> dict:
        with self._lock:  # one photo at a time keeps memory low
            if self._inspector is None:
                import torch

                from visionops_vision.service import Inspector

                torch.set_num_threads(2)  # the free server offers at most 2 cores
                self._inspector = Inspector(self._release.model)
            return self._inspector.inspect(content, weights_path, picture)


def build(supabase_url: str, secret_key: str, groq_key: str = ""):
    # Spaces and line breaks are easily picked up while pasting
    supabase_url, secret_key, groq_key = supabase_url.strip().rstrip("/"), secret_key.strip(), groq_key.strip()
    folder = Path(tempfile.gettempdir()) / "visionops-files"
    release = Release(MANIFEST, folder)
    return create_app(
        Database(f"{supabase_url}/rest/v1", secret_key), TokenVerifier(supabase_url), ResearchFiles(release),
        FileStore(supabase_url, secret_key), LazyInspector(release), VideoLibrary(Release(VIDEOS, folder / "videos")),
        Embedder(Release(MODELS, folder / "embedder")), Groq(groq_key) if groq_key else None)


def start(supabase_url: str, secret_key: str, groq_key: str = "") -> str:
    """Starts the API in the background and returns its address."""
    app = build(supabase_url, secret_key, groq_key)
    app.state.worker.clean_up()
    app.state.documents.clean_up()
    app.state.agent.clean_up()
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
    listener = socket.create_server(("127.0.0.1", 0))  # 0 picks any free port
    Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True, name="visionops-api").start()
    deadline = time.monotonic() + 30
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("The backend did not start")
        time.sleep(0.05)
    return f"http://127.0.0.1:{listener.getsockname()[1]}/api/v1"
