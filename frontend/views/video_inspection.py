"""Video Inspection: check frames sampled from a recorded clip."""
import streamlit as st

from visionops.components import asset_picker, empty_state, load, needs_backend, page_header, section
from visionops.config import MAX_UPLOAD_MB, MAX_VIDEO_SECONDS, SEVERITIES, VIDEO_TYPES, label
from visionops.data import ApiError, get_provider
from visionops.video import replay_file, video_progress, video_result

SOURCES = ["Replay video", "Upload a clip"]
provider = get_provider()


def choose_replay(asset: dict | None) -> tuple[dict | None, bytes | None]:
    """The replay video of this machine's product, if there is one."""
    if not provider.live or not asset:
        st.caption("Replay videos need the backend and a machine.")
        return None, None
    found = load(provider.videos, "videos", "Loading the replay videos")
    replay = next((v for v in found if v["category"] == asset["category"]), None)
    if not replay:
        st.caption("There is no replay video for this machine's product.")
        return None, None
    st.caption(f"{replay['title']}. {len(replay['segments'])} products in {replay['seconds']:.0f} s. These are still "
               "images shown one after another, not a film from a factory.")
    return replay, load(lambda: replay_file(replay["id"], provider), "replay", "Loading the video")


def choose_settings() -> dict:
    every = st.segmented_control("Check a frame every", [0.5, 1.0, 2.0, 5.0], default=1.0, required=True,
                                 format_func=lambda s: f"{s:g} s",
                                 help="A shorter time finds shorter defects but takes longer.")
    if not st.toggle("Create an incident automatically", value=True):
        return {"every_seconds": every, "create_incident": False}
    score = st.slider("When the score is at least", 0.5, 0.99, 0.6, 0.01,
                      help="0.50 is the model's own decision line.")
    in_a_row = st.number_input("In this many checked frames in a row", 1, 10, 2)
    severity = st.selectbox("Incident severity", SEVERITIES, index=1, format_func=label)
    return {"every_seconds": every, "create_incident": True, "min_score": score, "min_frames": in_a_row,
            "severity": severity}


page_header("Video Inspection", "Check frames from a recorded video. This is not a live factory feed.")
left, right = st.columns([1, 1.3])
with left:
    section("Video")
    asset = asset_picker("video")
    source = st.segmented_control("Source", SOURCES, default=SOURCES[0], required=True)
    replay = upload = None
    if source == SOURCES[0]:
        replay, clip = choose_replay(asset)
    else:
        upload = st.file_uploader("Video clip", type=VIDEO_TYPES, max_upload_size=MAX_UPLOAD_MB,
                                  help=f"Up to {MAX_VIDEO_SECONDS} seconds. It is deleted after the check.")
        clip = upload.getvalue() if upload else None
    settings = choose_settings()

    # A result is only shown next to the video and machine it belongs to
    signature = f"{asset and asset['id']} {replay['id'] if replay else upload and upload.file_id}"
    job = st.session_state.get("video_job")
    job = job if job and job["signature"] == signature else None
    row = load(lambda: provider.inspection(job["id"]), "video_job", "Loading the result") if job else None
    running = bool(row and row["status"] == "processing")
    if st.button("Start inspection", type="primary", disabled=not (clip and asset and provider.live) or running,
                 icon=":material/center_focus_strong:"):
        try:
            with st.spinner("Sending the video..."):
                made = provider.inspect_video(
                    asset["id"], settings, video_id=replay and replay["id"],
                    upload=(upload.name, clip, upload.type) if upload else None)
        except ApiError as error:
            st.error(str(error))
            if error.request_id:
                st.caption(f"Request ID: {error.request_id}")
        else:
            st.session_state.video_job = {"id": made["id"], "signature": signature}
            st.rerun()
    needs_backend("The anomaly model")

with right:
    section("Preview")
    if clip:
        st.video(clip)
    else:
        empty_state("No video selected", "Choose a video to preview it here.", ":material/movie:")
    if running:
        video_progress(job["id"])
    elif row and row["status"] == "failed":
        st.error("The check failed. The reason is below.")
    elif row:
        st.success(f"Finished: {'anomalies detected' if row['is_anomaly'] else 'nothing unusual found'}. The full "
                   "result is below.", icon=":material/arrow_downward:")
if row and not running:
    section("Result")
    video_result(row, clip)
if replay:
    st.caption(f"Replay video: {replay['credit']}")
