"""API endpoints. docs/api-contract.md describes the replies."""
from fastapi import APIRouter, Request

from .auth import Admin, AnyUser, Engineer
from .errors import Problem, not_built
from .schemas import Decision, IncidentChanges, NewAsset, NewIncident, NewRule, RecordId, RuleSwitch

router = APIRouter()
NEWEST = {"order": "created_at.desc", "limit": 500}


def db(request: Request):
    return request.app.state.db


def with_asset_name(row: dict) -> dict:
    row["asset_name"] = (row.pop("assets", None) or {}).get("name")
    return row


# System ---------------------------------------------------------------------

@router.get("/health")
def health(request: Request):
    """No login needed. Says whether the database has been set up."""
    try:
        db(request).select("assets", select="id", limit=1)
        database = "ready"
    except Problem as problem:
        database = problem.code
    return {"status": "ok", "database": database}


@router.get("/me")
def me(user: AnyUser):
    return {"id": user.id, "name": user.name, "role": user.role}


@router.get("/dashboard/summary")
def dashboard(request: Request, user: AnyUser):
    return db(request).call("dashboard_summary")


# Machines -------------------------------------------------------------------

@router.get("/assets")
def assets(request: Request, user: AnyUser):
    return {"items": db(request).select("assets", select="id,name,category,location",
                                        is_active="is.true", order="name")}


@router.post("/assets", status_code=201)
def add_asset(request: Request, body: NewAsset, user: Admin):
    new_id = db(request).call(
        "create_asset", p_actor=user.id, p_name=body.name, p_category=body.category,
        p_location=body.location, p_request_id=request.state.request_id,
    )
    return {"id": new_id, **body.model_dump()}


# Inspections ----------------------------------------------------------------

INSPECTION = "id,created_at,asset_id,source,status,score,threshold,is_anomaly,assets(name)"


@router.get("/inspections")
def inspections(request: Request, user: AnyUser):
    rows = db(request).select("inspections", select=INSPECTION, **NEWEST)
    return {"items": [{**with_asset_name(r), "heatmap_url": None} for r in rows]}


@router.post("/inspections/image")
@router.post("/inspections/video")
def inspect(user: AnyUser):
    raise not_built("The anomaly model")


# Knowledge and agent --------------------------------------------------------

@router.get("/documents")
def documents(request: Request, user: AnyUser):
    return {"items": db(request).select("documents", select="id,title,license,pages,status,created_at", **NEWEST)}


@router.post("/documents")
def add_document(user: Engineer):
    raise not_built("Document processing")


@router.post("/assistant/ask")
def ask(user: AnyUser):
    raise not_built("The assistant")


@router.get("/agent/runs")
def agent_runs(request: Request, user: AnyUser):
    return {"items": db(request).select("agent_runs", select="id,goal,status,created_at", **NEWEST)}


@router.post("/agent/runs")
def start_agent_run(user: Engineer):
    raise not_built("The agent")


@router.get("/agent/runs/{run_id}")
def agent_run(request: Request, run_id: RecordId, user: AnyUser):
    return db(request).one(
        "agent_runs", "run", id=f"eq.{run_id}",
        select="id,goal,status,created_at,steps:agent_steps(step_no,tool,status)",
        **{"steps.order": "step_no"},
    )


@router.get("/approvals")
def approvals(request: Request, user: AnyUser):
    return {"items": db(request).select("approvals", select="id,action,status,run_id,created_at,payload", **NEWEST)}


@router.post("/approvals/{approval_id}/decision")
def decide(request: Request, approval_id: RecordId, body: Decision, user: Engineer):
    incident_id = db(request).call(
        "decide_approval", p_actor=user.id, p_id=approval_id, p_decision=body.decision,
        p_reason=body.reason, p_request_id=request.state.request_id,
    )
    return {"id": approval_id, "status": body.decision, "incident_id": incident_id}


# Incidents ------------------------------------------------------------------

INCIDENT = "id,title,description,severity,status,asset_id,inspection_id,assignee,created_at,assets(name)"


@router.get("/incidents")
def incidents(request: Request, user: AnyUser):
    return {"items": [with_asset_name(r) for r in db(request).select("incidents", select=INCIDENT, **NEWEST)]}


@router.get("/incidents/{incident_id}")
def incident(request: Request, incident_id: RecordId, user: AnyUser):
    return with_asset_name(db(request).one(
        "incidents", "incident", id=f"eq.{incident_id}",
        select=f"{INCIDENT},events:incident_events(created_at,actor,event)", **{"events.order": "id"},
    ))


@router.post("/incidents", status_code=201)
def add_incident(request: Request, body: NewIncident, user: AnyUser):
    new_id = db(request).call(
        "create_incident", p_actor=user.id, p_title=body.title, p_asset_id=body.asset_id,
        p_severity=body.severity, p_description=body.description, p_request_id=request.state.request_id,
    )
    return incident(request, new_id, user)


@router.patch("/incidents/{incident_id}")
def change_incident(request: Request, incident_id: RecordId, body: IncidentChanges, user: Engineer):
    db(request).call(
        "update_incident", p_actor=user.id, p_id=incident_id,
        p_changes=body.model_dump(exclude_unset=True), p_request_id=request.state.request_id,
    )
    return incident(request, incident_id, user)


# Automation -----------------------------------------------------------------

@router.get("/automations")
def automations(request: Request, user: AnyUser):
    return {"items": db(request).select(
        "automation_rules", select="id,name,trigger,min_score,action,is_enabled", order="created_at", limit=500)}


@router.post("/automations", status_code=201)
def add_automation(request: Request, body: NewRule, user: Admin):
    new_id = db(request).call(
        "create_rule", p_actor=user.id, p_name=body.name, p_trigger=body.trigger, p_min_score=body.min_score,
        p_action=body.action, p_is_enabled=body.is_enabled, p_request_id=request.state.request_id,
    )
    return {"id": new_id, **body.model_dump()}


@router.patch("/automations/{rule_id}")
def switch_automation(request: Request, rule_id: RecordId, body: RuleSwitch, user: Admin):
    db(request).call("switch_rule", p_actor=user.id, p_id=rule_id, p_enabled=body.is_enabled,
                     p_request_id=request.state.request_id)
    return {"id": rule_id, "is_enabled": body.is_enabled}


@router.get("/automations/{rule_id}/runs")
def automation_runs(request: Request, rule_id: RecordId, user: AnyUser):
    return {"items": db(request).select("automation_runs", select="created_at,inspection_id,status",
                                        rule_id=f"eq.{rule_id}", **NEWEST)}


# Research and audit ---------------------------------------------------------

@router.get("/experiments")
def experiments(request: Request, user: AnyUser):
    rows = db(request).select("experiments", select="dataset,method,category,seed,commit_sha,metrics", **NEWEST)
    return {"items": [{**r.pop("metrics"), **r} for r in rows]}


@router.get("/audit-logs")
def audit_logs(request: Request, user: Admin):
    return {"items": db(request).select("audit_logs", select="created_at,actor,action,target_id", **NEWEST)}
