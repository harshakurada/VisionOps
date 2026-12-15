"""Endpoints for the public research datasets."""
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response

from visionops_data.catalog import DATASETS
from visionops_data.store import NotPrepared

from .auth import Admin, AnyUser
from .errors import Problem

router = APIRouter()
DatasetId = Annotated[str, Path(pattern=r"^[a-z0-9_]{1,40}$")]
IMAGE = ("id,dataset_id,category,path,filename,split,official_split,label,defect_type,mask_share,"
         "width,height,bytes,sha256,problems")
NOT_PREPARED = Problem(503, "dataset_not_prepared",
                       "The dataset files are not ready. Run the Prepare datasets workflow on GitHub.")


@router.get("/datasets")
def datasets(request: Request, user: AnyUser):
    return {"items": request.app.state.db.select("datasets", order="name")}


@router.post("/datasets/{dataset_id}/load")
def load_dataset(request: Request, dataset_id: DatasetId, user: Admin):
    """Copy the records measured by the pipeline into the database."""
    if dataset_id not in DATASETS:
        raise Problem(404, "not_found", "That dataset does not exist.")
    try:
        index = request.app.state.datasets.index(dataset_id)
    except NotPrepared:
        raise NOT_PREPARED from None
    facts = {key: DATASETS[dataset_id][key] for key in ("name", "license", "license_url", "source_url", "citation")}
    total = request.app.state.db.call(
        "load_dataset", p_actor=user.id, p_images=index["images"], p_request_id=request.state.request_id,
        p_dataset={**facts, "id": dataset_id, "summary": index["summary"], "prepared_at": index["prepared_at"]},
    )
    return {"id": dataset_id, "images": total}


@router.get("/datasets/{dataset_id}/stats")
def dataset_stats(request: Request, dataset_id: DatasetId, user: AnyUser):
    return {"items": request.app.state.db.select(
        "dataset_stats", select="category,split,label,defect_type,images", dataset_id=f"eq.{dataset_id}",
        order="category,split,label,defect_type", limit=1000)}


@router.get("/datasets/{dataset_id}/images")
def dataset_images(
    request: Request, dataset_id: DatasetId, user: AnyUser,
    category: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,60}$")] = None,
    split: Literal["train", "validation", "test"] | None = None,
    label: Literal["normal", "anomaly"] | None = None,
    defect_type: Annotated[str | None, Query(max_length=300)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    wanted = {"category": category, "split": split, "label": label, "defect_type": defect_type}
    filters = {field: f"eq.{value}" for field, value in wanted.items() if value}
    return request.app.state.db.page("dataset_images", select=IMAGE, dataset_id=f"eq.{dataset_id}",
                                     order="category,path", limit=limit, offset=offset, **filters)


@router.get("/dataset-images/{image_id}/file")
def dataset_image_file(
    request: Request, user: AnyUser,
    image_id: Annotated[int, Path(ge=1, le=2**53)],
    view: Literal["original", "mask", "overlay"] = "original",
    size: Annotated[int, Query(ge=64, le=1024)] = 512,
):
    row = request.app.state.db.one("dataset_images", "image", id=f"eq.{image_id}",
                                   select="dataset_id,path,label,mask_path")
    if view != "original" and row["label"] == "anomaly" and not row["mask_path"]:
        raise Problem(404, "no_mask", "The dataset has no ground-truth mask for this image.")
    try:
        content = request.app.state.datasets.picture(row["dataset_id"], row["path"], row["mask_path"], view, size)
    except NotPrepared:
        raise NOT_PREPARED from None
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
