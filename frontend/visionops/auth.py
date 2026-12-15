"""Sign-in for live mode, using Supabase email and password login."""
import time

import httpx
import streamlit as st

from .config import setting
from .data import ApiError

SESSION_KEYS = ("access_token", "token_expires_at", "user_email")


def sign_in(email: str, password: str, transport=None) -> dict:
    url, key = setting("SUPABASE_URL"), setting("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        raise ApiError("Sign-in is not set up. Add the Supabase URL and publishable key to the app secrets.")
    try:
        with httpx.Client(timeout=15, transport=transport) as client:
            response = client.post(
                f"{url.rstrip('/')}/auth/v1/token", params={"grant_type": "password"},
                headers={"apikey": key}, json={"email": email, "password": password},
            )
    except httpx.HTTPError:
        raise ApiError("The sign-in service could not be reached. Try again.") from None
    if response.status_code in (400, 401, 422):
        raise ApiError("Sign-in failed. Check the email and password, and that the account is confirmed.")
    if response.is_error:
        raise ApiError("The sign-in service is having a problem. Try again shortly.")
    return response.json()


def sign_out() -> None:
    # Clear everything so the next person on this browser tab sees none of it.
    st.session_state.clear()


def require_login() -> None:
    """Stop the page at a sign-in form unless this session has a valid token."""
    if st.session_state.get("access_token") and time.time() < st.session_state.get("token_expires_at", 0):
        return
    for key in SESSION_KEYS:
        st.session_state.pop(key, None)
    _, middle, _ = st.columns([1, 1.4, 1])
    with middle, st.form("sign_in"):
        st.subheader("Sign in to VisionOps AI", anchor=False)
        email = st.text_input("Email", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", width="stretch"):
            try:
                session = sign_in(email.strip(), password)
            except ApiError as error:
                st.error(str(error))
            else:
                st.session_state.access_token = session["access_token"]
                st.session_state.token_expires_at = time.time() + session.get("expires_in", 3600) - 30
                st.session_state.user_email = email.strip()
                st.rerun()
    st.stop()
