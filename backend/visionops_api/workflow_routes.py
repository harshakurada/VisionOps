"""The maintenance workflow: checking a detection, proposing a ticket, and the technician directory."""
from fastapi import APIRouter, Request

from .auth import Admin, AnyUser, Engineer, own_only
from .routes import db
from .schemas import NewTechnician, Proposal, RecordId, TechnicianChanges, Verdict

router = APIRouter()


@router.post("/inspections/{inspection_id}/verdict")
def verify(request: Request, inspection_id: RecordId, body: Verdict, user: AnyUser):
    """A confirmed detection gets an incident, and the automation rules may then start the agent on it."""
    request_id = request.state.request_id
    db(request).one("inspections", "inspection", id=f"eq.{inspection_id}", select="id", **own_only(user))
    saved = db(request).call("verify_inspection", p_actor=user.id, p_id=inspection_id, p_verdict=body.verdict,
                             p_request_id=request_id)
    run_id = None
    if saved["created"]:
        run_id = request.app.state.automation.incident_created(
            saved["incident_id"], inspection_id, saved["score"], user.id, request_id)
    return {"id": inspection_id, "verdict": body.verdict, "incident_id": saved["incident_id"], "run_id": run_id}


@router.post("/incidents/{incident_id}/proposal", status_code=201)
def propose(request: Request, incident_id: RecordId, body: Proposal, user: Engineer):
    """Asks for approval of a ticket written by a person. The ticket itself is created by the approval."""
    new_id = db(request).call("propose_ticket", p_actor=user.id, p_id=incident_id, p_description=body.description,
                              p_request_id=request.state.request_id)
    return {"approval_id": new_id}


@router.get("/technicians")
def technicians(request: Request, user: AnyUser):
    return {"items": db(request).call("technician_list")}


@router.post("/technicians", status_code=201)
def add_technician(request: Request, body: NewTechnician, user: Admin):
    return {"id": db(request).call("save_technician", p_actor=user.id, p_id=None, p_values=body.model_dump(),
                                   p_request_id=request.state.request_id)}


@router.patch("/technicians/{technician_id}")
def change_technician(request: Request, technician_id: RecordId, body: TechnicianChanges, user: Admin):
    return {"id": db(request).call("save_technician", p_actor=user.id, p_id=technician_id,
                                   p_values=body.model_dump(exclude_unset=True), p_request_id=request.state.request_id)}


@router.get("/priority-rules")
def priority_rules(request: Request, user: AnyUser):
    return {"items": db(request).select("priority_rules", select="name,priority,min_score,min_flagged", order="id")}
