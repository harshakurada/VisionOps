"""VisionOps AI entry point: page setup, navigation and sidebar."""
from pathlib import Path

import streamlit as st

from visionops.auth import require_login, sign_out
from visionops.components import show_flash
from visionops.data.provider import PREVIEW_STATES, is_live

ASSETS = Path(__file__).parent / "assets"

PAGES = {
    "Overview": [
        ("dashboard", "Executive Dashboard", "space_dashboard"),
    ],
    "Inspect": [
        ("visual_inspection", "Visual Inspection", "center_focus_strong"),
        ("video_inspection", "Video Inspection", "videocam"),
        ("webcam_inspection", "Webcam Inspection", "photo_camera"),
        ("anomaly_analysis", "Anomaly Analysis", "troubleshoot"),
    ],
    "Knowledge and agents": [
        ("assistant", "AI Assistant", "forum"),
        ("knowledge", "Knowledge Center", "menu_book"),
        ("agents", "Agent Control Center", "account_tree"),
        ("automation", "Automation Center", "bolt"),
    ],
    "Research": [
        ("datasets", "Datasets", "photo_library"),
        ("research", "Analytics and Research", "monitoring"),
    ],
    "Operations": [
        ("incidents", "Incident Management", "build"),
        ("audit", "Audit Logs", "history"),
        ("access", "Users and API", "admin_panel_settings"),
    ],
}


# Two layout details Streamlit's theme settings do not cover in this version.
STYLE = """<style>
[data-testid="stMainBlockContainer"] { padding-top: 3.75rem; }
.st-key-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
</style>"""


def main() -> None:
    st.set_page_config(page_title="VisionOps AI", page_icon=str(ASSETS / "icon.svg"), layout="wide")
    st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")

    st.html(STYLE)

    page = st.navigation(
        {
            group: [
                st.Page(f"views/{name}.py", title=title, icon=f":material/{icon}:", default=name == "dashboard")
                for name, title, icon in pages
            ]
            for group, pages in PAGES.items()
        },
        expanded=True,
    )

    if is_live():
        require_login()

    with st.sidebar:
        if is_live():
            st.caption(f"Signed in as {st.session_state.get('user_email', '')}")
            st.button("Sign out", icon=":material/logout:", on_click=sign_out)
        else:
            st.selectbox(
                "Preview state", PREVIEW_STATES, key="preview_state",
                help="See how each page looks with data, while loading, when empty, and when something fails.",
            )
            st.caption("Change light or dark in the top-right menu, under Settings.")

    show_flash()
    page.run()


main()
