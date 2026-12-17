"""Webcam Inspection: checks frames from the browser camera while it runs."""
import base64
import binascii
import time
from datetime import datetime, timezone
from statistics import median

import streamlit as st

from visionops.camera import camera
from visionops.components import (
    act, asset_picker, empty_state, inspection_result, needs_backend, page_header, section, table,
)
from visionops.data import ApiError, get_provider

LOG_SIZE = 200
provider = get_provider()
state = st.session_state


def check() -> None:
    """Runs when the browser sends a frame. The answer goes back to the camera, which then sends the next one."""
    frame = state.camera.get("frame")
    if not frame:
        return
    started = time.perf_counter()
    try:
        content = base64.b64decode(frame["image"].partition(",")[2], validate=True)
        result = get_provider().check_frame(content, frame["asset"])
    except ApiError as error:
        state.camera_reply = {"id": frame["id"], "error": str(error)}
        return
    except (binascii.Error, KeyError, AttributeError):
        state.camera_reply = {"id": frame.get("id"), "error": "The camera sent a frame that could not be read."}
        return
    state.camera_reply = {"id": frame["id"]}
    state.camera_last = {"result": result, "content": content, "asset": frame["asset"]}
    state.camera_log = [{
        "created_at": datetime.now(timezone.utc).isoformat(), "score": result["score"],
        "is_anomaly": result["is_anomaly"], "model_ms": result["latency_ms"],
        "server_ms": round((time.perf_counter() - started) * 1000),
    }, *state.get("camera_log", [])][:LOG_SIZE]


def session_log(log: list[dict]) -> None:
    section("This session")
    with st.container(horizontal=True, gap="large"):
        st.metric("Frames checked", f"{len(log)}{'+' if len(log) == LOG_SIZE else ''}", width="content")
        st.metric("Flagged", sum(r["is_anomaly"] for r in log), width="content")
        st.metric("Typical model time", f"{median(r['model_ms'] for r in log):.0f} ms", width="content",
                  help="Median time the model needed for one frame.")
        st.metric("Typical server time", f"{median(r['server_ms'] for r in log):.0f} ms", width="content",
                  help="Median time for the whole check: login, database, model and heatmap. Your internet "
                       "connection comes on top. The full time is shown under the camera.")
    table(log, {"created_at": "Time (UTC)", "score": "Score", "is_anomaly": "Result", "model_ms": "Model (ms)",
                "server_ms": "Server (ms)"}, "camera_log_table")


@st.fragment
def live(asset: dict | None) -> None:
    left, right = st.columns([1, 1.3])
    with left:
        section("Camera")
        every = st.segmented_control("Check a frame every", [1, 2, 5], default=2, required=True,
                                     format_func=lambda s: f"{s} s",
                                     help="If a check takes longer than this, the next frame waits for it.")
        camera({"ready": bool(provider.live and asset), "asset": asset and asset["id"], "every_ms": every * 1000,
                "reply": state.get("camera_reply")}, key="camera", on_frame=check)
        needs_backend("The anomaly model")
        st.caption("This checks single frames at the pace you choose, not every moment. Fill the view with the "
                   "product, in even light. Frames are checked and then dropped, unless you save one.")
    last, log = state.get("camera_last"), state.get("camera_log", [])
    with right:
        section("Last checked frame")
        if not last or not asset or last["asset"] != asset["id"]:
            empty_state("No frame checked yet", "Press Start and allow the camera.", ":material/photo_camera:")
            return
        inspection_result(last["result"], last["content"])
        if st.button("Save this frame", icon=":material/save:",
                     help="Checks this frame once more and keeps it in Anomaly Analysis."):
            act(lambda: provider.inspect_image("webcam.jpg", last["content"], "image/jpeg", asset["id"], "webcam"),
                "Frame saved. Find it in Anomaly Analysis.")
    session_log(log)


page_header("Webcam Inspection", "Check a product with your own camera. This is live capture, but not from an "
                                 "industrial camera.")
chosen = asset_picker("webcam")
if state.get("camera_asset") != (chosen and chosen["id"]):
    state.camera_asset, state.camera_log, state.camera_last = chosen and chosen["id"], [], None
live(chosen)
