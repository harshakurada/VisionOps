"""Runs the API against a real Postgres and PostgREST. GitHub Actions provides both."""
import io
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

jwt = pytest.importorskip("jwt")
pytest.importorskip("fastapi")
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from visionops_api.auth import TokenVerifier  # noqa: E402
from visionops_api.db import Database  # noqa: E402
from visionops_api.files import FileStore  # noqa: E402
from visionops_api.main import create_app  # noqa: E402
from visionops_data.images import render  # noqa: E402
from visionops_data.store import NotPrepared  # noqa: E402

URL = "https://project.test"
KEY = ec.generate_private_key(ec.SECP256R1())
USERS = {name: f"00000000-0000-0000-0000-00000000000{n}" for name, n in
         [("admin", "a"), ("engineer", "b"), ("operator", "c"), ("stranger", "d")]}


def token(who: str, key=KEY, **changes) -> str:
    claims = {"sub": USERS[who], "aud": "authenticated", "iss": f"{URL}/auth/v1",
              "exp": int(time.time()) + 600, **changes}
    return jwt.encode(claims, key, algorithm="ES256")


@pytest.fixture(scope="module")
def research():
    """A stand-in for the published files, with three generated pictures. The real one is in test_datasets.py."""
    shared = {"category": "bottle", "width": 80, "height": 60, "bytes": 10, "sha256": "x", "problems": [],
              "mode": "RGB", "defect_type": None, "mask_path": None, "mask_share": None, "label": "normal"}
    rows = [
        {**shared, "path": "bottle/train/good/0.png", "official_split": "train", "split": "train"},
        {**shared, "path": "bottle/train/good/1.png", "official_split": "train", "split": "validation"},
        {**shared, "path": "bottle/test/crack/0.png", "official_split": "test", "split": "test", "label": "anomaly",
         "defect_type": "wick,spot (a)", "mask_path": "bottle/mask.png", "mask_share": 0.1},
    ]
    indexes = {"mvtec_ad": {"id": "mvtec_ad", "prepared_at": "2026-01-01T00:00:00+00:00", "summary": {"images": 3},
                            "images": rows}}
    published = {}

    def get(where, name):
        if name not in where:
            raise NotPrepared(name)
        return where[name]

    def picture(dataset, path, mask_path, view, size):
        return render(io.BytesIO(photo((80, 60))), mask_path and io.BytesIO(photo((80, 60))), view, size)

    return SimpleNamespace(published=published, results=lambda: get(published, "results"), picture=picture,
                           index=lambda dataset: get(indexes, dataset),
                           test_image=lambda dataset, path: (photo(), photo()))


def storage(request: httpx.Request, saved={}) -> httpx.Response:
    """A stand-in for Supabase storage."""
    if request.headers["apikey"] != "secret":
        return httpx.Response(401)
    if request.method == "POST":
        saved[request.url.path] = request.content
    found = saved.get(request.url.path)
    return httpx.Response(200, content=found) if found else httpx.Response(400, json={"error": "not_found"})


@pytest.fixture(scope="module")
def client(research, tmp_path_factory):
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=KEY.public_key()))
    db = Database(os.environ["POSTGREST_URL"], "test-key")
    return TestClient(create_app(
        db, TokenVerifier(URL, keys), research, FileStore(URL, "secret", httpx.MockTransport(storage)),
        stand_in_model, replay_library(tmp_path_factory.mktemp("videos"))))


def replay_library(folder):
    """Two products for 2 seconds each: a white one, labelled defective, and a black one, labelled normal."""
    from make_videos import encode

    encode(folder / "clip.mp4", [Image.new("RGB", (64, 64), shade) for shade in ("white", "black")])
    segments = [{"start_ms": i * 2000, "end_ms": i * 2000 + 2000, "path": "x", "is_anomaly": i == 0,
                 "defect_type": None if i else "crack"} for i in range(2)]
    items = [{"id": f"mvtec_ad-{c}", "category": c, "title": f"Replay: {c}", "segments": segments, "seconds": 4.0}
             for c in ("bottle", "cable")]
    return SimpleNamespace(items=lambda: items, path=lambda video_id: folder / "clip.mp4")


def stand_in_model(content, weights_path, picture=None):
    """Tests the API around the model. The real model is tested in test_vision.py and test_hosting.py."""
    if weights_path == "broken.npz":
        raise RuntimeError("no server")
    with Image.open(io.BytesIO(content)) as image:
        white = image.convert("L").getpixel((0, 0)) > 128 or image.width > 64  # every video here is 64 wide
    return {"score": 0.8 if white else 0.1, "threshold": 0.5, "is_anomaly": white, "latency_ms": 12,
            "heatmap": photo((8, 8), "JPEG"),
            "details": {"distance": 3.0, "distance_threshold": 2.0, "regions": []}}


def photo(size=(100, 80), kind="PNG", **options) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size).save(out, kind, **options)
    return out.getvalue()


@pytest.fixture
def call(client):
    def send(who, method, path, status=200, **kwargs):
        headers = {"Authorization": f"Bearer {token(who)}"} if who else {}
        response = client.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        assert response.status_code == status, response.text
        if status >= 400:
            error = response.json()["error"]
            assert error["message"] and error["request_id"] == response.headers["x-request-id"]
            return error
        return response.json()

    return send


def psql(sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(["psql", os.environ["DATABASE_URL"], "-v", "ON_ERROR_STOP=1", "-c", sql],
                          capture_output=True, text=True)


def test_health_needs_no_login(call):
    assert call(None, "GET", "/health") == {"status": "ok", "database": "ready"}


def test_health_reports_a_missing_database():
    app = create_app(Database("http://127.0.0.1:9", "k"), object())
    assert TestClient(app).get("/api/v1/health").json()["database"] == "database_unavailable"


def test_first_account_is_admin_and_later_ones_are_not(call):
    assert call("admin", "GET", "/me")["role"] == "admin"
    assert call("engineer", "GET", "/me") == {"id": USERS["engineer"], "name": "Test Engineer", "role": "engineer"}
    assert call("operator", "GET", "/me")["role"] == "operator"
    assert call("stranger", "GET", "/me", 403)["code"] == "no_profile"


def test_every_other_endpoint_needs_login(client):
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        for method in methods:
            if path.endswith("/health"):
                continue
            url = path.replace("{", "").replace("}", "")
            assert client.request(method.upper(), url, json={}).status_code == 401, (method, path)
            checked += 1
    assert checked >= 20


@pytest.mark.parametrize("bad", [
    {"exp": 1}, {"aud": "other"}, {"iss": "https://evil.test/auth/v1"}, {"sub": "not-a-uuid"},
    {"key": ec.generate_private_key(ec.SECP256R1())},
])
def test_bad_tokens_are_refused(client, bad):
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token('admin', **bad)}"})
    assert response.status_code == 401


def test_unsigned_token_is_refused(client):
    unsigned = jwt.encode({"sub": USERS["admin"], "aud": "authenticated", "iss": f"{URL}/auth/v1",
                           "exp": int(time.time()) + 600}, None, algorithm="none")
    assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401


def test_roles(call):
    rule = {"name": "r", "trigger": "anomaly_detected", "min_score": 0.5, "action": "start_agent_run"}
    for who in ("operator", "engineer"):
        call(who, "POST", "/automations", 403, json=rule)
        call(who, "POST", "/assets", 403, json={"name": "x", "category": "bottle"})
        call(who, "GET", "/audit-logs", 403)
    call("operator", "PATCH", "/incidents/INC-0001", 403, json={"status": "resolved"})
    call("operator", "POST", "/approvals/APR-9001/decision", 403, json={"decision": "approved"})


def test_machines(call):
    new = call("admin", "POST", "/assets", 201, json={"name": " Line 1 ", "category": "bottle"})
    assert new["name"] == "Line 1" and new["id"].startswith("AST-")
    assert new["id"] in [a["id"] for a in call("operator", "GET", "/assets")["items"]]
    assert "already exists" in call("admin", "POST", "/assets", 409,
                                    json={"name": "Line 1", "category": "bottle"})["message"]


def test_incident_life(call):
    new = call("operator", "POST", "/incidents", 201, json={
        "title": "Leak", "asset_id": "AST-9001", "severity": "low", "description": "Oil"})
    assert (new["status"], new["asset_name"]) == ("open", "Test machine")
    path = f"/incidents/{new['id']}"
    changed = call("engineer", "PATCH", path, json={"status": "scheduled", "severity": "low", "assignee": "Asha"})
    assert [e["event"] for e in changed["events"]] == [
        "Incident created", "Status changed from open to scheduled", "Assignee changed from none to Asha"]
    assert changed["events"][1]["actor"] == "Test Engineer"
    assert call("engineer", "PATCH", path, json={"assignee": None})["assignee"] is None
    logged = [r["action"] for r in call("admin", "GET", "/audit-logs")["items"] if r["target_id"] == new["id"]]
    assert sorted(logged) == sorted(e["event"] for e in call("operator", "GET", path)["events"])


def test_bad_input(call):
    good = {"title": "T", "asset_id": "AST-9001", "severity": "low"}
    for change in ({"title": " "}, {"severity": "huge"}, {"surprise": 1}, {"title": "x" * 201}):
        call("operator", "POST", "/incidents", 422, json={**good, **change})
    call("operator", "POST", "/incidents", 404, json={**good, "asset_id": "AST-0000"})
    call("operator", "GET", "/incidents/INC-999999", 404)
    call("operator", "GET", "/incidents/eq.1,or=(1)", 422)
    call("engineer", "PATCH", "/incidents/INC-999999", 404, json={"status": "open"})
    call("engineer", "PATCH", "/incidents/INC-999999", 422, json={"status": None})
    call("operator", "GET", "/nowhere", 404)


def test_approvals(call):
    path = "/approvals/APR-9001/decision"
    made = call("engineer", "POST", path, json={"decision": "approved"})
    incident = call("operator", "GET", f"/incidents/{made['incident_id']}")
    assert (incident["title"], incident["inspection_id"]) == ("Proposed", "INS-9001")
    assert "already decided" in call("engineer", "POST", path, 409, json={"decision": "approved"})["message"]

    path = "/approvals/APR-9002/decision"
    assert "Add a reason" in call("engineer", "POST", path, 422, json={"decision": "rejected"})["message"]
    assert call("engineer", "POST", path, json={"decision": "rejected", "reason": "No"})["incident_id"] is None


def test_a_failed_approval_changes_nothing(call):
    call("engineer", "POST", "/approvals/APR-9003/decision", 404, json={"decision": "approved"})
    status = {a["id"]: a["status"] for a in call("operator", "GET", "/approvals")["items"]}
    assert status["APR-9003"] == "pending"


def test_rules(call):
    rule = call("admin", "POST", "/automations", 201, json={
        "name": "Night", "trigger": "anomaly_detected", "min_score": 0.7, "action": "start_agent_run"})
    assert rule["is_enabled"] is False
    call("admin", "PATCH", f"/automations/{rule['id']}", json={"is_enabled": True})
    listed = {r["id"]: r for r in call("operator", "GET", "/automations")["items"]}
    assert listed[rule["id"]]["is_enabled"] is True
    assert call("operator", "GET", f"/automations/{rule['id']}/runs") == {"items": []}
    call("admin", "PATCH", "/automations/RUL-999999", 404, json={"is_enabled": True})


def test_reads_match_the_contract(call):
    row = call("operator", "GET", "/inspections")["items"][0]
    assert {"id", "asset_name", "score", "threshold", "is_anomaly", "heatmap_url"} <= row.keys()
    assert [s["step_no"] for s in call("operator", "GET", "/agent/runs/RUN-9001")["steps"]] == [1, 2]
    assert call("operator", "GET", "/experiments")["items"][0]["image_auroc"] == 0.5
    assert call("operator", "GET", "/documents") == {"items": []}
    assert call("operator", "GET", "/agent/runs")["items"][0]["id"] == "RUN-9001"


def test_dashboard_matches_the_records(call):
    data = call("operator", "GET", "/dashboard/summary")
    incidents = call("operator", "GET", "/incidents")["items"]
    active = [i for i in incidents if i["status"] != "resolved"]
    assert data["active_incidents"] == len(active) == sum(data["severity"].values())
    assert data["machines"] == len(call("operator", "GET", "/assets")["items"])
    assert data["anomalies"] == 1
    assert sum(d["normal"] + d["anomalous"] for d in data["daily"]) == 2
    assert 1 <= len(data["activity"]) <= 6


def test_unbuilt_features_say_so(call):
    for path in ("/documents", "/assistant/ask", "/agent/runs"):
        assert call("admin", "POST", path, 503)["code"] == "not_available"


def result(category, weights, method="PatchCore"):
    return {"dataset": "mvtec_ad", "category": category, "method": method, "seed": 0, "config": {},
            "commit_sha": "abc", "metrics": {"image_auroc": 0.9, "image_precision": 0.8, "image_recall": 0.7},
            "model": {"weights_path": weights, "threshold": 2.0} if weights else None}


def publish(research, *items):
    research.published["results"] = {"run": "r1", "commit_sha": "abc", "items": items}


def send_photo(call, status=201, content=None, **data):
    return call("operator", "POST", "/inspections/image", status, data={"asset_id": "AST-9001", **data},
                files={"file": ("p.png", photo() if content is None else content, "image/png")})


def test_inspection_life(client, call, research):
    assert send_photo(call, 503)["code"] == "no_model"
    assert call("admin", "POST", "/experiments/import", 503)["code"] == "no_results"
    publish(research, result("bottle", "old.npz"), result("bottle", None, "PaDiM"))
    call("engineer", "POST", "/experiments/import", 403)
    assert call("admin", "POST", "/experiments/import") == {"run": "r1", "results": 2}
    publish(research, result("bottle", "new.npz"), result("bottle", None, "PaDiM"))
    for _ in range(2):  # loading again must not add duplicates
        call("admin", "POST", "/experiments/import")
    assert len([e for e in call("operator", "GET", "/experiments")["items"] if e["commit_sha"] == "abc"]) == 2
    assert [m["category"] for m in call("operator", "GET", "/models")["items"]] == ["bottle"]
    assert psql("select 'ACTIVE:' || weights_path from public.model_versions where is_active").stdout.count(
        "ACTIVE:new.npz") == 1

    made = send_photo(call, source="webcam")
    assert (made["source"], made["score"], made["is_anomaly"], made["asset_name"]) == (
        "webcam", 0.8, True, "Test machine")
    assert made["model"]["metrics"]["image_auroc"] == 0.9 and made["heatmap"]
    saved = call("operator", "GET", f"/inspections/{made['id']}")
    assert saved["details"]["distance"] == 3.0 and saved["heatmap_url"].endswith("view=heatmap")
    assert "heatmap_path" not in saved
    headers = {"Authorization": f"Bearer {token('operator')}"}
    for view, size in (("original", (100, 80)), ("heatmap", (8, 8))):
        reply = client.get(f"/api/v1/inspections/{made['id']}/file", params={"view": view}, headers=headers)
        assert Image.open(io.BytesIO(reply.content)).size == size
    call("operator", "GET", "/inspections/INS-9001/file", 404)
    assert call("admin", "GET", "/audit-logs")["items"][0]["action"] == "Inspection completed"


def test_unusable_photos_are_refused(call):
    send_photo(call, 422, b"not an image")
    send_photo(call, 422, photo(kind="GIF"))
    send_photo(call, 422, photo((20, 200)))
    send_photo(call, 413, b"0" * (10 * 1024 * 1024 + 1))
    send_photo(call, 404, asset_id="AST-0000")
    send_photo(call, 422, asset_id="eq.1")


def test_sideways_phone_photos_are_turned():
    from visionops_api.inspection_routes import checked_photo

    tag = Image.Exif()
    tag[274] = 6
    content, small = checked_photo(photo((100, 80), "JPEG", exif=tag))
    assert Image.open(io.BytesIO(content)).size == Image.open(io.BytesIO(small)).size == (80, 100)
    plain = photo()
    assert checked_photo(plain)[0] == plain  # an upright photo reaches the model unchanged


def test_a_failed_model_saves_nothing(call, research):
    before = len(call("operator", "GET", "/inspections")["items"])
    publish(research, result("bottle", "broken.npz"))
    call("admin", "POST", "/experiments/import")
    assert send_photo(call, 503)["code"] == "model_unavailable"
    publish(research, result("bottle", "new.npz"))
    call("admin", "POST", "/experiments/import")
    assert len(call("operator", "GET", "/inspections")["items"]) == before


def start_video(call, status=202, content=None, who="operator", **data):
    sent = {"files": {"file": ("my clip.mp4", content, "video/mp4")}} if content is not None else {}
    return call(who, "POST", "/inspections/video", status, data={"asset_id": "AST-9001", **data}, **sent)


def finished(client, call, made):
    client.app.state.worker.wait()
    return call("operator", "GET", f"/inspections/{made['id']}")


def test_video_life(client, call):
    assert [v["id"] for v in call("operator", "GET", "/videos")["items"]] == ["mvtec_ad-bottle", "mvtec_ad-cable"]
    made = start_video(call, video_id="mvtec_ad-bottle", create_incident="true", severity="high")
    assert made["status"] == "processing"
    done = finished(client, call, made)
    assert (done["status"], done["source"], done["score"], done["is_anomaly"]) == ("completed", "video", 0.8, True)
    details = done["details"]
    assert details["events"] == [{"start_ms": 0, "end_ms": 1000, "peak_ms": 0, "peak_score": 0.8, "frames": 2}]
    assert details["planned"] == 4 and details["clip"]["frames"] == 40 and details["processing_ms"] > 0
    assert done["latency_ms"] == 12 and done["model"]["category"] == "bottle"

    frames = call("operator", "GET", f"/inspections/{made['id']}/frames")["items"]
    assert [f["timestamp_ms"] for f in frames] == [0, 1000, 2000, 3000]
    assert [f["has_picture"] for f in frames] == [f["is_anomaly"] for f in frames] == [True, True, False, False]
    assert all(f["details"]["truth"]["is_anomaly"] == f["is_anomaly"] for f in frames)
    assert "heatmap_path" not in frames[0]
    headers = {"Authorization": f"Bearer {token('operator')}"}
    file = f"/api/v1/inspections/{made['id']}/frames"
    assert client.get(f"{file}/1000/file", headers=headers).content[:2] == b"\xff\xd8"
    assert client.get(f"{file}/2000/file", headers=headers).status_code == 404
    assert client.get("/api/v1/videos/mvtec_ad-bottle/file", headers=headers).content[4:8] == b"ftyp"
    call("operator", "GET", "/videos/other/file", 404)

    incident = call("operator", "GET", f"/incidents/{details['incident_id']}")
    assert (incident["inspection_id"], incident["severity"]) == (made["id"], "high")
    assert "0:00.0 to 0:01.0" in incident["description"]
    actions = [a["action"] for a in call("admin", "GET", "/audit-logs")["items"]]
    assert set(actions[:2]) == {"Incident created", "Inspection completed"}  # saved at the same moment
    assert actions[2] == "Video inspection started"


def test_no_incident_unless_the_conditions_are_met(client, call):
    before = len(call("operator", "GET", "/incidents")["items"])
    for rule in ({}, {"create_incident": "true", "min_frames": 3}, {"create_incident": "true", "min_score": 0.9}):
        done = finished(client, call, start_video(call, video_id="mvtec_ad-bottle", **rule))
        assert done["is_anomaly"] and "incident_id" not in done["details"]
    assert len(call("operator", "GET", "/incidents")["items"]) == before


def test_uploaded_video(client, call, monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    clip = client.app.state.videos.path("x").read_bytes()
    done = finished(client, call, start_video(call, content=clip, every_seconds=0.5))
    assert done["status"] == "completed" and done["details"]["video"] == "my clip.mp4"
    frames = call("operator", "GET", f"/inspections/{done['id']}/frames")["items"]
    assert len(frames) == 8 and "truth" not in frames[0]["details"]
    start_video(call, 422, b"not a video")
    start_video(call, 413, b"0" * (50 * 1024 * 1024 + 1))
    assert not list(tmp_path.iterdir())  # uploads are always deleted


def test_bad_video_requests(call):
    start_video(call, 422)
    start_video(call, 404, video_id="missing")
    start_video(call, 422, video_id="../secret")
    start_video(call, 409, video_id="mvtec_ad-cable")
    start_video(call, 404, video_id="mvtec_ad-bottle", asset_id="AST-0000")
    for setting in ({"every_seconds": 0.1}, {"min_score": 0.2}, {"min_frames": 0}, {"severity": "huge"}):
        start_video(call, 422, video_id="mvtec_ad-bottle", **setting)


def test_a_video_that_fails_says_why(client, call, research):
    publish(research, result("bottle", "broken.npz"))
    call("admin", "POST", "/experiments/import")
    done = finished(client, call, start_video(call, video_id="mvtec_ad-bottle"))
    publish(research, result("bottle", "new.npz"))
    call("admin", "POST", "/experiments/import")
    assert done["status"] == "failed" and "could not check this video" in done["error"]


def test_a_restart_ends_unfinished_videos(client, call):
    made = client.app.state.db.call(
        "start_video", p_actor=USERS["operator"], p_asset_id="AST-9001", p_model_version_id=None, p_details={},
        p_request_id="r")
    client.app.state.worker.clean_up()
    row = call("operator", "GET", f"/inspections/{made}")
    assert row["status"] == "failed" and "restarted" in row["error"]


def test_camera_frames_are_checked_but_not_saved(call):
    before = len(call("operator", "GET", "/inspections")["items"])
    sent = {"data": {"asset_id": "AST-9001"}, "files": {"file": ("f.jpg", photo(kind="JPEG"), "image/jpeg")}}
    found = call("operator", "POST", "/inspections/check", **sent)
    assert found["is_anomaly"] and found["heatmap"] and found["model"]["category"] == "bottle"
    assert len(call("operator", "GET", "/inspections")["items"]) == before


def test_datasets(client, call):
    assert call("operator", "GET", "/datasets") == {"items": []}
    call("engineer", "POST", "/datasets/mvtec_ad/load", 403)
    for _ in range(2):  # loading again replaces the records
        assert call("admin", "POST", "/datasets/mvtec_ad/load") == {"id": "mvtec_ad", "images": 3}
    assert call("admin", "POST", "/datasets/visa/load", 503)["code"] == "dataset_not_prepared"
    call("admin", "POST", "/datasets/other/load", 404)
    assert call("operator", "GET", "/datasets")["items"][0]["license"] == "CC BY-NC-SA 4.0"
    assert call("admin", "GET", "/audit-logs")["items"][0]["action"] == "Dataset loaded"

    stats = call("operator", "GET", "/datasets/mvtec_ad/stats")["items"]
    assert {(s["split"], s["images"]) for s in stats} == {("train", 1), ("validation", 1), ("test", 1)}
    page = call("operator", "GET", "/datasets/mvtec_ad/images?limit=2&offset=1")
    assert page["total"] == 3 and len(page["items"]) == 2
    found = call("operator", "GET", "/datasets/mvtec_ad/images",
                 params={"category": "bottle", "label": "anomaly", "defect_type": "wick,spot (a)"})
    assert found["total"] == 1 and found["items"][0]["filename"] == "0.png"
    assert call("operator", "GET", "/datasets/mvtec_ad/images?offset=50") == {"items": [], "total": 3}
    call("operator", "GET", "/datasets/mvtec_ad/images?category=a.b", 422)

    checked = call("operator", "POST", f"/dataset-images/{found['items'][0]['id']}/inspect")
    assert checked["truth"] == {"is_anomaly": True, "defect_type": "wick,spot (a)", "has_mask": True}
    fitted = call("operator", "GET", "/datasets/mvtec_ad/images?split=train")["items"][0]
    assert call("operator", "POST", f"/dataset-images/{fitted['id']}/inspect", 409)["code"] == "not_a_test_image"

    path = f"/api/v1/dataset-images/{found['items'][0]['id']}/file"
    headers = {"Authorization": f"Bearer {token('operator')}"}
    for view in ("original", "mask", "overlay"):
        reply = client.get(path, params={"view": view, "size": 64}, headers=headers)
        assert reply.headers["content-type"] == "image/jpeg"
        assert Image.open(io.BytesIO(reply.content)).size == (64, 48)
    call("operator", "GET", "/dataset-images/999999/file", 404)


def test_the_database_refuses_defects_outside_the_test_split():
    result = psql("insert into public.dataset_images (dataset_id, category, path, split, official_split, label, "
                  "defect_type, bytes, sha256) values ('mvtec_ad', 'c', 'p', 'train', 'train', 'anomaly', 'd', 1, 'x')")
    assert result.returncode != 0 and "check constraint" in result.stderr


def test_the_database_protects_itself():
    assert psql("update public.audit_logs set actor = 'x'").returncode != 0
    assert psql("delete from public.audit_logs").returncode != 0
    assert psql("truncate public.audit_logs").returncode != 0
    for role in ("anon", "authenticated"):
        for sql in ("select * from public.incidents", "select * from public.profiles",
                    "select * from public.dataset_images", "select * from public.dataset_stats",
                    "select public.dashboard_summary()",
                    "select public.load_dataset(null, '{}', '[]', '')",
                    "select public.load_results(null, '[]', '', '')",
                    "select public.save_inspection(null, '{}', '')"):
            result = psql(f"set role {role}; {sql}")
            assert result.returncode != 0 and "permission denied" in result.stderr, (role, sql)
    unprotected = psql("select 'OPEN:' || relname from pg_class where relnamespace = 'public'::regnamespace "
                       "and relkind = 'r' and not relrowsecurity")
    assert unprotected.returncode == 0 and "OPEN:" not in unprotected.stdout
