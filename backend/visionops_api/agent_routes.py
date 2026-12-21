"""Investigations, the approvals they wait for, and notifications."""
from fastapi import APIRouter, Request

from .auth import AnyUser, Engineer
from .errors import Problem
from .routes import NEWEST, db
from .schemas import Decision, NewInvestigation, RecordId

router = APIRouter()
RUN = "id,goal,status,outcome,trigger,incident_id,created_at"


@router.get("/agent/runs")
def runs(request: Request, user: AnyUser):
    return {"items": db(request).select("agent_runs", select=RUN, **NEWEST)}


@router.post("/agent/runs", status_code=202)
def start(request: Request, body: NewInvestigation, user: Engineer):
    """Returns straight away. Follow the run with GET /agent/runs/{id}."""
    if request.app.state.llm is None:
        raise Problem(503, "no_llm", "The agent needs a Groq key. Add GROQ_API_KEY to the app's secrets.")
    worker = request.app.state.agent
    worker.check_space()
    new_id = db(request).call("start_investigation", p_actor=user.id, p_incident_id=body.incident_id,
                              p_request_id=request.state.request_id)
    worker.submit(new_id)
    return {"id": new_id, "status": "running"}


@router.get("/agent/runs/{run_id}")
def run(request: Request, run_id: RecordId, user: AnyUser):
    return db(request).one(
        "agent_runs", "run", id=f"eq.{run_id}",
        select=f"{RUN},finished_at,report,error,model,tokens_used,"
               "steps:agent_steps(step_no,tool,status,input,output,chosen_by,why,latency_ms,created_at),"
               "approvals(id,status,reason,decided_at)",
        **{"steps.order": "step_no"},
    )


@router.post("/agent/runs/{run_id}/cancel")
def cancel(request: Request, run_id: RecordId, user: Engineer):
    db(request).call("cancel_run", p_actor=user.id, p_id=run_id, p_request_id=request.state.request_id)
    return {"id": run_id, "status": "cancelled"}


@router.get("/approvals")
def approvals(request: Request, user: AnyUser):
    return {"items": db(request).select("approvals", select="id,action,status,run_id,created_at,payload", **NEWEST)}


@router.post("/approvals/{approval_id}/decision")
def decide(request: Request, approval_id: RecordId, body: Decision, user: Engineer):
    created_id = db(request).call(
        "decide_approval", p_actor=user.id, p_id=approval_id, p_decision=body.decision,
        p_reason=body.reason, p_request_id=request.state.request_id,
    )
    return {"id": approval_id, "status": body.decision, "created_id": created_id}


@router.get("/notifications")
def notifications(request: Request, user: AnyUser):
    return {"items": db(request).select(
        "notifications", select="id,run_id,incident_id,recipient,title,message,created_at",
        order="created_at.desc,id.desc", limit=50)}
