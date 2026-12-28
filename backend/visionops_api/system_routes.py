"""Checks of the running system, each one really using the service, and the backup download. Admins only."""
import io
import logging
import time
from datetime import datetime, timezone
from typing import Literal

import numpy as np
from fastapi import APIRouter, Request, Response
from PIL import Image

from visionops_data.store import NotPrepared
from visionops_knowledge.embedder import as_text

from . import backup
from .auth import Admin
from .errors import Problem
from .inspection_routes import run_model
from .llm import LARGE, SMALL
from .routes import db

log = logging.getLogger("visionops")
router = APIRouter()

# One column that each database script added last
VERSIONS = [("001_initial.sql", "audit_logs", "id"), ("002_datasets.sql", "dataset_images", "id"),
            ("003_vision.sql", "inspections", "details"), ("004_video.sql", "inspection_frames", "details"),
            ("005_knowledge.sql", "messages", "details"), ("006_agent.sql", "maintenance_tickets", "id"),
            ("007_workflow.sql", "technicians", "id"), ("008_access.sql", "profiles", "is_active")]
REPLY = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
         "additionalProperties": False}


class Attention(Exception):
    """The service works, but something still has to be set up before it is useful."""


def _database(request: Request) -> str:
    for script, table, column in VERSIONS:
        try:
            db(request).select(table, select=column, limit=1)
        except Problem as problem:
            if problem.code in ("database_unavailable", "database_key_rejected"):
                raise
            raise Problem(503, "database_not_set_up", f"{script} has not been run in Supabase yet.") from None
    return f"Reached, and all {len(VERSIONS)} setup scripts have been run."


def _storage(request: Request) -> str:
    picture = io.BytesIO()
    Image.effect_noise((32, 32), 80).convert("RGB").save(picture, "JPEG")
    request.app.state.files.check(picture.getvalue())
    return "A test picture was saved and read back unchanged."


def _vision(request: Request) -> str:
    """Inspects one public test image and compares the verdict with the published one."""
    rows = db(request).select("model_versions", select="category,method,weights_path", is_active="is.true",
                              order="category", limit=500)
    if not rows:
        raise Attention("No models are loaded. Open Analytics and Research > Models and click Load latest results.")
    try:
        published = {r["model"]["weights_path"]: r for r in request.app.state.research.results()["items"]
                     if r.get("model") and r.get("sample")}
        model = next((r for r in rows if r["weights_path"] in published), None)
        if model is None:
            raise Attention("The loaded models are not the published ones. Click Load latest results again.")
        known = published[model["weights_path"]]
        content, picture = request.app.state.research.test_image(known["dataset"], known["sample"]["path"])
    except NotPrepared:
        raise Problem(503, "no_results", "The published model files could not be downloaded from GitHub.") from None
    found = run_model(request, content, model, picture)
    if found["is_anomaly"] != known["sample"]["flagged"]:
        raise Problem(503, "wrong_verdict", f"The {model['category']} model gave a different verdict than published.")
    return (f"{len(rows)} models are active. {model['method']} for {model['category'].replace('_', ' ')} gave the "
            f"published verdict on a test image in {found['latency_ms']} ms.")


def _knowledge(request: Request) -> str:
    embedder = request.app.state.embedder
    question = embedder.question("How often does the bearing need grease?")
    right, wrong = embedder.passages(["Add grease to the bearing every month.", "The office closes at five."])
    if not float(np.dot(question, right)) > float(np.dot(question, wrong)):
        raise Problem(503, "wrong_search", "The search model ranked an unrelated sentence higher.")
    db(request).call("match_chunks", p_embedding=as_text(question), p_limit=1)
    ready = db(request).select("documents", select="id", status="eq.ready", limit=500)
    if not ready:
        raise Attention("Search works, but there are no manuals yet. Add a PDF in the Knowledge Center.")
    return f"Search by meaning works. Manuals ready: {len(ready)}."


def _language_model(request: Request) -> str:
    llm = request.app.state.llm
    if llm is None:
        raise Problem(503, "llm_missing", "GROQ_API_KEY is not in the app's secrets.")
    # Asks the small model first, to save the large one's free limit
    _, model, tokens = llm.ask("Reply with one word.", "Say ready.", "connection_check", REPLY,
                               models=(SMALL, LARGE), max_tokens=200)
    return f"{model} answered, using {tokens} tokens. This tests the connection, not the quality of answers."


def _agent(request: Request) -> str:
    if not request.app.state.agent.ready:
        raise Problem(503, "agent_off", "The agent needs GROQ_API_KEY in the app's secrets.")
    rows = db(request).select("agent_runs", select="id,status,error", order="created_at.desc", limit=1)
    if not rows:
        raise Attention("Ready, but it has never run. Start an investigation from an incident.")
    if rows[0]["status"] == "failed":
        raise Attention(f"Ready, but its last run, {rows[0]['id']}, failed: {rows[0]['error']}")
    return f"Ready. Its last run, {rows[0]['id']}, is {rows[0]['status'].replace('_', ' ')}. No new run was started."


def _automation(request: Request) -> str:
    rules = db(request).select("automation_rules", select="id", is_enabled="is.true", limit=500)
    if not rules:
        raise Attention("No rule is turned on, so nothing starts by itself. Turn one on in the Automation Center.")
    last = db(request).select("automation_runs", select="created_at,status", order="id.desc", limit=1)
    fired = f"Last used {last[0]['created_at'][:10]}: {last[0]['status']}." if last else "None has been used yet."
    return f"Rules turned on: {len(rules)}. {fired}"


CHECKS = {"database": _database, "storage": _storage, "vision": _vision, "knowledge": _knowledge,
          "language_model": _language_model, "agent": _agent, "automation": _automation}


@router.post("/system/checks/{part}")
def check(request: Request, user: Admin,
          part: Literal["database", "storage", "vision", "knowledge", "language_model", "agent", "automation"]):
    """Really use one connected service and say whether it worked. Changes no records."""
    started = time.perf_counter()
    try:
        state, detail = "working", CHECKS[part](request)
    except Attention as note:
        state, detail = "attention", str(note)
    except Problem as problem:
        state, detail = "failed", problem.message
    except Exception:
        log.exception("Check of %s failed, request %s", part, request.state.request_id)
        state, detail = "failed", "It stopped unexpectedly. The app's log in Streamlit has the details."
    return {"part": part, "state": state, "detail": detail,
            "milliseconds": round((time.perf_counter() - started) * 1000),
            "checked_at": datetime.now(timezone.utc).isoformat()}


@router.get("/backup")
def download_backup(request: Request, user: Admin):
    """A ZIP with the records and the SQL that puts them into a new project. Holds no conversations or pictures."""
    content = backup.build(db(request), datetime.now(timezone.utc))
    db(request).call("write_audit", p_actor=user.id, p_action="Backup downloaded", p_target=None,
                     p_request_id=request.state.request_id)
    return Response(content, media_type="application/zip", headers={"Cache-Control": "no-store"})
