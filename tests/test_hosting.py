"""The whole website as it is hosted: sign-in, backend inside the app, published files and real models.

Only Supabase is imitated, in front of a real Postgres and PostgREST. GitHub Actions provides both.
"""
import io
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
if not (ROOT / "backend/release.json").exists():
    pytest.skip("Nothing is published yet", allow_module_level=True)

import httpx  # noqa: E402
import jwt  # noqa: E402
import numpy as np  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from PIL import Image  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

sys.path.insert(0, str(ROOT / "frontend"))
sys.path.insert(0, str(ROOT / "tests"))
from pdfs import make_pdf  # noqa: E402
from visionops.data.api import ApiProvider  # noqa: E402
from visionops.data.provider import ApiError, own_backend  # noqa: E402

KEY = ec.generate_private_key(ec.SECP256R1())
SECRET = "sb_secret_test"
LIMIT_GB = 2.7  # what Streamlit Community Cloud allows


class Supabase(BaseHTTPRequestHandler):
    """Login, database and file storage behind one address, as in the real product."""
    saved = {}

    def reply(self, status: int, content: bytes, headers=()):
        self.send_response(status)
        for name, value in (*headers, ("Content-Length", str(len(content)))):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)

    def handle_request(self):
        content = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        base = f"http://127.0.0.1:{self.server.server_port}/auth/v1"
        if self.path.endswith("jwks.json"):
            key = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key()))
            return self.reply(200, json.dumps({"keys": [{**key, "kid": "k", "alg": "ES256", "use": "sig"}]}).encode())
        if self.path.startswith("/auth/v1/token"):
            token = jwt.encode({"sub": "00000000-0000-0000-0000-00000000000a", "aud": "authenticated", "iss": base,
                                "exp": int(time.time()) + 3600}, KEY, algorithm="ES256", headers={"kid": "k"})
            return self.reply(200, json.dumps({"access_token": token, "expires_in": 3600}).encode())
        if self.headers["apikey"] != SECRET:
            return self.reply(401, b"{}")
        if self.path.startswith("/storage/v1/object/inspections/"):
            name = self.path.partition("?")[0]
            if self.command == "POST":
                self.saved[name] = content
            return self.reply(200 if name in self.saved else 400, self.saved.get(name, b"{}"))
        sent = {name: self.headers[name] for name in ("Prefer", "Content-Type") if self.headers[name]}
        answer = httpx.request(self.command, os.environ["POSTGREST_URL"] + self.path.removeprefix("/rest/v1"),
                               content=content, headers=sent, timeout=60)
        kept = [(n, answer.headers[n]) for n in ("content-type", "content-range") if n in answer.headers]
        return self.reply(answer.status_code, answer.content, kept)

    do_GET = do_POST = do_PATCH = handle_request

    def log_message(self, *args):
        pass


def memory_gb(field: str) -> float:
    """VmRSS is the memory used now, VmHWM the most ever used."""
    status = Path("/proc/self/status").read_text()
    return int(status.split(f"{field}:")[1].split()[0]) / 1024 ** 2


def open_site(groq_key: str = "") -> AppTest:
    """Starts the imitated Supabase and signs in to the website."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Supabase)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ.update(SUPABASE_URL=f"http://127.0.0.1:{server.server_port}", SUPABASE_SECRET_KEY=SECRET,
                      SUPABASE_PUBLISHABLE_KEY="sb_publishable_test")
    os.environ["GROQ_API_KEY"] = groq_key
    app = AppTest.from_file(str(ROOT / "frontend/app.py"), default_timeout=300).run()
    app.text_input[0].input("a@b.test")
    app.text_input[1].input("pw")
    app.button[0].click().run()
    assert not app.exception, app.exception
    assert app.title[0].value == "Executive Dashboard"
    return app


@pytest.fixture(scope="module")
def site():
    return open_site()


@pytest.fixture(scope="module")
def api(site):
    address = own_backend(os.environ["SUPABASE_URL"], SECRET, "")
    assert sum(t.name == "visionops-api" for t in threading.enumerate()) == 1  # every visitor shares one
    assert httpx.get(f"{address}/health").json() == {"status": "ok", "database": "ready"}
    print(f"\nMemory before any inspection: {memory_gb('VmRSS'):.2f} GB")
    return ApiProvider(address, site.session_state["access_token"])


def test_every_model_gives_the_published_verdict(api):
    from visionops_api.server import MANIFEST

    for dataset in ("mvtec_ad", "visa"):
        assert api.load_dataset(dataset)["images"] == {"mvtec_ad": 5354, "visa": 10821}[dataset]
    assert api.load_results()["results"] == 54
    url = json.loads(MANIFEST.read_text())["url"]
    results = httpx.get(url + "results.json", follow_redirects=True).json()["items"]
    waits = []
    for result in (r for r in results if r["method"] == "PatchCore"):
        found = api.dataset_images(result["dataset"], limit=100, category=result["category"], split="test",
                                   label="anomaly")["items"]
        image = next(i for i in found if i["path"] == result["sample"]["path"])
        started = time.perf_counter()
        checked = api.inspect_dataset_image(image["id"])
        waits.append(time.perf_counter() - started)
        assert checked["is_anomaly"] == result["sample"]["flagged"], result["category"]
        assert checked["details"]["distance_threshold"] == pytest.approx(result["model"]["threshold"])
    print(f"\nTiming: first inspection {waits[0]:.1f} s, then {np.median(waits[1:]):.1f} s including downloads, "
          f"same model again {again(api, image['id']):.1f} s")


def again(api, image_id: int) -> float:
    started = time.perf_counter()
    api.inspect_dataset_image(image_id)
    return time.perf_counter() - started


def test_screens_show_real_results(site, api):
    site.switch_page("views/visual_inspection.py").run()
    site.segmented_control[0].set_value("Use a dataset test image").run()
    next(b for b in site.button if b.label == "Run inspection").click().run()
    assert not site.exception, site.exception
    assert "Anomaly score" in [m.label for m in site.metric]
    site.switch_page("views/datasets.py").run()
    assert not site.exception and not site.error


def finished(api, inspection_id: str) -> dict:
    deadline = time.monotonic() + 240
    while (row := api.inspection(inspection_id))["status"] == "processing":
        assert time.monotonic() < deadline, "The video took too long"
        time.sleep(0.5)
    assert row["status"] == "completed", row["error"]
    return row


@pytest.mark.skipif(not (ROOT / "backend/videos.json").exists(), reason="No replay video is published yet")
def test_replay_video_from_start_to_incident(api):
    video = next(v for v in api.videos() if v["category"] == "bottle")
    made = api.inspect_video("AST-9001", {"every_seconds": 1, "create_incident": True}, video_id=video["id"])
    row = finished(api, made["id"])
    frames = api.frames(made["id"])
    assert [f["timestamp_ms"] for f in frames] == list(range(0, 24000, 1000))
    right = sum(f["is_anomaly"] == f["details"]["truth"]["is_anomaly"] for f in frames)
    assert right >= 20  # the video report measured 12 of 12 products
    flagged = next(f for f in frames if f["is_anomaly"])
    assert api.frame_picture(made["id"], flagged["timestamp_ms"])[:2] == b"\xff\xd8"
    assert api.incident(row["details"]["incident_id"])["inspection_id"] == made["id"]
    uploaded = api.inspect_video("AST-9001", {"every_seconds": 5},
                                 upload=("clip.mp4", api.video_file(video["id"]), "video/mp4"))
    assert finished(api, uploaded["id"])["details"]["clip"]["frames"] == 240
    started = time.perf_counter()
    assert "heatmap" in api.check_frame(api.frame_picture(made["id"], flagged["timestamp_ms"]), "AST-9001")
    print(f"\nTiming: {len(frames)} video frames in {row['details']['processing_ms'] / 1000:.1f} s, model "
          f"{row['latency_ms']} ms each, {right} right; one camera frame {time.perf_counter() - started:.2f} s")


def test_manual_from_upload_to_search(site, api):
    pages = [[f"Page {i} of the long manual. Check the parts of station {i} and write down what you find. " * 2] * 12
             for i in range(60)]
    pages[40][5] = "Lubricate the motor bearings after two thousand hours of running, with the motor stopped."
    made = api.upload_document("m.pdf", make_pdf(pages), "Long manual", "Made for this test")
    started, deadline = time.perf_counter(), time.monotonic() + 240
    while (row := next(d for d in api.documents() if d["id"] == made["id"]))["status"] == "processing":
        assert time.monotonic() < deadline, "The manual took too long"
        time.sleep(0.5)
    assert row["status"] == "ready", row["error"]
    took = time.perf_counter() - started
    started = time.perf_counter()
    assert api.search("How often does it need grease?")[0]["page"] == 41
    print(f"\nTiming: {row['passages']} passages in {took:.1f} s, one search {time.perf_counter() - started:.2f} s")
    with pytest.raises(ApiError, match="Groq key"):
        api.ask("How often does it need grease?")
    for view in ("knowledge", "assistant", "agents", "incidents"):
        site.switch_page(f"views/{view}.py").run()
        # The half-finished run from test_backend.py rightly says that the app restarted
        wrong = [e.value for e in site.error if "restarted" not in e.value]
        assert not site.exception and not wrong, (view, wrong)


def test_largest_photo_fits_in_memory(api):  # must stay last, to include the video
    photo = io.BytesIO()
    Image.new("RGB", (8000, 6000), "grey").save(photo, "JPEG")  # 48 megapixels, like a phone's best mode
    made = api.inspect_image("p.jpg", photo.getvalue(), "image/jpeg", "AST-9001", "image")
    assert api.inspection_picture(made["id"], "heatmap")[:2] == b"\xff\xd8"
    print(f"\nMemory now {memory_gb('VmRSS'):.2f} GB, most ever {memory_gb('VmHWM'):.2f} GB of {LIMIT_GB}")
    assert memory_gb("VmHWM") < LIMIT_GB * 0.8
