"""Checks videos in the background, one at a time, and saves every result as it comes."""
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from queue import Full, Queue
from statistics import median
from threading import Lock, Thread

from .errors import Problem

log = logging.getLogger("visionops")
MAX_WAITING = 3


@dataclass
class Job:
    inspection_id: str
    path: Path
    temporary: bool  # an uploaded clip is deleted afterwards
    name: str
    weights_path: str
    every_ms: int
    rule: dict | None  # min_score, min_frames and severity, or None for no incident
    segments: list[dict]  # which product is shown when, for replay videos only
    actor: str
    machine: str
    request_id: str


def clock(ms: int) -> str:
    return f"{ms // 60_000}:{ms / 1000 % 60:04.1f}"


def incident_for(job: Job, events: list[dict]) -> dict | None:
    """One incident per video, listing every event that meets the user's conditions."""
    if not job.rule:
        return None
    found = [e for e in events if e["peak_score"] >= job.rule["min_score"] and e["frames"] >= job.rule["min_frames"]]
    if not found:
        return None
    lines = [f"- {clock(e['start_ms'])} to {clock(e['end_ms'])}: {e['frames']} checked frames in a row, "
             f"highest score {e['peak_score']:.2f} at {clock(e['peak_ms'])}" for e in found[:30]]
    return {
        "title": f"Anomaly in recorded video: {job.machine}"[:200], "severity": job.rule["severity"],
        "description": f"Created automatically from {job.inspection_id}, recorded video \"{job.name}\".\n"
                       f"Condition: score of at least {job.rule['min_score']:.2f} in at least "
                       f"{job.rule['min_frames']} checked frames in a row.\n"
                       + "\n".join(lines) + "\nA person should confirm this.",
    }


class VideoWorker:
    def __init__(self, db, files, inspector):
        self._db, self._files, self._inspector = db, files, inspector
        self.on_incident = None  # told about every incident a video creates
        self._queue, self._lock, self._thread = Queue(MAX_WAITING), Lock(), None

    def clean_up(self) -> None:
        """A restart stops running videos, so say so instead of showing them as processing forever."""
        try:
            self._db.call("fail_videos", p_error="The app restarted before this video was finished. Start it again.")
        except Problem as problem:
            log.warning("Unfinished videos were not cleaned up: %s", problem.code)

    def check_space(self) -> None:
        if self._queue.full():
            raise Problem(503, "busy", "Other videos are waiting to be checked. Try again in a few minutes.")

    def submit(self, job: Job) -> None:
        try:
            self._queue.put_nowait(job)
        except Full:
            busy = Problem(503, "busy", "Too many videos were waiting. Try again in a few minutes.")
            self._fail(job, busy.message)
            if job.temporary:
                job.path.unlink(missing_ok=True)
            raise busy from None
        with self._lock:
            if not self._thread:
                self._thread = Thread(target=self._work, daemon=True, name="visionops-video")
                self._thread.start()

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            try:
                self.run(job)
            finally:
                if job.temporary:
                    job.path.unlink(missing_ok=True)
                self._queue.task_done()

    def wait(self) -> None:
        """Until every submitted video is finished. Used by the tests."""
        self._queue.join()

    def _fail(self, job: Job, message: str) -> None:
        try:
            self._db.call("fail_videos", p_error=message, p_id=job.inspection_id)
        except Problem:
            log.error("Could not mark %s as failed", job.inspection_id)

    def run(self, job: Job) -> None:
        from visionops_vision.video import BadVideo

        try:
            self._check(job)
        except (BadVideo, Problem) as error:
            log.error("Video %s failed: %s", job.inspection_id, error)
            self._fail(job, str(error))
        except Exception:
            log.exception("Video %s failed", job.inspection_id)
            self._fail(job, "The anomaly model could not check this video. Try again in a minute.")

    def _check(self, job: Job) -> None:
        from visionops_vision.video import find_events, sampled_frames

        started, frames = time.perf_counter(), []
        for now, content in sampled_frames(job.path, job.every_ms):
            result = self._inspector(content, job.weights_path, None)
            picture, details = result.pop("heatmap"), result["details"]
            frame = {"timestamp_ms": now, "score": result["score"], "is_anomaly": result["is_anomaly"],
                     "latency_ms": result["latency_ms"], "heatmap_path": None, "details": details}
            shown = next((s for s in job.segments if s["start_ms"] <= now < s["end_ms"]), None)
            if shown:
                details["truth"] = {"is_anomaly": shown["is_anomaly"], "defect_type": shown["defect_type"]}
            if result["is_anomaly"]:  # normal frames are not kept, to save space
                frame["heatmap_path"] = f"{job.inspection_id}-{now}.jpg"
                self._files.save({frame["heatmap_path"]: picture})
            self._db.call("save_frame", p_id=job.inspection_id, p_frame=frame)
            frames.append(frame)
        if not frames:
            raise Problem(422, "invalid", "No frame of this video could be read.")
        best, events = max(frames, key=lambda f: f["score"]), find_events(frames)
        incident_id = self._db.call(
            "finish_video", p_actor=job.actor, p_id=job.inspection_id, p_request_id=job.request_id,
            p_incident=incident_for(job, events),
            p_result={"score": best["score"], "threshold": 0.5, "is_anomaly": bool(events),
                      "heatmap_path": best["heatmap_path"],
                      "latency_ms": round(median(f["latency_ms"] for f in frames)),
                      "details": {"events": events, "planned": len(frames),
                                  "processing_ms": round((time.perf_counter() - started) * 1000)}})
        if incident_id and self.on_incident:
            self.on_incident(incident_id, job.inspection_id, best["score"], job.actor, job.request_id)
