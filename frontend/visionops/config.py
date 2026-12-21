"""Settings and shared vocabulary."""
import os

import streamlit as st

IMAGE_TYPES = ["png", "jpg", "jpeg", "bmp", "webp"]
VIDEO_TYPES = ["mp4", "mov", "webm"]
MAX_IMAGE_MB = 10
MAX_UPLOAD_MB = 50  # Supabase free-plan limit; also set in .streamlit/config.toml
MAX_PDF_MB = 30
MAX_VIDEO_SECONDS = 60

# Product categories in the research datasets. A model exists only for these.
CATEGORIES = {
    "MVTec AD": ["bottle", "cable", "capsule", "carpet", "grid", "hazelnut", "leather", "metal_nut", "pill",
                 "screw", "tile", "toothbrush", "transistor", "wood", "zipper"],
    "VisA": ["candle", "capsules", "cashew", "chewinggum", "fryum", "macaroni1", "macaroni2", "pcb1", "pcb2",
             "pcb3", "pcb4", "pipe_fryum"],
}

# What the publishers state. The measured numbers come from the backend.
DATASETS = [
    {"id": "mvtec_ad", "name": "MVTec AD", "content": "5,354 images, 15 objects and textures",
     "license": "CC BY-NC-SA 4.0 (non-commercial)", "link": "https://www.mvtec.com/company/research/datasets/mvtec-ad"},
    {"id": "visa", "name": "VisA", "content": "10,821 images, 12 objects",
     "license": "CC BY 4.0", "link": "https://github.com/amazon-science/spot-diff"},
]

ROLES = ["operator", "engineer", "admin"]
SEVERITIES = ["low", "medium", "high", "critical"]
# The normal way through the workflow. An incident can also be rejected.
WORK_STEPS = ["new", "under_investigation", "awaiting_approval", "approved", "assigned", "in_progress", "resolved"]
INCIDENT_STATUSES = [*WORK_STEPS, "rejected"]


def setting(name: str) -> str:
    """Read a setting from the environment, then from Streamlit secrets."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        return str(st.secrets.get(name, ""))
    except FileNotFoundError:  # no secrets file: sample-data preview
        return ""


def label(value: str | None) -> str:
    """Turn a stored code such as in_progress into display text."""
    if not value:
        return "-"
    return value.replace("_", " ").capitalize()
