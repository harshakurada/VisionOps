"""Makes new manuals searchable in the background, one at a time."""
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock

from visionops_knowledge.embedder import as_text

from .errors import Problem

log = logging.getLogger("visionops")
MAX_WAITING = 4  # including the one being processed
BATCH = 64


def to_embed(title: str, content: str) -> str:
    """The title tells passages from different manuals apart."""
    return f"{title}\n{content}"


class DocumentWorker:
    def __init__(self, db, embedder):
        self._db, self._embedder = db, embedder
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="visionops-documents")
        self._jobs: list[Future] = []
        self._lock = Lock()

    def clean_up(self) -> None:
        """A restart stops unfinished work, so say so instead of showing it as processing forever."""
        try:
            self._db.call("fail_documents", p_error="The app restarted before this was finished. Add the file again.")
        except Problem as problem:
            log.warning("Unfinished documents were not cleaned up: %s", problem.code)

    def check_space(self) -> None:
        with self._lock:
            self._jobs = [job for job in self._jobs if not job.done()]
            if len(self._jobs) >= MAX_WAITING:
                raise Problem(503, "busy", "Other documents are still being processed. Try again in a few minutes.")

    def submit(self, document_id: str, title: str, passages: list[dict]) -> None:
        with self._lock:
            self._jobs.append(self._pool.submit(self.run, document_id, title, passages))

    def wait(self) -> None:
        """Until every submitted document is finished. Used by the tests."""
        for job in list(self._jobs):
            job.result()

    def run(self, document_id: str, title: str, passages: list[dict]) -> None:
        try:
            for start in range(0, len(passages), BATCH):
                part = passages[start:start + BATCH]
                vectors = self._embedder.passages([to_embed(title, p["content"]) for p in part])
                self._db.call("save_chunks", p_id=document_id,
                              p_chunks=[{**p, "embedding": as_text(v)} for p, v in zip(part, vectors)])
            self._db.call("finish_document", p_id=document_id)
        except Exception as error:
            log.exception("Document %s failed", document_id)
            message = (error.message if isinstance(error, Problem)
                       else "The search model could not process this document. Add the file again.")
            try:
                self._db.call("fail_documents", p_error=message, p_id=document_id)
            except Problem:
                log.error("Could not mark %s as failed", document_id)
