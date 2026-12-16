"""Webcam Inspection: check a snapshot from the browser camera."""
import streamlit as st

from visionops.components import (
    asset_picker, check_image, empty_state, inspection_result, page_header, run_inspection, section,
)
from visionops.data import get_provider

provider = get_provider()
page_header("Webcam Inspection", "Take a snapshot with your camera and check it for anomalies.")

left, right = st.columns([1, 1.3])
with left:
    section("Camera")
    asset = asset_picker("webcam")
    camera_on = st.toggle("Turn on camera", help="Your browser will ask for permission.")
    st.caption("This checks single snapshots, not live video. Fill the frame with the product, in even light.")
    run_slot = st.container()

photo = None
with right:
    section("Snapshot")
    if camera_on:
        photo = st.camera_input("Snapshot", label_visibility="collapsed")
    else:
        empty_state("Camera is off", "Turn it on to take a snapshot.", ":material/no_photography:")

if photo:
    if problem := check_image(photo.getvalue()):
        run_slot.error(problem)
    else:
        with run_slot:
            result = run_inspection(
                lambda: provider.inspect_image(photo.name, photo.getvalue(), photo.type, asset["id"], "webcam"),
                ready=asset is not None, key="webcam", signature=f"{photo.file_id} {asset and asset['id']}",
            )
        if result:
            section("Result")
            inspection_result(result, photo.getvalue())
