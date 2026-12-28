"""Runs every screen in every state, plus the main interactions and the API client."""
import base64
import io
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

FRONTEND = Path(__file__).parents[1] / "frontend"
sys.path.insert(0, str(FRONTEND))

from visionops import analytics as an  # noqa: E402
from visionops import auth  # noqa: E402
from visionops.components import check_image  # noqa: E402
from visionops.data.api import ApiProvider  # noqa: E402
from visionops.data.provider import PREVIEW_STATES, ApiError, NotConnected  # noqa: E402
from visionops.data.sample import SampleProvider, SampleStore  # noqa: E402

VIEWS = sorted(p.stem for p in (FRONTEND / "views").glob("*.py"))


@pytest.fixture(autouse=True)
def no_backend(monkeypatch):
    for name in ("VISIONOPS_API_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def open_view(name: str, state: str = PREVIEW_STATES[0]) -> AppTest:
    app = AppTest.from_file(str(FRONTEND / "app.py"), default_timeout=60)
    app.session_state["preview_state"] = state
    app.run()
    if name != "dashboard":
        app.switch_page(f"views/{name}.py").run()
    assert not app.exception, app.exception
    return app


def button(app: AppTest, text: str):
    return next(b for b in app.button if b.label == text)


def test_there_are_fourteen_views():
    assert len(VIEWS) == 14


@pytest.mark.parametrize("state", PREVIEW_STATES)
@pytest.mark.parametrize("view", VIEWS)
def test_view_renders_in_every_state(view, state):
    app = open_view(view, state)
    assert len(app.title) == 1
    if view != "datasets":  # it never shows sample records
        assert any("Sample data" in i.value for i in app.info)


@pytest.mark.parametrize("view", ["dashboard", "anomaly_analysis", "incidents", "audit", "research"])
def test_error_state_offers_retry(view):
    app = open_view(view, "Error")
    assert button(app, "Try again")


def test_dashboard_numbers_match_the_records():
    store = SampleStore()
    data = SampleProvider(store).dashboard()
    assert data["machines"] == len(store.assets)
    rejected = sum(r["status"] == "rejected" for r in store.incidents)
    assert data["active_incidents"] + data["resolved_incidents"] + rejected == len(store.incidents)
    assert sum(data["severity"].values()) == data["active_incidents"]
    assert sum(d["anomalous"] for d in data["daily"]) == data["anomalies"]
    assert sum(d["normal"] + d["anomalous"] for d in data["daily"]) == len(store.inspections)


def test_sample_mode_has_no_metrics_and_no_fake_ai():
    provider = SampleProvider(SampleStore())
    assert provider.experiments() == [] and provider.datasets() == []
    assert all(r["heatmap_url"] is None for r in provider.inspections())
    for action in (provider.ask, provider.inspect_image, provider.inspect_dataset_image, provider.load_results, provider.inspect_video,
                   provider.check_frame,
                   provider.upload_document, provider.delete_document, provider.search, provider.start_agent_run):
        with pytest.raises(NotConnected):
            action("anything")


def test_sample_records_are_labelled():
    store = SampleStore()
    for rows in (store.assets, store.inspections, store.incidents, store.documents, store.approvals,
                 store.agent_runs, store.automations):
        assert all(r["id"].startswith("SAMPLE-") for r in rows)


def test_approving_creates_a_ticket():
    app = open_view("agents")
    assert not app.session_state["sample_store"].incidents[0].get("tickets")
    button(app, "Approve").click().run()
    assert not app.exception
    store = app.session_state["sample_store"]
    assert store.incidents[0]["tickets"] and store.incidents[0]["status"] == "assigned"
    assert store.approvals[0]["status"] == "approved" and store.agent_runs[0]["outcome"] == "ticket_created"
    app.switch_page("views/incidents.py").run()
    assert not app.exception and any("Maintenance ticket" in h.value for h in app.subheader)


def test_rejecting_needs_a_reason():
    app = open_view("agents")
    button(app, "Reject").click().run()
    assert app.error[0].value == "Add a reason before rejecting."
    assert app.session_state["sample_store"].approvals[0]["status"] == "pending"


def test_incident_update_is_saved_and_logged():
    app = open_view("incidents")
    next(s for s in app.selectbox if s.label == "Incident to open").select("SAMPLE-INC-002").run()
    button(app, "Mark as resolved").click().run()
    assert "Write a note first." in [e.value for e in app.error]
    app.text_area(key="note_resolved_SAMPLE-INC-002").input("Belt replaced")
    button(app, "Mark as resolved").click().run()
    assert not app.exception
    store = app.session_state["sample_store"]
    assert (store.incidents[1]["status"], store.incidents[1]["resolution"]) == ("resolved", "Belt replaced")
    assert "Status changed from in_progress to resolved" in [r["action"] for r in store.audit_logs]


def test_only_possible_steps_are_offered():
    app = open_view("incidents")
    offered = {}
    for row in app.session_state["sample_store"].incidents:
        next(s for s in app.selectbox if s.label == "Incident to open").select(row["id"]).run()
        assert not app.exception
        offered[row["status"]] = {b.label for b in app.button}
    steps = {"Send for approval", "Reject", "Start work", "Mark as resolved", "Reopen"}
    assert {status: labels & steps for status, labels in offered.items()} == {
        "awaiting_approval": set(), "in_progress": {"Mark as resolved"}, "new": {"Send for approval", "Reject"},
        "assigned": {"Start work"}, "resolved": set(), "rejected": {"Reopen"}}


def test_proposing_a_ticket_by_hand():
    app = open_view("incidents")
    next(s for s in app.selectbox if s.label == "Incident to open").select("SAMPLE-INC-004").run()
    app.text_area(key="work_SAMPLE-INC-004").input("Grind the edge and check it")
    button(app, "Send for approval").click().run()
    assert not app.exception
    store = app.session_state["sample_store"]
    assert store.incidents[3]["status"] == "awaiting_approval" and store.approvals[-1]["status"] == "pending"
    app.switch_page("views/agents.py").run()
    app.button(key=f"approve_{store.approvals[-1]['id']}").click().run()
    assert not app.exception and store.incidents[3]["status"] == "assigned" and store.incidents[3]["tickets"]


def test_confirming_a_detection():
    app = open_view("anomaly_analysis")
    before = len(app.session_state["sample_store"].incidents)
    button(app, "Confirm the defect").click().run()
    assert not app.exception
    incidents = app.session_state["sample_store"].incidents
    assert len(incidents) == before + 1 and incidents[0]["title"].startswith("Anomaly confirmed")
    assert "Confirm the defect" not in [b.label for b in app.button]


def test_changing_the_technician_directory():
    app = open_view("incidents")
    app.text_input(key="technician_name").input("Simulated technician Z")
    button(app, "Add technician").click().run()
    app.toggle(key="active_SAMPLE-TEC-1").set_value(False)
    button(app, "Save technician").click().run()
    assert not app.exception
    people = app.session_state["sample_store"].technicians
    assert people[-1]["name"] == "Simulated technician Z" and people[0]["is_active"] is False


def test_changing_a_user():
    app = open_view("access")
    app.selectbox(key="role_SAMPLE-USR-1").select("engineer")
    app.toggle(key="access_SAMPLE-USR-1").set_value(False)
    button(app, "Save user").click().run()
    assert not app.exception
    person = app.session_state["sample_store"].users[0]
    assert (person["role"], person["is_active"]) == ("engineer", False)


def test_the_api_list_comes_from_the_backend(monkeypatch):
    app = live_view(monkeypatch, "access")
    assert next(m for m in app.metric if m.label == "Endpoints").value == "2"


def test_creating_and_switching_a_rule():
    app = open_view("automation")
    next(t for t in app.text_input if t.label == "Name").input("Night shift")
    button(app, "Create rule").click().run()
    rule = app.session_state["sample_store"].automations[-1]
    assert (rule["name"], rule["is_enabled"]) == ("Night shift", False)
    app.button(key=f"switch_{rule['id']}").click().run()
    assert app.session_state["sample_store"].automations[-1]["is_enabled"] is True


def test_adding_a_machine():
    # The pop-up itself is checked in a browser: AppTest cannot keep a dialog open between clicks.
    provider = SampleProvider(SampleStore())
    machine = {"name": "New line", "category": "bottle", "location": ""}
    provider.create_asset(machine)
    assert provider.assets()[-1]["name"] == "New line"
    with pytest.raises(ApiError, match="already exists"):
        provider.create_asset(machine)


def png(size) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size).save(buffer, "PNG")
    return buffer.getvalue()


def test_image_checks():
    assert check_image(png((200, 200))) is None
    assert "too small" in check_image(png((20, 20)))
    assert "not a readable image" in check_image(b"not an image")
    assert "larger than" in check_image(b"0" * (11 * 1024 * 1024))


def api(handler) -> ApiProvider:
    return ApiProvider("https://backend.test/api/v1", "token-1", httpx.MockTransport(handler))


def test_api_client_sends_the_token_to_the_right_path():
    def handler(request):
        assert str(request.url) == "https://backend.test/api/v1/incidents"
        assert request.headers["authorization"] == "Bearer token-1"
        return httpx.Response(200, json={"items": [{"id": "1"}]})

    assert api(handler).incidents() == [{"id": "1"}]


def test_api_client_sends_decisions():
    def handler(request):
        assert request.url.path == "/api/v1/approvals/a1/decision"
        assert json.loads(request.content) == {"decision": "rejected", "reason": "Duplicate"}
        return httpx.Response(200, json={"id": "a1"})

    assert api(handler).decide("a1", "rejected", "Duplicate") == {"id": "a1"}


def test_api_client_reports_errors_clearly():
    def refused(request):
        return httpx.Response(403, json={"error": {"message": "Not allowed.", "request_id": "r1"}})

    with pytest.raises(ApiError, match="Not allowed.") as caught:
        api(refused).incidents()
    assert caught.value.request_id == "r1"

    for reply in (httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={})):
        with pytest.raises(ApiError, match="could not read"):
            api(lambda request, reply=reply: reply).incidents()

    def offline(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(ApiError, match="could not be reached"):
        api(offline).incidents()


def test_live_mode_asks_for_sign_in(monkeypatch):
    monkeypatch.setenv("VISIONOPS_API_URL", "https://backend.test/api/v1")
    app = AppTest.from_file(str(FRONTEND / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert [t.label for t in app.text_input] == ["Email", "Password"]
    assert len(app.title) == 0


def test_sign_in(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.test")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")

    def accepted(request):
        assert request.url.path == "/auth/v1/token"
        assert request.headers["apikey"] == "sb_publishable_test"
        return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})

    assert auth.sign_in("a@b.test", "pw", httpx.MockTransport(accepted))["access_token"] == "t"
    with pytest.raises(ApiError, match="Sign-in failed"):
        auth.sign_in("a@b.test", "pw", httpx.MockTransport(lambda r: httpx.Response(400, json={})))


# Datasets page -------------------------------------------------------------

def dataset_reply(request: httpx.Request) -> httpx.Response:
    """A stand-in backend with one small made-up dataset, used only by these tests."""
    path = request.url.path.removeprefix("/api/v1/")
    if path.endswith("/file"):
        picture = io.BytesIO()
        Image.new("RGB", (64, 64), "grey").save(picture, "JPEG")
        return httpx.Response(200, content=picture.getvalue())
    if path == "datasets":
        return httpx.Response(200, json={"items": [{
            "id": "mvtec_ad", "name": "MVTec AD", "license": "L", "license_url": "https://l.test",
            "source_url": "https://s.test", "citation": "C", "summary": {
                "images": 4, "categories": 1, "masks": 1, "problems": {"mask is empty": 1},
                "duplicates": {"groups": 0, "extra": 0, "train_and_test": 0, "label_conflicts": 0}}}]})
    if path.endswith("/stats"):
        return httpx.Response(200, json={"items": [
            {"category": "bottle", "split": "train", "label": "normal", "defect_type": None, "images": 2},
            {"category": "bottle", "split": "test", "label": "normal", "defect_type": None, "images": 1},
            {"category": "bottle", "split": "test", "label": "anomaly", "defect_type": "crack", "images": 1}]})
    kind = request.url.params.get("label") or "anomaly"
    return httpx.Response(200, json={"total": 1, "items": [{
        "id": 1, "category": "bottle", "path": "bottle/0.png", "filename": "0.png", "split": "test", "label": kind,
        "defect_type": "crack" if kind == "anomaly" else None, "mask_share": 0.01, "width": 64, "height": 64,
        "bytes": 10, "sha256": "abc", "problems": []}]})


@pytest.mark.parametrize("tab", ["Samples", "Browse images", "Statistics", "About and checks"])
def test_datasets_page_with_a_backend(monkeypatch, tab):
    monkeypatch.setenv("VISIONOPS_API_URL", "https://api.test/api/v1")
    original = ApiProvider.__init__
    monkeypatch.setattr(ApiProvider, "__init__", lambda self, url, token=None: original(
        self, url, token, httpx.MockTransport(dataset_reply)))
    app = AppTest.from_file(str(FRONTEND / "views/datasets.py"), default_timeout=60)
    app.session_state["access_token"] = "t"
    app.run()
    app.segmented_control[1].set_value(tab).run()
    assert not app.exception, app.exception
    assert button(app, "Load VisA records")
    assert app.metric[0].value == "4"
    shown = [s.value for s in app.subheader]
    assert {"Samples": "Defective", "Browse images": "0.png", "Statistics": "Images in each category",
            "About and checks": "Quality checks"}[tab] in shown


# Inspection results ---------------------------------------------------------

RESULT = {
    "status": "completed", "score": 0.8, "threshold": 0.5, "is_anomaly": True, "latency_ms": 10,
    "details": {"distance": 3.0, "distance_threshold": 2.0, "above_normal": 1.0, "normal_images": 40, "regions": [
        {"x": 0.1, "y": 0.2, "width": 0.2, "height": 0.2, "area": 0.03, "score": 0.8}]},
    "model": {"method": "PatchCore", "category": "bottle", "dataset": "mvtec_ad",
              "metrics": {"image_precision": 0.9, "image_recall": 0.8}},
}


def video_frame(second: int, flagged: bool, defective: bool) -> dict:
    return {"timestamp_ms": second * 1000, "score": 0.8 if flagged else 0.2, "is_anomaly": flagged, "latency_ms": 10,
            "has_picture": flagged, "details": {**RESULT["details"], "truth": {
                "is_anomaly": defective, "defect_type": "crack" if defective else None}}}


FRAMES = [video_frame(0, True, True), video_frame(1, True, True), video_frame(2, True, False),
          video_frame(3, False, False)]
VIDEO = {
    "id": "INS-0002", "created_at": "2026-01-01T00:00:00+00:00", "asset_id": "AST-0001", "asset_name": "Line 1",
    "source": "video", "status": "completed", "score": 0.8, "threshold": 0.5, "is_anomaly": True, "latency_ms": 10,
    "heatmap_url": "x", "model": RESULT["model"], "error": None, "details": {
        "video": "Replay of bottles", "replay": "mvtec_ad-bottle", "every_ms": 1000, "processing_ms": 2500,
        "rule": {"min_score": 0.6, "min_frames": 2, "severity": "medium"}, "incident_id": "INC-0009",
        "clip": {"seconds": 3.9, "frames": 40}, "events": [
            {"start_ms": 0, "end_ms": 2000, "peak_ms": 0, "peak_score": 0.8, "frames": 3}]}}
STARTED = []


def inspection_reply(request: httpx.Request) -> httpx.Response:
    path = request.url.path.removeprefix("/api/v1/")
    encoded = base64.b64encode(png((64, 64))).decode()
    if path.startswith("inspections/") and path.endswith("/file"):
        return httpx.Response(200, content=png((64, 64)))
    if path.endswith("/inspect"):
        return httpx.Response(200, json={**RESULT, "heatmap": encoded, "truth": {
            "is_anomaly": False, "defect_type": None, "has_mask": True}})
    if path == "videos":
        return httpx.Response(200, json={"items": [{
            "id": "mvtec_ad-bottle", "category": "bottle", "title": "Replay of bottles", "credit": "C",
            "seconds": 4.0, "segments": [{}, {}]}]})
    if path == "inspections/check":
        return httpx.Response(200, json={**RESULT, "heatmap": encoded})
    if path == "inspections/video":
        STARTED.append(request.content)
        return httpx.Response(202, json={"id": "INS-0002", "status": "processing"})
    if path == "inspections/INS-0002":
        return httpx.Response(200, json=VIDEO)
    if path == "inspections/INS-0002/frames":
        return httpx.Response(200, json={"items": FRAMES})
    row = {**RESULT, "id": "INS-0001", "created_at": "2026-01-01T00:00:00+00:00", "asset_id": "AST-0001",
           "asset_name": "Line 1", "source": "image", "heatmap_url": "inspections/INS-0001/file?view=heatmap"}
    if path == "inspections":
        return httpx.Response(200, json={"items": [row]})
    if path == "inspections/INS-0001":
        return httpx.Response(200, json=row)
    if path == "documents":
        return httpx.Response(200, json={"items": [
            {"id": "DOC-0001", "title": "Motor manual", "pages": 9, "passages": 20, "license": "L", "status": "ready",
             "error": None, "created_at": "2026-01-01T00:00:00+00:00"},
            {"id": "DOC-0002", "title": "Scan", "pages": 1, "passages": None, "license": "L", "status": "failed",
             "error": "The app restarted.", "created_at": "2026-01-01T00:00:00+00:00"}]})
    if path == "search":
        assert json.loads(request.content) == {"query": "grease", "document_id": None, "limit": 5}
        return httpx.Response(200, json={"items": [
            {"id": 1, "document_id": "DOC-0001", "title": "Motor manual", "page": 4, "content": "Use 12 g.",
             "similarity": 0.7}]})
    if path == "conversations":
        return httpx.Response(200, json={"items": [
            {"id": "c0", "title": "Old talk", "created_at": "2026-01-01T00:00:00+00:00"}]})
    if path == "conversations/c0":
        return httpx.Response(200, json={"id": "c0", "messages": [
            {"role": "user", "content": "An old question"},
            {"role": "assistant", "content": "x", "model": "m", "details": ANSWER}]})
    if path == "assistant/ask":
        return httpx.Response(200, json={**ANSWER, "conversation_id": "c1", "model": "m", "answer": "x"})
    if path == "agent/runs" and request.method == "POST":
        STARTED.append(request.content)
        return httpx.Response(202, json={"id": "RUN-0001", "status": "running"})
    if path == "agent/runs/RUN-0001/cancel":
        STARTED.append(b"cancelled")
        return httpx.Response(200, json={"id": "RUN-0001", "status": "cancelled"})
    if path == "agent/runs":
        return httpx.Response(200, json={"items": [RUN]})
    if path == "agent/runs/RUN-0001":
        return httpx.Response(200, json=RUN)
    if path == "approvals":
        return httpx.Response(200, json={"items": [{
            "id": "APR-0001", "action": "create_maintenance_ticket", "status": "pending", "run_id": "RUN-0001",
            "created_at": RUN["created_at"], "payload": {
                "title": "Maintenance: Crack", "severity": "high", "incident_id": "INC-0001", "asset_name": "Line 1",
                "description": "Work:\n1. Use 12 g.", "sources": ANSWER["citations"]}}]})
    if path == "notifications":
        return httpx.Response(200, json={"items": [{"id": 1, "run_id": "RUN-0001", "incident_id": "INC-0001",
                                                    "title": "Approval needed", "message": "Line 1: decide.",
                                                    "created_at": RUN["created_at"]}]})
    if path in ("incidents", "incidents/INC-0001"):
        row = {"id": "INC-0001", "title": "Crack", "severity": "high", "status": "new", "asset_name": "Line 1",
               "created_at": RUN["created_at"], "events": [], "tickets": []}
        return httpx.Response(200, json=row if path.endswith("1") else {"items": [row]})
    if path == "anomalies":
        return httpx.Response(200, json={"items": [
            {"id": 1, "inspection_id": "INS-0001", "asset_name": "Line 1", "kind": "region", "score": 0.8, "area": 0.03,
             "verdict": None, "created_at": "2026-01-01T00:00:00+00:00"}]})
    if path == "openapi.json":
        return httpx.Response(200, json={"paths": {"/api/v1/me": {"get": {"summary": "Me"}},
                                                   "/api/v1/users": {"get": {"summary": "Users"}}}})
    if path == "users":
        return httpx.Response(200, json={"items": [{"id": "u1", "name": "A", "role": "admin", "is_active": True,
                                                    "created_at": "2026-01-01T00:00:00+00:00"}]})
    if path == "technicians":
        return httpx.Response(200, json={"items": [{"id": "TEC-0001", "name": "Simulated technician A", "skills": ["bottle"],
                                                    "max_open": 3, "is_active": True, "open_jobs": 0}]})
    if path == "priority-rules":
        return httpx.Response(200, json={"items": [
            {"name": "Flagged", "priority": "medium", "min_score": 0, "min_flagged": 1}]})
    if path == "assets":
        return httpx.Response(200, json={"items": [{"id": "AST-0001", "name": "Line 1", "category": "bottle"}]})
    return dataset_reply(request)


def live_view(monkeypatch, name: str) -> AppTest:
    monkeypatch.setenv("VISIONOPS_API_URL", "https://api.test/api/v1")
    original = ApiProvider.__init__
    monkeypatch.setattr(ApiProvider, "__init__", lambda self, url, token=None: original(
        self, url, token, httpx.MockTransport(inspection_reply)))
    app = AppTest.from_file(str(FRONTEND / f"views/{name}.py"), default_timeout=60)
    app.session_state["access_token"] = "t"
    app.run()
    assert not app.exception, app.exception
    return app


def test_checking_a_dataset_image(monkeypatch):
    app = live_view(monkeypatch, "visual_inspection")
    app.segmented_control[0].set_value("Use a dataset test image").run()
    button(app, "Run inspection").click().run()
    assert not app.exception, app.exception
    shown = {m.label: m.value for m in app.metric}
    assert shown == {"Anomaly score": "0.80", "Distance from normal": "1.50x", "More unusual than": "100% of normal",
                     "Category": "Bottle", "Model time": "10 ms"}
    assert any("Model is wrong" in b.value or "model is wrong" in b.value for b in app.markdown)
    app.run()
    assert app.metric  # the result stays when the page refreshes
    app.selectbox[2].select("normal").run()
    assert button(app, "Run inspection")


def test_reviewing_a_saved_inspection(monkeypatch):
    app = live_view(monkeypatch, "anomaly_analysis")
    assert "Anomaly score" in [m.label for m in app.metric]
    assert any("flagged 80% of the defective ones" in c.value for c in app.caption)


def test_checking_a_replay_video(monkeypatch):
    STARTED.clear()
    app = live_view(monkeypatch, "video_inspection")
    app.number_input[0].set_value(3)
    button(app, "Start inspection").click().run()
    assert not app.exception, app.exception
    sent = dict(pair.split("=") for pair in STARTED[0].decode().split("&"))
    assert sent == {"asset_id": "AST-0001", "video_id": "mvtec_ad-bottle", "every_seconds": "1.0", "min_score": "0.6",
                    "create_incident": "true", "min_frames": "3", "severity": "medium"}
    shown = {m.label: m.value for m in app.metric}
    assert shown == {"Frames checked": "4 of 40", "Flagged frames": "3", "Right verdicts": "3 of 4",
                     "Model time per frame": "10 ms", "Total processing": "2.5 s"}
    assert any("INC-0009" in w.value for w in app.warning)
    moment = next(s for s in app.selectbox if s.label == "Flagged moment")
    moment.select(2000).run()
    assert any("false alarm" in c.value for c in app.caption)  # a wrong verdict is shown as wrong
    assert any("not continuous real-time" in c.value for c in app.caption)


def test_a_failed_video_shows_the_reason(monkeypatch):
    monkeypatch.setitem(VIDEO, "status", "failed")
    monkeypatch.setitem(VIDEO, "error", "The app restarted.")
    app = live_view(monkeypatch, "video_inspection")
    button(app, "Start inspection").click().run()
    assert "The app restarted." in [e.value for e in app.error]


def test_uploaded_videos_are_sent_as_files():
    def handler(request):
        assert request.url.path == "/api/v1/inspections/video"
        assert b'filename="my.mp4"' in request.content and b'name="every_seconds"' in request.content
        return httpx.Response(202, json={"id": "INS-0002"})

    api(handler).inspect_video("AST-0001", {"every_seconds": 2}, upload=("my.mp4", b"x", "video/mp4"))


def test_webcam_page_with_a_backend(monkeypatch):
    app = live_view(monkeypatch, "webcam_inspection")  # the camera itself needs a browser
    assert [s.value for s in app.subheader] == ["Camera", "Last checked frame"]
    app.session_state["camera_last"] = {"result": {**RESULT, "heatmap": None}, "content": png((64, 64)),
                                        "asset": "AST-0001"}
    app.session_state["camera_log"] = [{"created_at": "2026-01-01T00:00:00+00:00", "score": 0.8, "is_anomaly": True,
                                        "model_ms": 10, "server_ms": 50}]
    app.run()
    assert not app.exception, app.exception
    shown = {m.label: m.value for m in app.metric}
    assert (shown["Frames checked"], shown["Typical model time"], shown["Typical server time"]) == ("1", "10 ms", "50 ms")
    button(app, "Save this frame").click().run()
    assert not app.exception and not app.error


# Manuals and the assistant --------------------------------------------------

ANSWER = {
    "answered": "partly", "statements": [{"text": "Use 12 g. ![x](https://evil.test/a.png)", "sources": [2]}],
    "missing": "the interval", "removed": 1, "notes": ["No machine called M-102 is registered here."],
    "searched_for": "How much grease?", "machine": None,
    "citations": [{"number": 2, "kind": "manual", "id": "DOC-0001", "title": "Motor manual", "page": 4,
                   "text": "Use 12 g."}]}


def test_searching_the_manuals(monkeypatch):
    app = live_view(monkeypatch, "knowledge")
    assert any("The app restarted." in w.value for w in app.warning)  # why a manual failed
    next(t for t in app.text_input if t.label == "What are you looking for?").input("grease")
    button(app, "Search").click().run()
    assert not app.exception and not app.error
    assert "Use 12 g." in [t.value for t in app.text]
    assert any("Page 4" in m.value for m in app.markdown)


def test_asking_the_assistant(monkeypatch):
    app = live_view(monkeypatch, "assistant")
    app.chat_input[0].set_value("How much?").run()
    assert not app.exception and not app.error
    assert [m.name for m in app.chat_message] == ["user", "assistant"]
    shown = " ".join(m.value for m in app.markdown)
    assert "Use 12 g" in shown and ":gray-badge[2]" in shown
    assert "![x](" not in shown  # text from the model can never load a picture or a link
    assert any("page 4" in e.label for e in [*app.expander, *app.status])
    assert any("the interval" in i.value for i in app.info)
    assert any("were removed" in c.value for c in app.caption)
    assert app.session_state["conversation_id"] == "c1"
    button(app, "New conversation").click().run()
    assert not app.chat_message and app.session_state["conversation_id"] is None


def test_opening_an_earlier_conversation(monkeypatch):
    app = live_view(monkeypatch, "assistant")
    next(s for s in app.selectbox if s.label == "Earlier conversations").select_index(0).run()
    assert not app.exception and not app.error
    assert len(app.chat_message) == 2 and app.session_state["conversation_id"] == "c0"


def run_step(number: int, tool: str, status: str, chosen_by: str, output: dict) -> dict:
    return {"step_no": number, "tool": tool, "status": status, "chosen_by": chosen_by, "why": "![x](http://x)",
            "input": {"query": "grease"}, "output": output, "latency_ms": 1200}


RUN = {
    "id": "RUN-0001", "goal": "Investigate INC-0001", "status": "waiting_approval", "outcome": "ticket_proposed",
    "incident_id": "INC-0001", "created_at": "2026-01-01T00:00:00+00:00", "error": None, "model": "m",
    "tokens_used": 5000, "approvals": [{"id": "APR-0001", "status": "pending", "reason": None}],
    "report": {"findings": [{"text": "It was flagged.", "sources": [2]}], "safety": [],
               "recommendations": [{"text": "Use 12 g. ![x](http://x)", "sources": [2]}], "missing": "the cause",
               "removed": 1, "evidence": "partial", "gaps": ["No safety procedure was found."],
               "sources": ANSWER["citations"]},
    "steps": [run_step(1, "get_inspection_result", "completed", "rule", {"sources": [], "note": "Nothing found."}),
              run_step(2, "create_maintenance_ticket", "blocked", "model", {"error": "Not allowed."})]}


def test_following_an_investigation(monkeypatch):
    app = live_view(monkeypatch, "agents")
    shown = " ".join(m.value for m in app.markdown)
    assert "Use 12 g" in shown and ":gray-badge[2]" in shown and "waits for a decision" in shown
    assert "![x](" not in shown  # text from the model can never load a picture or a link
    steps = [e.label for e in [*app.expander, *app.status]]
    assert any("Fixed step" in s for s in steps) and any("Chosen by the model" in s and "Blocked" in s for s in steps)
    assert any("Not allowed" in e.value for e in app.error)
    assert any("No safety procedure" in i.value and "the cause" in i.value for i in app.info)
    assert any("were removed" in c.value for c in app.caption)
    assert "Line 1: decide." in [t.value for t in app.text]


def test_starting_and_cancelling_an_investigation(monkeypatch):
    STARTED.clear()
    app = live_view(monkeypatch, "agents")
    button(app, "Start investigation").click().run()
    button(app, "Cancel this run").click().run()
    assert not app.exception
    assert json.loads(STARTED[0]) == {"incident_id": "INC-0001"} and STARTED[1] == b"cancelled"


def test_starting_from_an_incident(monkeypatch):
    STARTED.clear()
    app = live_view(monkeypatch, "incidents")
    button(app, "Investigate with the agent").click().run()
    assert not app.exception and json.loads(STARTED[0]) == {"incident_id": "INC-0001"}


def test_a_running_investigation(monkeypatch):
    monkeypatch.setitem(RUN, "status", "running")
    monkeypatch.setitem(RUN, "report", None)
    monkeypatch.setitem(RUN, "outcome", None)
    app = live_view(monkeypatch, "agents")
    assert any("Working" in c.value for c in app.caption)


# Analytics page ------------------------------------------------------------

def records() -> dict:
    """Small records with answers that can be checked by hand."""
    def seen(n, day, flagged, verdict=None, score=0.6, **more):
        return {"id": f"INS-{n}", "asset_id": "AST-0001", "asset_name": "Line 1", "category": "bottle", "source": "image",
                "status": "completed", "score": score, "threshold": 0.5, "is_anomaly": flagged, "verdict": verdict,
                "latency_ms": 100 * n, "created_at": f"2026-12-0{day}T23:59:59+00:00", "defect_type": None,
                "method": "PatchCore", **more}

    def reported(n, status, **times):
        return {"id": f"INC-{n}", "asset_id": "AST-0001", "asset_name": "Line 1", "severity": "high", "status": status,
                "created_at": "2026-12-01T00:00:00+00:00",
                **dict.fromkeys(("ticket_at", "assigned_at", "started_at", "closed_at")), **times}

    def fired(status, agent_status=None, error=None):
        return {"rule_id": "RUL-1", "status": status, "agent_status": agent_status, "error": error,
                "created_at": "2026-12-01T00:00:00+00:00", "asset_id": "AST-0001"}

    run = {"trigger": "manual", "outcome": None, "created_at": "2026-12-01T00:00:00+00:00", "finished_at": None,
           "asset_id": "AST-0001"}
    ask = {"action": "create_ticket", "incident_id": "INC-1", "asset_id": "AST-0001",
           "created_at": "2026-12-01T00:00:00+00:00"}
    return {
        "start": "2026-12-01", "end": "2026-12-03", "asset_ids": [], "limit": 5000, "truncated": [],
        "own_inspections_only": False,
        "inspections": [
            seen(1, 1, True, "confirmed", defect_type="crack"), seen(2, 1, True, "false_alarm"), seen(3, 3, True),
            seen(4, 3, False, score=0.25), seen(5, 3, None, status="failed", score=None)],
        "incidents": [
            reported(1, "resolved", ticket_at="2026-12-01T01:00:00+00:00", closed_at="2026-12-01T10:00:00+00:00"),
            reported(2, "assigned", ticket_at="2026-12-01T03:00:00+00:00"),
            reported(3, "rejected", closed_at="2026-12-01T00:30:00+00:00")],
        "agent_runs": [{**run, "id": f"RUN-{n}", "status": s} for n, s in
                       enumerate(("completed", "waiting_approval", "failed", "running"))],
        "automation_runs": [
            fired("started", "completed"), fired("started", "failed"), fired("skipped", error="Groq is not set up."),
            fired("skipped", error="Another rule already started the agent."), fired("started", "running")],
        "approvals": [
            {**ask, "id": "APR-1", "status": "approved", "decided_at": "2026-12-01T02:00:00+00:00"},
            {**ask, "id": "APR-2", "status": "pending", "decided_at": None}]}


def test_analytics_calculations():
    data, first, last = records(), date(2026, 12, 1), date(2026, 12, 3)
    assert [(d["normal"], d["anomalous"]) for d in an.anomalies_over_time(data["inspections"], first, last)] == [
        (0, 2), (0, 0), (1, 1)]  # the day without records is there, and the failed inspection is not counted
    reviews = an.review_counts(data["inspections"])
    assert (reviews["inspections"], reviews["flagged"], reviews["unreviewed"], reviews["confirmed_share"]) == (4, 3, 1, 0.5)
    assert an.known_defect_types(data["inspections"]) == [
        {"category": "bottle", "defect_type": "crack", "images": 1, "flagged": 1}]
    assert sorted(r["ratio"] for r in an.score_ratios(data["inspections"])) == [0.5, 1.2, 1.2, 1.2]
    assert an.live_models(data["inspections"])[0]["median_latency_ms"] == 250
    times = {t["stage"]: (t["incidents"], t["median_hours"]) for t in an.response_times(data["incidents"])}
    assert times == {"Ticket approved": (2, 2), "Technician assigned": (0, None), "Work started": (0, None),
                     "Resolved": (1, 10)}  # the rejected incident is left out
    machine = an.by_machine(data["incidents"])[0]
    assert (machine["incidents"], machine["resolved"], machine["pending"], machine["rejected"]) == (3, 1, 1, 1)
    agent, auto = an.agent_summary(data["agent_runs"]), an.automation_summary(data["automation_runs"])
    assert (agent["done"], agent["ended"]) == (2, 3) and (auto["counts"]["succeeded"], auto["judged"]) == (1, 3)
    assert auto["reasons"] == [{"reason": "Groq is not set up.", "times": 1}]
    decisions = an.approval_summary(data["approvals"])
    assert (decisions["approval_rate"], decisions["median_decision_hours"]) == (1, 2)


def test_analytics_never_fills_in_a_missing_rate():
    empty = {k: [] if isinstance(v, list) else v for k, v in records().items()}
    assert an.agent_summary([])["completion"] is None and an.automation_summary([])["success"] is None
    assert an.approval_summary([])["approval_rate"] is None and an.review_counts([])["confirmed_share"] is None
    text = an.report(empty, True, [], [])
    assert "not enough records" in text and "Not measured yet" in text and "%" not in text


def test_reports_say_what_kind_of_numbers_they_hold():
    assert "Measured: every number" in an.report(records(), True, ["Line 1"], [])
    assert "ILLUSTRATIVE ONLY" in an.report(records(), False, [], [])


def test_analytics_page_with_a_backend(monkeypatch):
    asked = []

    def reply(request):
        path = request.url.path.removeprefix("/api/v1/")
        if path == "analytics":
            asked.append(request.url.params)
            return httpx.Response(200, json={**records(), "own_inspections_only": True, "truncated": ["incidents"]})
        if path == "experiments":
            scores = [("PaDiM", 0.9), ("PatchCore", 0.98)]
            return httpx.Response(200, json={"items": [
                {"dataset": "mvtec_ad", "method": m, "category": "bottle", "seed": 0, "commit_sha": "abc",
                 "image_auroc": v} for m, v in scores]})
        return httpx.Response(200, json={"items": [{"id": f"AST-000{n}", "name": f"Line {n}", "category": "bottle",
                                                    "location": None} for n in (1, 2)]})

    app = AppTest.from_file(str(FRONTEND / "app.py"), default_timeout=60)
    monkeypatch.setenv("VISIONOPS_API_URL", "https://api.test/api/v1")
    original = ApiProvider.__init__
    monkeypatch.setattr(ApiProvider, "__init__", lambda self, url, token=None: original(
        self, url, token, httpx.MockTransport(reply)))
    app.session_state["access_token"], app.session_state["token_expires_at"] = "t", time.time() + 600
    app.run()
    app.switch_page("views/research.py").run()
    assert not app.exception, app.exception
    shown = {m.label: m.value for m in app.metric}
    assert (shown["Flagged inspections"], shown["Incidents reported"], shown["Agent completion"],
            shown["Automation success"], shown["Approval rate"]) == ("3", "3", "67%", "33%", "100%")
    assert not any("Illustrative" in c.value for c in app.caption) and any("Measured" in c.value for c in app.caption)
    assert any("only your own inspections" in i.value for i in app.info)
    assert any("Only the newest 5000 records of incidents" in w.value for w in app.warning)
    next(m for m in app.multiselect if m.label == "Incident severity").select("low").run()
    text = " ".join(m.value for m in app.markdown)
    assert "Only incidents of severity: Low." in text and "of the person who made this report" in text
    assert {m.label: m.value for m in app.metric}["Incidents reported"] == "0"
    next(m for m in app.multiselect if m.label == "Machines").select("AST-0002").run()
    assert not app.exception and asked[-1].get_list("asset_id") == ["AST-0002"] and asked[-1]["start"] < asked[-1]["end"]


# The system check ----------------------------------------------------------

def test_the_system_check_page(monkeypatch):
    def reply(request):
        part = request.url.path.rpartition("/")[2]
        if "/system/checks/" not in request.url.path:
            return httpx.Response(200, content=b"PK") if part == "backup" else inspection_answers(request)
        if part == "storage":
            return httpx.Response(503, json={"error": {"message": "Storage is down.", "request_id": "r"}})
        return httpx.Response(200, json={"part": part, "state": "attention" if part == "agent" else "working",
                                         "detail": f"About {part}", "milliseconds": 5,
                                         "checked_at": "2026-01-01T00:00:00+00:00"})

    inspection_answers = inspection_reply
    monkeypatch.setitem(globals(), "inspection_reply", reply)
    app = live_view(monkeypatch, "access")
    button(app, "Check all services").click().run()
    assert not app.exception and [w.value for w in app.warning] == ["5 of 7 services are working."]
    shown = [t.value for t in app.text]
    assert "Picture storage: Storage is down." in shown and "Investigation agent: About agent" in shown
    button(app, "Prepare backup").click().run()
    assert not app.exception and app.session_state["backup"][1] == b"PK"


def test_the_system_check_needs_the_backend():
    app = open_view("access")
    assert button(app, "Check all services").disabled and button(app, "Prepare backup").disabled
