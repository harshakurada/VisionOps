"""Anomaly inspection. Every verdict here comes from the fitted model, never from a language model."""
import io
import logging
import uuid
from base64 import b64encode
from typing import Annotated, Literal

from fastapi import APIRouter, Form, Path, Query, Request, Response, UploadFile
from PIL import Image, ImageOps

from visionops_data.store import NotPrepared

from .auth import Admin, AnyUser, own_only
from .errors import Problem
from .routes import NEWEST, db, with_asset_name
from .schemas import RecordId

log = logging.getLogger("visionops")
router = APIRouter()
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000
FORMATS = ("PNG", "JPEG", "BMP", "WEBP")
LIST = "id,created_at,asset_id,source,status,score,threshold,is_anomaly,verdict,heatmap_path,assets(name)"
MODEL = "id,method,category,threshold,weights_path,experiments(dataset,metrics)"


def checked_photo(content: bytes) -> tuple[bytes, bytes]:
    """Refuse anything that is not a usable photo. Returns the model's input and a small copy to keep."""
    if len(content) > MAX_BYTES:
        raise Problem(413, "too_large", "This image is larger than 10 MB. Choose a smaller one.")
    try:
        with Image.open(io.BytesIO(content), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise Problem(422, "invalid", "This image has too many pixels. Use one under 50 megapixels.")
            if min(image.size) < 64:
                raise Problem(422, "invalid", "This image is too small. Use one at least 64 pixels on each side.")
            turned = image.getexif().get(274, 1) != 1
            photo = ImageOps.exif_transpose(image).convert("RGB")  # phones store photos sideways with a tag
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise Problem(422, "invalid", "This file is not a readable PNG, JPEG, BMP or WebP image.") from None
    if turned:
        upright = io.BytesIO()
        photo.save(upright, "PNG", compress_level=1)
        content = upright.getvalue()
    photo.thumbnail((1024, 1024))
    small = io.BytesIO()
    photo.save(small, "JPEG", quality=88)
    return content, small.getvalue()


def active_model(request: Request, category: str) -> dict:
    rows = db(request).select("model_versions", select=MODEL, category=f"eq.{category}", is_active="is.true", limit=1)
    if not rows:
        raise Problem(503, "no_model", f"No fitted model is loaded for {category.replace('_', ' ')}. An admin can "
                                       "load the model results on the Analytics and Research page.")
    return rows[0]


def run_model(request: Request, content: bytes, model: dict, picture: bytes | None = None) -> dict:
    try:
        return request.app.state.inspector(content, model["weights_path"], picture)
    except Exception as error:  # its file may not have downloaded
        log.exception("Vision service failed, request %s", request.state.request_id)
        raise Problem(503, "model_unavailable", "The anomaly model could not be used. Try again in a minute.") from error


def described(model: dict | None) -> dict | None:
    """The model and its measured quality, for showing next to a result."""
    if not model:
        return None
    experiment = model.get("experiments") or {}
    return {"method": model["method"], "category": model["category"], "dataset": experiment.get("dataset"),
            "metrics": experiment.get("metrics") or {}}


def listed(row: dict) -> dict:
    has_map = row.pop("heatmap_path", None)
    return {**with_asset_name(row), "heatmap_url": f"inspections/{row['id']}/file?view=heatmap" if has_map else None}


@router.get("/models")
def models(request: Request, user: AnyUser):
    rows = db(request).select("model_versions", select=MODEL, is_active="is.true", order="category", limit=500)
    return {"items": [described(r) for r in rows]}


@router.post("/experiments/import")
def import_results(request: Request, user: Admin):
    """Copy the measured results and fitted models into the database, and make those models active."""
    try:
        results = request.app.state.research.results()
    except NotPrepared:
        raise Problem(503, "no_results", "The model results could not be loaded. Try again in a minute.") from None
    total = db(request).call("load_results", p_actor=user.id, p_results=results["items"], p_run=results["run"],
                             p_request_id=request.state.request_id)
    return {"run": results["run"], "results": total}


@router.get("/inspections")
def inspections(request: Request, user: AnyUser):
    return {"items": [listed(r) for r in db(request).select(
        "inspections", select=LIST, **own_only(user), **NEWEST)]}


@router.get("/anomalies")
def anomalies(
    request: Request, user: AnyUser,
    inspection_id: Annotated[str | None, Query(pattern=r"^INS-[0-9]{4,12}$")] = None,
    asset_id: Annotated[str | None, Query(pattern=r"^AST-[0-9]{4,12}$")] = None,
):
    """Every unusual area or moment that was found, newest first."""
    filters = {f: f"eq.{v}" for f, v in {"inspection_id": inspection_id, "asset_id": asset_id}.items() if v}
    owner = {f"inspections.{field}": value for field, value in own_only(user).items()}
    rows = db(request).select(
        "anomalies", select="id,inspection_id,asset_id,kind,score,x,y,width,height,area,start_ms,end_ms,created_at,"
                            "assets(name),inspections!inner(verdict)", **filters, **owner, **NEWEST)
    return {"items": [{**with_asset_name(r), "verdict": r.pop("inspections")["verdict"]} for r in rows]}


@router.get("/inspections/{inspection_id}")
def inspection(request: Request, inspection_id: RecordId, user: AnyUser):
    row = db(request).one("inspections", "inspection", id=f"eq.{inspection_id}", **own_only(user),
                          select=f"{LIST},latency_ms,details,error,model_versions({MODEL})")
    model = described(row.pop("model_versions"))
    return {**listed(row), "model": model}


@router.get("/inspections/{inspection_id}/file")
def inspection_file(request: Request, inspection_id: RecordId, user: AnyUser,
                    view: Literal["original", "heatmap"] = "original"):
    row = db(request).one("inspections", "inspection", id=f"eq.{inspection_id}", select="file_path,heatmap_path",
                          **own_only(user))
    name = row["file_path" if view == "original" else "heatmap_path"]
    if not name:
        raise Problem(404, "not_found", "No picture was saved for this inspection.")
    return Response(request.app.state.files.read(name), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400"})


@router.post("/inspections/image", status_code=201)
def inspect_image(
    request: Request, user: AnyUser, file: UploadFile,
    asset_id: Annotated[str, Form(pattern=r"^AST-[0-9]{4,12}$")],
    source: Annotated[Literal["image", "webcam"], Form()] = "image",
):
    content, small = checked_photo(file.file.read(MAX_BYTES + 1))
    asset = db(request).one("assets", "machine", id=f"eq.{asset_id}", select="category")
    model = active_model(request, asset["category"])
    result = run_model(request, content, model)
    name = uuid.uuid4().hex
    heatmap = result.pop("heatmap")
    request.app.state.files.save({f"{name}-original.jpg": small, f"{name}-heatmap.jpg": heatmap})
    new_id = db(request).call("save_inspection", p_actor=user.id, p_request_id=request.state.request_id, p_inspection={
        **result, "asset_id": asset_id, "source": source, "model_version_id": model["id"],
        "file_path": f"{name}-original.jpg", "heatmap_path": f"{name}-heatmap.jpg"})
    return {**inspection(request, new_id, user), "heatmap": b64encode(heatmap).decode()}


@router.post("/dataset-images/{image_id}/inspect")
def inspect_dataset_image(request: Request, user: AnyUser, image_id: Annotated[int, Path(ge=1, le=2**53)]):
    """Check a public test image whose answer is known. Not saved, because it belongs to no machine."""
    row = db(request).one("dataset_images", "image", id=f"eq.{image_id}",
                          select="dataset_id,category,path,split,label,defect_type,mask_path")
    if row["split"] != "test":
        raise Problem(409, "not_a_test_image", "The model was fitted with this image, so checking it proves "
                                               "nothing. Choose a test image.")
    model = active_model(request, row["category"])
    try:
        content, picture = request.app.state.research.test_image(row["dataset_id"], row["path"])
    except NotPrepared:
        raise Problem(503, "dataset_not_prepared", "This image could not be loaded. Try again in a minute.") from None
    result = run_model(request, content, model, picture)
    return {**result, "heatmap": b64encode(result["heatmap"]).decode(), "status": "completed",
            "model": described(model),
            "truth": {"is_anomaly": row["label"] == "anomaly", "defect_type": row["defect_type"],
                      "has_mask": bool(row["mask_path"])}}
