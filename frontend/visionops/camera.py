"""The live camera component. The browser part is camera.js."""
from pathlib import Path

import streamlit as st

HTML = """
<div class="frame" data-state="off"><video data-part="video" playsinline muted></video><span>Camera is off</span></div>
<div class="controls">
  <button data-part="start" class="main" disabled>Start</button>
  <button data-part="pause" disabled>Pause</button>
  <button data-part="stop" disabled>Stop</button>
</div>
<div data-part="status" class="status" role="status"></div>
<div data-part="facts" class="status"></div>
"""
CSS = """
.frame { position: relative; aspect-ratio: 4 / 3; border: 1px solid var(--st-border-color);
  border-radius: var(--st-base-radius); background: var(--st-secondary-background-color); overflow: hidden; }
video { width: 100%; height: 100%; object-fit: contain; display: block; }
.frame span { position: absolute; inset: 0; display: none; align-items: center; justify-content: center;
  color: var(--st-text-color); opacity: .7; }
.frame[data-state="off"] span { display: flex; }
.frame[data-state="off"] video { visibility: hidden; }
.frame[data-state="paused"] video { opacity: .5; }
.controls { display: flex; flex-wrap: wrap; gap: .5rem; margin: .75rem 0 .5rem; }
button { font: inherit; color: var(--st-text-color); background: var(--st-background-color); cursor: pointer;
  border: 1px solid var(--st-border-color); border-radius: var(--st-button-radius); padding: .4rem 1rem; }
button.main { color: #fff; background: var(--st-primary-color); border-color: var(--st-primary-color); }
button:hover:not(:disabled) { border-color: var(--st-primary-color); }
button:focus-visible { outline: 2px solid var(--st-primary-color); outline-offset: 2px; }
button:disabled { opacity: .45; cursor: not-allowed; }
.status { font-size: .875rem; color: var(--st-text-color); opacity: .75; min-height: 1.3em; }
.status.problem { opacity: 1; color: var(--st-red-text-color, var(--st-red-color)); }
"""

_camera = st.components.v2.component(
    "visionops_camera", html=HTML, css=CSS, js=Path(__file__).with_name("camera.js").read_text(encoding="utf-8"))


def camera(data: dict, key: str, on_frame) -> None:
    """Show the camera. `data`: ready, asset, every_ms, and the reply to the last frame (id, error)."""
    _camera(data=data, key=key, on_frame_change=on_frame)
