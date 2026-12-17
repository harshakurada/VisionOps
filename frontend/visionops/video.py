"""Shows a video inspection, while it runs and afterwards."""
import streamlit as st

from . import charts
from .components import load, model_note, regions_table, status_badge, table
from .config import label
from .data import get_provider


def clock(ms: int) -> str:
    return f"{ms // 60_000}:{ms / 1000 % 60:04.1f}"


@st.cache_data(max_entries=100, show_spinner=False)
def frame_picture(inspection_id: str, timestamp_ms: int, _provider) -> bytes:
    return _provider.frame_picture(inspection_id, timestamp_ms)


@st.cache_data(max_entries=4, show_spinner=False)
def replay_file(video_id: str, _provider) -> bytes:
    return _provider.video_file(video_id)


def video_progress(inspection_id: str) -> None:
    """Refreshes itself until the video is finished, then refreshes the page."""
    @st.fragment(run_every=2)
    def follow() -> None:
        provider = get_provider()
        row = load(lambda: provider.inspection(inspection_id), "video_progress", "Checking")
        if row["status"] != "processing":
            st.rerun()
        frames = load(lambda: provider.frames(inspection_id), "video_frames", "Checking")
        planned = max(row["details"].get("planned") or 1, len(frames), 1)
        status_badge("processing")
        st.progress(len(frames) / planned, text=f"Checked {len(frames)} of about {planned} frames. The first one "
                                                "takes longer while the model starts.")
        st.caption(f"This is {inspection_id}. You can leave this page: the result will be in Anomaly Analysis.")
        if frames:
            charts.video_timeline(frames, 0.5, "video_live")
        if flagged := [f for f in frames if f["has_picture"]]:
            now = flagged[-1]["timestamp_ms"]
            st.image(load(lambda: frame_picture(inspection_id, now, provider), "video_latest", "Loading"),
                     caption=f"Latest flagged frame, at {clock(now)}", width=420)

    follow()


def facts_row(row: dict, frames: list[dict], flagged: list[dict]) -> None:
    details = row.get("details") or {}
    clip, took = details.get("clip") or {}, details.get("processing_ms")
    with st.container(horizontal=True, gap="large"):
        st.metric("Frames checked", f"{len(frames)} of {clip.get('frames', '?')}", width="content",
                  help="Only these frames were checked. A defect that shows between them can be missed.")
        st.metric("Flagged frames", len(flagged), width="content")
        if known := [f for f in frames if f["details"].get("truth")]:
            right = sum(f["details"]["truth"]["is_anomaly"] == f["is_anomaly"] for f in known)
            st.metric("Right verdicts", f"{right} of {len(known)}", width="content",
                      help="Compared with the dataset's own labels.")
        if row.get("latency_ms") is not None:
            st.metric("Model time per frame", f"{row['latency_ms']} ms", width="content", help="Median")
        if took:
            st.metric("Total processing", f"{took / 1000:.1f} s", width="content",
                      help="Reading the video, the model, drawing heatmaps and saving every result.")
    if clip.get("seconds") and details.get("every_ms"):
        st.caption(f"One frame was checked every {details['every_ms'] / 1000:g} s of a {clip['seconds']:.0f} s clip, "
                   "after it was recorded. This is not continuous real-time monitoring.")


def flagged_moment(row: dict, flagged: list[dict], clip: bytes | None) -> None:
    """One flagged frame with its heatmap, and the video starting at that moment."""
    provider = get_provider()
    best = max(range(len(flagged)), key=lambda i: flagged[i]["score"])
    by_time = {f["timestamp_ms"]: f for f in flagged}
    now = st.selectbox("Flagged moment", list(by_time), index=best, width=260, key=f"moment_{row['id']}",
                       format_func=lambda ms: f"{clock(ms)} (score {by_time[ms]['score']:.2f})")
    details = by_time[now]["details"]
    left, right = st.columns(2)
    with left:
        st.image(load(lambda: frame_picture(row["id"], now, provider), "frame_picture", "Loading the frame"),
                 caption="Anomaly map. White lines mark the abnormal regions", width="stretch")
        if truth := details.get("truth"):
            st.caption("Dataset's label: " + (f"defective ({label(truth['defect_type']).lower()})."
                                              if truth["is_anomaly"] else "normal, so this is a false alarm."))
    with right:
        if clip:
            st.video(clip, start_time=now / 1000)
            st.caption(f"Plays from {clock(now)}.")
        else:
            st.caption("Uploaded videos are deleted after the check. Only flagged frames are kept.")
    regions_table(details, f"{row['id']}_{now}")


def video_result(row: dict, clip: bytes | None = None) -> None:
    """A finished video inspection: every checked frame, the events, and each flagged frame's heatmap."""
    provider, details = get_provider(), row.get("details") or {}
    with st.container(border=True):
        if row["status"] == "failed":
            status_badge("failed")
            st.error(row.get("error") or "This video could not be checked.")
            return
        frames = load(lambda: provider.frames(row["id"]), "video_frames", "Loading the frames")
        flagged = [f for f in frames if f["is_anomaly"]]
        with st.container(horizontal=True):
            st.badge("Anomaly detected" if flagged else "Looks normal", color="red" if flagged else "green",
                     icon=":material/warning:" if flagged else ":material/check:")
            st.badge("Replay of test images" if details.get("replay") else "Recorded video", color="gray",
                     icon=":material/movie:")
        facts_row(row, frames, flagged)
        charts.video_timeline(frames, row.get("threshold") or 0.5, f"timeline_{row['id']}")

        if incident := details.get("incident_id"):
            st.warning(f"Incident **{incident}** was created, because your conditions were met. Open it in Incident "
                       "Management.", icon=":material/build:")
        elif flagged and details.get("rule"):
            st.caption("No incident was created, because no event met your conditions.")
        if flagged:
            st.markdown("**Events**")
            table([{"start": clock(e["start_ms"]), "end": clock(e["end_ms"]), "frames": e["frames"],
                    "score": e["peak_score"], "peak": clock(e["peak_ms"])} for e in details.get("events", [])],
                  {"start": "From", "end": "To", "frames": "Checked frames in a row", "score": "Highest score",
                   "peak": "Highest at"}, f"events_{row['id']}")
            flagged_moment(row, flagged, clip)
        else:
            st.caption("No checked frame was unusual enough to flag.")
        model_note(row.get("model") or {})
