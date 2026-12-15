"""Visual Inspection: check one uploaded photo."""
import streamlit as st

from visionops.components import asset_picker, check_image, empty_state, page_header, run_inspection, section
from visionops.config import IMAGE_TYPES, MAX_IMAGE_MB
from visionops.data import get_provider

provider = get_provider()
page_header("Visual Inspection", "Upload a product photo and check it for anomalies.")

left, right = st.columns([1, 1.3])
with left:
    section("Image")
    asset = asset_picker("image")
    upload = st.file_uploader("Product photo", type=IMAGE_TYPES, max_upload_size=MAX_IMAGE_MB)
    problem = check_image(upload.getvalue()) if upload else None
    if problem:
        st.error(problem)
    run_slot = st.container()

with right:
    section("Preview and result")
    if upload and not problem:
        st.image(upload, caption=upload.name)
    else:
        empty_state("No image selected", "Choose a photo to preview it here.", ":material/image:")
    result_slot = st.container()

if upload and not problem:
    with run_slot:
        run_inspection(
            lambda: provider.inspect_image(upload.name, upload.getvalue(), upload.type, asset["id"], "image"),
            ready=asset is not None, key="image", result_slot=result_slot,
        )
