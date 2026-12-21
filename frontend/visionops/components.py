"""Reusable interface parts. Screens are built from these."""
import base64
import io
import re

import pandas as pd
import streamlit as st
from PIL import Image

from .config import CATEGORIES, MAX_IMAGE_MB, label
from .data import ApiError, get_provider

SEVERITY_BADGES = {
    "low": ("gray", ":material/arrow_downward:"),
    "medium": ("yellow", ":material/remove:"),
    "high": ("orange", ":material/arrow_upward:"),
    "critical": ("red", ":material/priority_high:"),
}
SOURCE_ICONS = {"manual": ":material/description:", "machine": ":material/precision_manufacturing:",
                "inspection": ":material/center_focus_strong:", "incident": ":material/build:"}
STATUS_COLORS = {
    "new": "blue", "under_investigation": "blue", "awaiting_approval": "orange", "assigned": "violet",
    "in_progress": "orange", "resolved": "green",
    "completed": "green", "ready": "green", "approved": "green",
    "processing": "orange", "pending": "orange", "waiting_approval": "orange",
    "rejected": "red", "failed": "red", "blocked": "red", "running": "blue",
}


def page_header(title: str, description: str) -> None:
    st.title(title, anchor=False)
    st.caption(description)
    if not get_provider().live:
        st.info(
            "**Sample data.** These records are made up to preview the interface. "
            "They are not results from a machine or a model.",
            icon=":material/science:",
        )


def section(title: str, note: str | None = None) -> None:
    st.subheader(title, anchor=False)
    if note:
        st.caption(note)


def empty_state(title: str, message: str, icon: str = ":material/inbox:") -> None:
    with st.container(border=True):
        st.markdown(f"{icon} **{title}**")
        st.caption(message)


def plain(text: str) -> str:
    """Show text from a model or a manual as it is, never as formatting, links or pictures."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:&])", r"\\\1", text).replace("\n", "  \n")


def show_source(source: dict) -> None:
    page = f", page {source['page']}" if source.get("page") else ""
    with st.expander(f"[{source['number']}] {plain(source['title'])}{page}",
                     icon=SOURCE_ICONS.get(source["kind"], ":material/description:")):
        st.text(source["text"])


def load(fetch, key: str, message: str = "Loading"):
    """Run a read with a loading indicator. On failure, show the error and stop the page."""
    try:
        with st.spinner(f"{message}..."):
            return fetch()
    except ApiError as error:
        with st.container(border=True):
            st.markdown(":material/error: **This could not be loaded**")
            st.text(str(error))
            if error.request_id:
                st.caption(f"Request ID: {error.request_id}")
            st.button("Try again", key=f"retry_{key}", icon=":material/refresh:")
        st.stop()


def act(action, success: str) -> None:
    """Run a write, then refresh the page with a confirmation, or show what went wrong."""
    try:
        with st.spinner("Saving..."):
            action()
    except ApiError as error:
        st.error(str(error))
        return
    st.session_state.flash = success
    st.rerun()


def show_flash() -> None:
    if message := st.session_state.pop("flash", None):
        st.toast(message, icon=":material/check_circle:")


def severity_badge(severity: str) -> None:
    color, icon = SEVERITY_BADGES.get(severity, ("gray", None))
    st.badge(label(severity), color=color, icon=icon)


def status_badge(status: str) -> None:
    st.badge(label(status), color=STATUS_COLORS.get(status, "gray"))


def table(rows: list[dict], columns: dict[str, str], key: str) -> None:
    """Show chosen fields with readable headings, dates and labels."""
    frame = pd.DataFrame(rows).reindex(columns=list(columns))
    config = {}
    for field, heading in columns.items():
        config[field] = heading
        if field.endswith("_at"):
            frame[field] = pd.to_datetime(frame[field], utc=True, format="ISO8601")
            config[field] = st.column_config.DatetimeColumn(heading, format="D MMM YYYY, HH:mm")
        elif field in ("score", "min_score"):
            config[field] = st.column_config.NumberColumn(heading, format="%.2f")
        elif field == "is_anomaly":
            frame[field] = frame[field].map({True: "Anomaly", False: "Normal"})
        elif field in ("severity", "status", "source", "trigger", "action"):
            frame[field] = [label(v) if isinstance(v, str) else v for v in frame[field]]
    st.dataframe(frame, hide_index=True, column_config=config, key=key)


def download_csv(rows: list[dict], name: str) -> None:
    prefix = "" if get_provider().live else "SAMPLE-"
    st.download_button(
        "Download CSV", pd.DataFrame(rows).to_csv(index=False), f"{prefix}{name}.csv", "text/csv",
        icon=":material/download:",
    )


@st.dialog("Add machine")
def add_machine() -> None:
    name = st.text_input("Name", max_chars=120, placeholder="For example: Bottling line 1")
    category = st.selectbox(
        "Product it makes", [c for group in CATEGORIES.values() for c in group],
        format_func=lambda c: c.replace("_", " ").capitalize(),
        help="Products in the MVTec AD and VisA datasets, because each model is fitted on one of them.",
    )
    location = st.text_input("Location", max_chars=120)
    if st.button("Save machine", type="primary"):
        if name.strip():
            act(lambda: get_provider().create_asset(
                {"name": name.strip(), "category": category, "location": location.strip()}), "Machine added.")
        else:
            st.error("Give the machine a name.")


def asset_picker(key: str) -> dict | None:
    """Let the user choose or add a machine. The model follows from its product category."""
    assets = load(get_provider().assets, f"assets_{key}", "Loading machines")
    if not assets:
        empty_state("No machines yet", "Add a machine before running an inspection.")
    if st.button("Add machine", key=f"add_{key}", icon=":material/add:"):
        add_machine()
    if not assets:
        return None
    return st.selectbox(
        "Machine", assets, key=f"asset_{key}",
        format_func=lambda a: f"{a['name']} ({a['category']})",
        help="Each model only works on the product category it was fitted on.",
    )


def check_image(content: bytes) -> str | None:
    """Return a problem to show, or None when the image is usable."""
    if len(content) > MAX_IMAGE_MB * 1024 * 1024:
        return f"This image is larger than {MAX_IMAGE_MB} MB. Choose a smaller one."
    try:
        with Image.open(io.BytesIO(content)) as image:
            width, height = image.size
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return "This file is not a readable image. It may be damaged."
    if width * height > 50_000_000:
        return "This image has too many pixels. Use one under 50 megapixels."
    if min(width, height) < 64:
        return "This image is too small. Use one at least 64 pixels on each side."
    return None


def needs_backend(what: str) -> None:
    """Explain why a model-backed control is disabled."""
    if not get_provider().live:
        st.caption(f":material/link_off: {what} is not connected yet, so this is turned off.")


def _quality(model: dict) -> str:
    """One sentence on how the model did on its public test images."""
    metrics = model.get("metrics") or {}
    if metrics.get("image_precision") is None or metrics.get("image_recall") is None:
        return ""
    return (f"On this category's public test images it flagged {metrics['image_recall']:.0%} of the defective ones, "
            f"and {metrics['image_precision']:.0%} of the images it flagged were really defective.")


def model_note(model: dict) -> None:
    if model:
        st.caption(f"{model['method']} fitted on normal {label(model['category']).lower()} images. "
                   f"{_quality(model)} It finds what looks unusual, not what caused it. A person should "
                   "confirm the result.")


def regions_table(details: dict, key: str) -> None:
    if details.get("regions"):
        table([{"region": i, "score": r["score"], "area": f"{r['area']:.2%}",
                "place": f"{r['x'] + r['width'] / 2:.0%} from the left, {r['y'] + r['height'] / 2:.0%} from the top"}
               for i, r in enumerate(details["regions"], 1)],
              {"region": "Region", "score": "Score", "area": "Share of image", "place": "Centre"}, f"regions_{key}")


def inspection_result(result: dict, original: bytes | None = None, truth_picture: bytes | None = None) -> None:
    """Show a result returned by the backend. Never called with sample data."""
    with st.container(border=True):
        if result.get("score") is None:
            status_badge(result.get("status") or "processing")
            st.caption(f"Inspection {result.get('id', '')} is saved. Follow it in Anomaly Analysis.")
            return
        anomaly, details, model = result.get("is_anomaly"), result.get("details") or {}, result.get("model") or {}
        with st.container(horizontal=True):
            st.badge(
                "Anomaly detected" if anomaly else "Looks normal",
                color="red" if anomaly else "green",
                icon=":material/warning:" if anomaly else ":material/check:",
            )
            if truth := result.get("truth"):
                right = truth["is_anomaly"] == anomaly
                st.badge("Matches the dataset's label" if right else "The model is wrong here",
                         color="gray" if right else "orange", icon=":material/fact_check:")

        pictures = [(original, "Original")]
        if result.get("heatmap"):
            pictures.append((base64.b64decode(result["heatmap"]), "Anomaly map" + (
                ". White lines mark the abnormal regions" if details.get("regions") else "")))
        if truth_picture:
            pictures.append((truth_picture, "Dataset's ground truth, in red"))
        pictures = [p for p in pictures if p[0]]
        for column, (content, caption) in zip(st.columns(max(2, len(pictures))), pictures):
            column.image(content, caption=caption, width="stretch")

        with st.container(key=f"facts_{result.get('id', 'result')}", horizontal=True, gap="large"):
            st.metric("Anomaly score", f"{result['score']:.2f}", width="content",
                      help="0.50 is the decision line. This is not a probability of a defect.")
            if details.get("distance_threshold"):
                st.metric("Distance from normal", f"{details['distance'] / details['distance_threshold']:.2f}x",
                          width="content", help="The model's raw distance, divided by its threshold.")
            if details.get("above_normal") is not None:
                st.metric("More unusual than", f"{details['above_normal']:.0%} of normal", width="content",
                          help=f"Share of {details['normal_images']} held-out normal images that scored lower.")
            if model.get("category"):
                st.metric("Category", label(model["category"]), width="content")
            if result.get("latency_ms") is not None:
                st.metric("Model time", f"{result['latency_ms']} ms", width="content",
                          help="Time the model needed for this image. Sending it and drawing the map come on top.")
        regions_table(details, result.get("id", "result"))
        model_note(model)


def verdict_controls(row: dict) -> None:
    """A person confirms a flagged inspection. That creates the incident, so the model alone never does."""
    if not row.get("is_anomaly") or row.get("status") != "completed":
        return
    if row.get("verdict"):
        confirmed = row["verdict"] == "confirmed"
        st.badge("Confirmed by a person" if confirmed else "False alarm, says a person",
                 color="red" if confirmed else "gray", icon=":material/how_to_reg:")
        return
    provider, number = get_provider(), row["id"]
    with st.container(border=True):
        section("Is this a real defect?", "Confirming creates an incident, with a priority from the priority rules.")
        with st.container(horizontal=True):
            if st.button("Confirm the defect", type="primary", icon=":material/check:", key=f"confirm_{number}"):
                act(lambda: provider.verify_inspection(number, "confirmed"),
                    "Confirmed. Its incident is in Incident Management.")
            if st.button("False alarm", icon=":material/close:", key=f"false_{number}"):
                act(lambda: provider.verify_inspection(number, "false_alarm"), "Saved as a false alarm.")


def run_inspection(send, ready: bool, key: str, signature: str) -> dict | None:
    """The Run button shared by the inspection screens. Returns the result for this exact input, if any.

    The result is remembered, so using another control on the page does not clear it.
    """
    live = get_provider().live
    if st.button("Run inspection", type="primary", disabled=not (live and ready), key=f"run_{key}",
                 icon=":material/center_focus_strong:"):
        st.session_state.pop(f"result_{key}", None)
        try:
            with st.spinner("Inspecting. The first one can take a minute while the model starts..."):
                st.session_state[f"result_{key}"] = (signature, send())
        except ApiError as error:
            st.error(str(error))
            if error.request_id:
                st.caption(f"Request ID: {error.request_id}")
    needs_backend("The anomaly model")
    saved = st.session_state.get(f"result_{key}")
    return saved[1] if saved and saved[0] == signature else None
