"""Settings and shared vocabulary."""
import os

import streamlit as st

IMAGE_TYPES = ["png", "jpg", "jpeg", "bmp", "webp"]
VIDEO_TYPES = ["mp4", "mov", "webm"]
MAX_IMAGE_MB = 10
MAX_UPLOAD_MB = 50  # Supabase free-plan limit; also set in .streamlit/config.toml
MAX_VIDEO_SECONDS = 60

SEVERITIES = ["low", "medium", "high", "critical"]
INCIDENT_STATUSES = ["open", "scheduled", "in_progress", "resolved"]
STATUS_LABELS = {"scheduled": "Maintenance scheduled"}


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
    return STATUS_LABELS.get(value, value.replace("_", " ").capitalize())
