"""One defect from photo to resolved incident, through the hosted website with every real service it can use.

Real: the website, the API, Postgres, the vision models and the search model. Imitated: Supabase's login and file
storage, and the language model, whose real answers are not judged here.
"""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("jwt")
sys.path.insert(0, str(Path(__file__).parent))
from pdfs import make_pdf  # noqa: E402
from test_backend import StandInLlm  # noqa: E402
from test_hosting import ROOT, SECRET, open_site  # noqa: E402
from visionops.data.api import ApiProvider  # noqa: E402
from visionops.data.provider import own_backend  # noqa: E402


@pytest.fixture(scope="module")
def site():
    from visionops_api import server

    server.Groq = lambda key: StandInLlm()
    return open_site("gsk_test")


@pytest.fixture(scope="module")
def api(site):
    return ApiProvider(own_backend(os.environ["SUPABASE_URL"], SECRET, "gsk_test"), site.session_state["access_token"])


def until(read, done, seconds=240):
    deadline = time.monotonic() + seconds
    while not done(row := read()):
        assert time.monotonic() < deadline, f"Took too long: {row}"
        time.sleep(0.5)
    return row


def test_from_photo_to_resolved_incident(site, api):
    from visionops_api.server import MANIFEST
    from visionops_data.store import Release, ResearchFiles

    for dataset in ("mvtec_ad", "visa"):
        api.load_dataset(dataset)
    api.load_results()
    research = ResearchFiles(Release(MANIFEST, Path(tempfile.gettempdir()) / "visionops-files"))
    known = next(r for r in research.results()["items"] if r["method"] == "PatchCore" and r.get("sample")
                 and r["sample"]["flagged"] and r["dataset"] == "mvtec_ad")
    photo = research.test_image("mvtec_ad", known["sample"]["path"])[0]

    # Set up: a machine, a manual and a rule
    machine = api.create_asset({"name": "End to end line", "category": known["category"], "location": ""})["id"]
    manual = api.upload_document("m.pdf", make_pdf([
        ["This manual is for the end to end test of the conveyor line and its bearings."],
        ["Grease the conveyor bearing every 1,500 hours with 9 g.", "Isolate the supply before opening the guard."],
    ]), "Conveyor manual", "Made for this test")
    until(lambda: next(d for d in api.documents() if d["id"] == manual["id"]), lambda d: d["status"] == "ready")
    rule = api.create_automation({"name": "End to end", "trigger": "anomaly_detected", "min_score": 0,
                                  "action": "start_agent_run", "is_enabled": True})["id"]

    # Vision -> person -> automation -> agent -> search and language model
    seen = api.inspect_image("p.png", photo, "image/png", machine, "image")
    assert seen["is_anomaly"] and api.inspection_picture(seen["id"], "heatmap")[:2] == b"\xff\xd8"
    confirmed = api.verify_inspection(seen["id"], "confirmed")
    number = confirmed["incident_id"]
    assert number and confirmed["run_id"]
    run = until(lambda: api.agent_run(confirmed["run_id"]), lambda r: r["status"] != "running")
    assert (run["status"], run["outcome"]) == ("waiting_approval", "ticket_proposed"), run
    assert api.incident(number)["status"] == "awaiting_approval" and not api.incident(number)["tickets"]

    # Person -> ticket -> technician -> done
    request = next(a for a in api.approvals() if a["run_id"] == run["id"])
    assert seen["id"] in json.dumps(request["payload"])
    api.decide(request["id"], "approved", "")
    after = api.incident(number)
    assert after["tickets"] and after["status"] in ("approved", "assigned")
    if after["status"] == "approved":  # every simulated technician was busy
        free = next(t for t in api.technicians() if t["is_active"] and t["open_jobs"] < t["max_open"])
        api.update_incident(number, {"technician_id": free["id"]})
    api.update_incident(number, {"status": "in_progress"})
    api.update_incident(number, {"status": "resolved", "note": "Cleaned and greased"})
    assert api.incident(number)["status"] == "resolved"

    # Every step can be found again
    today = datetime.now(timezone.utc).date()
    counted = api.analytics(today - timedelta(days=1), today, [machine])
    assert [len(counted[k]) for k in ("inspections", "incidents", "agent_runs", "automation_runs", "approvals")] == [1] * 5
    assert counted["automation_runs"][0]["rule_id"] == rule
    assert any(n["incident_id"] == number for n in api.notifications())
    assert {seen["id"], number, request["id"]} <= {a["target_id"] for a in api.audit_logs()}
    assert api.ask("How often should the conveyor bearing be greased?")["citations"]


def test_every_service_passes_the_system_check(site, api):
    site.switch_page("views/access.py").run()
    next(b for b in site.button if b.label == "Check all services").click().run()
    assert not site.exception, site.exception
    assert [s.value for s in site.success] == ["7 of 7 services are working."], [t.value for t in site.text]
    next(b for b in site.button if b.label == "Prepare backup").click().run()
    assert not site.exception and not site.error
    assert site.session_state["backup"][1][:2] == b"PK"


def test_every_screen_opens_with_the_real_records(site):
    for view in sorted(p.stem for p in (ROOT / "frontend/views").glob("*.py")):
        site.switch_page(f"views/{view}.py").run()
        wrong = [e.value for e in site.error if "restarted" not in e.value]  # a run test_backend.py left unfinished
        assert not site.exception and not wrong and len(site.title) == 1, (view, site.exception, wrong)
        assert not any("Sample data" in i.value for i in site.info), view
