"""Visual Inspection: check an uploaded photo, or a public test image whose answer is known."""
import streamlit as st

from visionops.components import (
    asset_picker, check_image, empty_state, inspection_result, load, page_header, run_inspection, section,
)
from visionops.config import CATEGORIES, DATASETS, IMAGE_TYPES, MAX_IMAGE_MB, label
from visionops.data import get_provider

SOURCES = ["Upload a photo", "Use a dataset test image"]
KINDS = {"anomaly": "Defective", "normal": "Normal"}
provider = get_provider()


def preview(content: bytes | None, caption: str = "") -> None:
    section("Preview")
    if content:
        st.image(content, caption=caption)
    else:
        empty_state("No image selected", "Choose a photo to preview it here.", ":material/image:")


def uploaded() -> None:
    left, right = st.columns([1, 1.3])
    with left:
        section("Image")
        asset = asset_picker("image")
        upload = st.file_uploader("Product photo", type=IMAGE_TYPES, max_upload_size=MAX_IMAGE_MB)
        problem = check_image(upload.getvalue()) if upload else None
        if problem:
            st.error(problem)
        result = None
        if upload and not problem:
            result = run_inspection(
                lambda: provider.inspect_image(upload.name, upload.getvalue(), upload.type, asset["id"], "image"),
                ready=asset is not None, key="image", signature=f"{upload.file_id} {asset and asset['id']}",
            )
    if result:
        section("Result")
        inspection_result(result, upload.getvalue())
    else:
        with right:
            preview(upload.getvalue() if upload and not problem else None, upload.name if upload else "")


def from_dataset() -> None:
    """The dataset knows the right answer, so the page can say when the model is wrong."""
    left, right = st.columns([1, 1.3])
    with left:
        section("Test image")
        dataset = st.selectbox("Dataset", DATASETS, format_func=lambda d: d["name"])
        category = st.selectbox("Category", CATEGORIES[dataset["name"]], format_func=label)
        kind = st.selectbox("Label", list(KINDS), format_func=KINDS.get)
        query = dict(category=category, split="test", label=kind)
        total = load(lambda: provider.dataset_images(dataset["id"], limit=1, **query), "total", "Loading")["total"]
        if not total:
            empty_state("No records", "Load this dataset on the Datasets page first.")
            return
        number = st.number_input(f"Image (1 to {total})", 1, total, key=f"n_{dataset['id']}_{category}_{kind}")
        row = load(lambda: provider.dataset_images(dataset["id"], limit=1, offset=number - 1, **query),
                   "dataset_image", "Loading the image")["items"][0]
        result = run_inspection(lambda: provider.inspect_dataset_image(row["id"]), ready=True, key="dataset",
                                signature=str(row["id"]))
    original = load(lambda: provider.dataset_picture(row["id"], "original", 1024), "original", "Loading the image")
    if result:
        truth = load(lambda: provider.dataset_picture(row["id"], "overlay", 1024), "truth", "Loading the image") \
            if result["truth"]["has_mask"] else None
        section("Result")
        inspection_result(result, original, truth)
        st.caption("Test image results are not saved, because the image belongs to no machine.")
    else:
        with right:
            preview(original, f"{row['filename']}: {label(row['defect_type']) if row['defect_type'] else 'Normal'}")


page_header("Visual Inspection", "Check a product photo for anomalies and see where they are.")
source = SOURCES[0]
if provider.live:
    source = st.segmented_control("Source", SOURCES, default=SOURCES[0], required=True, label_visibility="collapsed")
uploaded() if source == SOURCES[0] else from_dataset()
