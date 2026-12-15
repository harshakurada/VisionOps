"""Chooses between the real backend and labelled sample data."""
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


def is_live() -> bool:
    return bool(setting("VISIONOPS_API_URL"))


def get_provider():
    """Return the API client when a backend URL is set, otherwise sample data."""
    if is_live():
        from .api import ApiProvider

        return ApiProvider(setting("VISIONOPS_API_URL"), st.session_state.get("access_token"))

    from .sample import SampleProvider, SampleStore

    if "sample_store" not in st.session_state:
        st.session_state.sample_store = SampleStore()
    return SampleProvider(
        st.session_state.sample_store,
        st.session_state.get("preview_state", PREVIEW_STATES[0]),
    )
