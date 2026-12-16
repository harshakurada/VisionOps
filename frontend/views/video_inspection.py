"""Video Inspection: check frames sampled from a short clip."""
import streamlit as st

from visionops.components import (
    asset_picker, empty_state, inspection_result, page_header, run_inspection, section,
)
from visionops.config import MAX_UPLOAD_MB, MAX_VIDEO_SECONDS, VIDEO_TYPES
from visionops.data import get_provider

provider = get_provider()
page_header("Video Inspection", "Upload a short clip. Frames are sampled and checked one by one.")

left, right = st.columns([1, 1.3])
with left:
    section("Video")
    asset = asset_picker("video")
    upload = st.file_uploader(
        "Video clip", type=VIDEO_TYPES, max_upload_size=MAX_UPLOAD_MB,
        help=f"Up to {MAX_VIDEO_SECONDS} seconds. The server will check the length.",
    )
    run_slot = st.container()

with right:
    section("Preview")
    if upload:
        st.video(upload)
    else:
        empty_state("No video selected", "Choose a clip to preview it here.", ":material/movie:")

if upload:
    with run_slot:
        result = run_inspection(
            lambda: provider.inspect_video(upload.name, upload.getvalue(), upload.type, asset["id"]),
            ready=asset is not None, key="video", signature=f"{upload.file_id} {asset and asset['id']}",
        )
    if result:
        inspection_result(result)
