"""Chooses between the real backend and labelled sample data."""
import sys
from pathlib import Path

import streamlit as st

from ..config import setting

PREVIEW_STATES = ["Sample data", "Slow loading", "Empty", "Error"]


class ApiError(Exception):
    """A request failed. The message is safe to show to the user."""

    def __init__(self, message: str, request_id: str | None = None):
        super().__init__(message)
        self.request_id = request_id


class NotConnected(ApiError):
    """The action needs a backend service that is not connected."""


@st.cache_resource(show_spinner="Starting the server")
def own_backend(supabase_url: str, secret_key: str, groq_key: str = "") -> str:
    """Start the backend inside this app, once for all visitors. Returns its address."""
    sys.path.insert(0, str(Path(__file__).parents[3] / "backend"))
    from visionops_api.server import start

    return start(supabase_url, secret_key, groq_key)


def is_live() -> bool:
    return bool(setting("SUPABASE_SECRET_KEY") or setting("VISIONOPS_API_URL"))


def get_provider():
    """Return the API client when a backend is set up, otherwise sample data."""
    if is_live():
        from .api import ApiProvider

        secret = setting("SUPABASE_SECRET_KEY")
        url = (own_backend(setting("SUPABASE_URL"), secret, setting("GROQ_API_KEY")) if secret
               else setting("VISIONOPS_API_URL"))
        return ApiProvider(url, st.session_state.get("access_token"))

    from .sample import SampleProvider, SampleStore

    if "sample_store" not in st.session_state:
        st.session_state.sample_store = SampleStore()
    return SampleProvider(
        st.session_state.sample_store,
        st.session_state.get("preview_state", PREVIEW_STATES[0]),
    )
