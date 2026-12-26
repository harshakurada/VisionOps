"""Anomaly Analysis: look into one inspection and its machine's history."""
import base64

import streamlit as st

from visionops import charts
from visionops.components import (
    empty_state,
    inspection_result,
    load,
    page_header,
    section,
    status_badge,
    table,
    verdict_controls,
)
from visionops.config import label
from visionops.data import get_provider
from visionops.video import replay_file, video_progress, video_result

KINDS = {"region": "Area of a photo", "moment": "Moment of a video", "whole": "Whole picture"}

provider = get_provider()
page_header("Anomaly Analysis", "Look into an inspection and how its machine has scored over time.")
rows = load(provider.inspections, "inspections", "Loading inspections")
if not rows:
    empty_state("No inspections yet", "Run one from Visual Inspection, then come back here.")
    st.stop()

with st.container(horizontal=True, vertical_alignment="bottom"):
    machine = st.selectbox("Machine", ["All machines", *sorted({r["asset_name"] for r in rows})], width=260)
    only_flagged = st.toggle("Only anomalies", value=True)
shown = [
    r for r in rows
    if machine in ("All machines", r["asset_name"]) and (r.get("is_anomaly") or not only_flagged)
]
if not shown:
    empty_state("Nothing matches", "Turn off Only anomalies or choose another machine.",
                ":material/filter_alt_off:")
    st.stop()

table(shown, {"id": "Inspection", "created_at": "Time (UTC)", "asset_name": "Machine", "source": "Source",
              "score": "Score", "is_anomaly": "Result"}, "inspections")

by_id = {r["id"]: r for r in shown}
chosen = by_id[st.selectbox("Inspection to review", list(by_id), width=260)]

if provider.live and chosen["source"] == "video":
    section(chosen["id"])
    full = load(lambda: provider.inspection(chosen["id"]), "inspection", "Loading the inspection")
    if full["status"] == "processing":
        video_progress(chosen["id"])
    else:
        replay = full["details"].get("replay")
        video_result(full, load(lambda: replay_file(replay, provider), "replay", "Loading the video")
                     if replay else None)
    right = st.container()
elif provider.live and chosen.get("heatmap_url"):
    section(chosen["id"])
    full = load(lambda: provider.inspection(chosen["id"]), "inspection", "Loading the inspection")
    original, heatmap = (load(lambda: provider.inspection_picture(chosen["id"], view), f"picture_{view}",
                              "Loading pictures") for view in ("original", "heatmap"))
    inspection_result({**full, "heatmap": base64.b64encode(heatmap)}, original)
    right = st.container()
else:
    left, right = st.columns([1, 1.3])
    with left.container(border=True):
        section(chosen["id"])
        status_badge(chosen["status"])
        if chosen.get("score") is not None:
            one, two = st.columns(2)
            one.metric("Anomaly score", f"{chosen['score']:.2f}")
            two.metric("Threshold", f"{chosen['threshold']:.2f}" if chosen.get("threshold") is not None else "-",
                       help="Scores at or above this are flagged.")
        empty_state("No heatmap", "The model did not save one for this inspection." if provider.live else
                    "Heatmaps come from the anomaly model, so sample records have none.", ":material/gradient:")
with right:
    verdict_controls(chosen)
with right.container(border=True):
    section(f"Score history: {chosen['asset_name']}", "All inspections of this machine")
    history = [r for r in rows if r["asset_id"] == chosen["asset_id"] and r.get("score") is not None]
    if history:
        charts.score_history(history, chosen.get("threshold"), "score_history")
    else:
        empty_state("No scores yet", "Scores appear when an inspection finishes.")

with st.container(border=True):
    section("Flagged inspections by machine", "All machines")
    if any(r.get("is_anomaly") for r in rows):
        charts.anomalies_by_machine(rows, "by_machine")
    else:
        empty_state("Nothing flagged", "No inspection has been flagged so far.")

with st.container(border=True):
    section("Every anomaly found", "One row for each unusual area of a photo, or unusual moment of a video")
    found = load(provider.anomalies, "anomalies", "Loading anomalies")
    if found:
        table([{**a, "kind": KINDS[a["kind"]], "share": f"{a['area']:.2%}" if a.get("area") is not None else "-",
                "checked": label(a["verdict"]) if a.get("verdict") else "Not yet"} for a in found],
              {"inspection_id": "Inspection", "asset_name": "Machine", "kind": "Found", "score": "Score",
               "share": "Share of picture", "checked": "Checked by a person", "created_at": "Time (UTC)"}, "anomalies")
    else:
        empty_state("Nothing found", "No inspection has been flagged so far.")
