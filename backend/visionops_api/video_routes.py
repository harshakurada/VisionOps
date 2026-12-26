"""Recorded video and live camera frames. Both use the same model as photos."""
import tempfile
from base64 import b64encode
from pathlib import Path as File
from typing import Annotated

from fastapi import APIRouter, Form, Path, Request, Response, UploadFile

from visionops_data.store import NotPrepared

from .auth import AnyUser, own_only
from .errors import Problem
from .inspection_routes import MAX_BYTES, active_model, checked_photo, described, run_model
from .routes import db
from .schemas import RecordId, Severity
from .video_worker import Job

router = APIRouter()
MAX_VIDEO_BYTES = 50 * 1024 * 1024
AssetId = Annotated[str, Form(pattern=r"^AST-[0-9]{4,12}$")]
VideoId = Annotated[str, Path(pattern=r"^[a-z0-9_-]{1,80}$")]
FRAME = "timestamp_ms,score,is_anomaly,latency_ms,heatmap_path,details"


def library(request: Request) -> list[dict]:
    try:
        return request.app.state.videos.items()
    except NotPrepared:
        raise Problem(503, "no_videos", "The replay videos could not be loaded. Try again in a minute.") from None


def replay(request: Request, video_id: str) -> tuple[dict, File]:
    video = next((v for v in library(request) if v["id"] == video_id), None)
    if not video:
        raise Problem(404, "not_found", "That replay video does not exist.")
    try:
        return video, request.app.state.videos.path(video_id)
    except NotPrepared:
        raise Problem(503, "no_videos", "This replay video could not be loaded. Try again in a minute.") from None


def keep(upload: UploadFile) -> File:
    """Copy the upload to the server's disk in small pieces, and stop if it is too large."""
    with tempfile.NamedTemporaryFile(prefix="visionops-", suffix=".video", delete=False) as target:
        size = 0
        while piece := upload.file.read(1 << 20):
            size += len(piece)
            if size > MAX_VIDEO_BYTES:
                break
            target.write(piece)
    path = File(target.name)
    if size > MAX_VIDEO_BYTES:
        path.unlink()
        raise Problem(413, "too_large", "This video is larger than 50 MB. Choose a smaller one.")
    return path


@router.get("/videos")
def videos(request: Request, user: AnyUser):
    """Replay videos made from public test images. They were not filmed in a factory."""
    return {"items": library(request)}


@router.get("/videos/{video_id}/file")
def video_file(request: Request, video_id: VideoId, user: AnyUser):
    return Response(replay(request, video_id)[1].read_bytes(), media_type="video/mp4",
                    headers={"Cache-Control": "private, max-age=86400"})


@router.post("/inspections/video", status_code=202)
def inspect_video(
    request: Request, user: AnyUser, asset_id: AssetId, file: UploadFile | None = None,
    video_id: Annotated[str | None, Form(pattern=r"^[a-z0-9_-]{1,80}$")] = None,
    every_seconds: Annotated[float, Form(ge=0.5, le=10)] = 1,
    create_incident: Annotated[bool, Form()] = False,
    min_score: Annotated[float, Form(ge=0.5, le=1)] = 0.5,
    min_frames: Annotated[int, Form(ge=1, le=10)] = 2,
    severity: Annotated[Severity, Form()] = "medium",
):
    """Starts the check and returns straight away. Follow it with GET /inspections/{id}."""
    from visionops_vision.video import BadVideo, clip_facts

    if (file is None) == (video_id is None):
        raise Problem(422, "invalid", "Send either a video file or the ID of a replay video.")
    worker = request.app.state.worker
    worker.check_space()
    asset = db(request).one("assets", "machine", id=f"eq.{asset_id}", select="name,category")
    model = active_model(request, asset["category"])
    if video_id:
        video, path = replay(request, video_id)
        if video["category"] != asset["category"]:
            raise Problem(409, "wrong_category", "This replay video shows a different product from the one this "
                                                 "machine makes.")
        name, segments = video["title"], video["segments"]
    else:
        path, name, segments = keep(file), (file.filename or "video")[:120], []
    submitted = False
    try:
        facts = clip_facts(path)
        rule = {"min_score": min_score, "min_frames": min_frames, "severity": severity} if create_incident else None
        every_ms = round(every_seconds * 1000)
        new_id = db(request).call(
            "start_video", p_actor=user.id, p_asset_id=asset_id, p_model_version_id=model["id"],
            p_request_id=request.state.request_id,
            p_details={"video": name, "replay": video_id, "clip": facts, "every_ms": every_ms, "rule": rule,
                       "planned": int(facts["seconds"] * 1000 // every_ms) + 1})
        submitted = True
        worker.submit(Job(new_id, path, file is not None, name, model["weights_path"], every_ms, rule, segments,
                          user.id, asset["name"], request.state.request_id))
    except BadVideo as error:
        raise Problem(422, "invalid", str(error)) from None
    finally:
        if file is not None and not submitted:
            path.unlink(missing_ok=True)
    return {"id": new_id, "status": "processing"}


def check_owner(request: Request, inspection_id: str, user) -> None:
    db(request).one("inspections", "inspection", id=f"eq.{inspection_id}", select="id", **own_only(user))


@router.get("/inspections/{inspection_id}/frames")
def frames(request: Request, inspection_id: RecordId, user: AnyUser):
    check_owner(request, inspection_id, user)
    rows = db(request).select("inspection_frames", select=FRAME, inspection_id=f"eq.{inspection_id}",
                              order="timestamp_ms", limit=500)
    return {"items": [{"has_picture": bool(row.pop("heatmap_path")), **row} for row in rows]}


@router.get("/inspections/{inspection_id}/frames/{timestamp_ms}/file")
def frame_file(request: Request, inspection_id: RecordId, user: AnyUser,
               timestamp_ms: Annotated[int, Path(ge=0, le=600_000)]):
    check_owner(request, inspection_id, user)
    row = db(request).one("inspection_frames", "frame", inspection_id=f"eq.{inspection_id}",
                          timestamp_ms=f"eq.{timestamp_ms}", select="heatmap_path")
    if not row["heatmap_path"]:
        raise Problem(404, "not_found", "No picture was saved for this frame, because it looked normal.")
    return Response(request.app.state.files.read(row["heatmap_path"]), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400"})


@router.post("/inspections/check")
def check_frame(request: Request, user: AnyUser, file: UploadFile, asset_id: AssetId):
    """One live camera frame. Nothing is saved."""
    content, _ = checked_photo(file.file.read(MAX_BYTES + 1))
    asset = db(request).one("assets", "machine", id=f"eq.{asset_id}", select="category")
    model = active_model(request, asset["category"])
    result = run_model(request, content, model)
    return {**result, "heatmap": b64encode(result["heatmap"]).decode(), "status": "completed",
            "model": described(model)}
