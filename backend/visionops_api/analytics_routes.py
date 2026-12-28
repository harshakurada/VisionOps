"""Records for the analytics page, filtered by date and machine. The page computes every chart from them."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Query, Request

from .auth import AnyUser, own_only
from .errors import Problem

router = APIRouter()
LIMIT = 5000  # rows per kind of record; the reply says when a kind reached it
PAGE = 1000  # Supabase sends at most this many rows at a time, without saying that it left some out
MAX_DAYS = 366
MACHINE = re.compile(r"^AST-[0-9]{4,12}$")


def db(request: Request):
    return request.app.state.db


def _first(events: list[dict], status: str) -> str | None:
    """When an incident first reached a status, from its history."""
    times = [e["created_at"] for e in events or [] if e["event"].startswith("Status changed") and f" to {status}" in e["event"]]
    return min(times, default=None)


def _all(request: Request, table: str, **params) -> list[dict]:
    """The newest rows up to LIMIT, one page at a time."""
    rows: list[dict] = []
    while len(rows) < LIMIT:
        size = min(PAGE, LIMIT - len(rows))
        found = db(request).select(table, **params, order="created_at.desc,id.desc", limit=size, offset=len(rows))
        rows += found
        if len(found) < size:
            break
    return rows


@router.get("/analytics")
def analytics(
    request: Request, user: AnyUser,
    start: date | None = None, end: date | None = None,
    asset_id: Annotated[list[str], Query()] = [],  # noqa: B006 - FastAPI copies it
):
    """Inspections, incidents, investigations, automation runs and approvals made in a date range (UTC)."""
    end = end or datetime.now(timezone.utc).date()
    start = start or end - timedelta(days=29)
    if start > end:
        raise Problem(422, "invalid", "start: must not be after end")
    if (end - start).days >= MAX_DAYS:
        raise Problem(422, "invalid", f"The date range can be at most {MAX_DAYS} days.")
    if len(asset_id) > 20 or any(not MACHINE.match(a) for a in asset_id):
        raise Problem(422, "invalid", "asset_id: give at most 20 machines, each like AST-0001")
    since, until = f"{start.isoformat()}T00:00:00Z", f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z"
    window = {"and": f"(created_at.gte.{since},created_at.lt.{until})"}
    machines = {"asset_id": f"in.({','.join(asset_id)})"} if asset_id else {}
    wanted = set(asset_id)

    def kept(asset: str | None) -> bool:
        return not wanted or asset in wanted

    inspections = _all(
        request, "inspections", **window, **machines, **own_only(user),
        select="id,asset_id,source,status,score,threshold,is_anomaly,verdict,latency_ms,created_at,"
               "defect_type:details->truth->>defect_type,assets(name,category),model_versions(method)")
    inspections = [{**{k: v for k, v in r.items() if k not in ("assets", "model_versions")},
                    "asset_name": (r["assets"] or {}).get("name"), "category": (r["assets"] or {}).get("category"),
                    "method": (r["model_versions"] or {}).get("method")} for r in inspections]

    incidents = _all(
        request, "incidents", **window, **machines,
        select="id,asset_id,severity,status,created_at,closed_at,assets(name),tickets:maintenance_tickets(created_at),"
               "events:incident_events(created_at,event)",
        **{"events.event": "like.Status changed*"})
    incidents = [{"id": r["id"], "asset_id": r["asset_id"], "asset_name": (r["assets"] or {}).get("name"),
                  "severity": r["severity"], "status": r["status"], "created_at": r["created_at"],
                  "ticket_at": min((t["created_at"] for t in r["tickets"] or []), default=None),
                  "assigned_at": _first(r["events"], "assigned"), "started_at": _first(r["events"], "in_progress"),
                  "closed_at": r["closed_at"]} for r in incidents]

    runs = _all(request, "agent_runs", **window,
                select="id,trigger,status,outcome,created_at,finished_at,incidents(asset_id)")
    fetched = {"inspections": len(inspections), "incidents": len(incidents), "agent_runs": len(runs)}
    runs = [{**{k: v for k, v in r.items() if k != "incidents"}, "asset_id": (r["incidents"] or {}).get("asset_id")}
            for r in runs]
    runs = [r for r in runs if kept(r["asset_id"])]

    automation = _all(
        request, "automation_runs", **window,
        select="rule_id,status,error,created_at,agent_runs(status),inspections(asset_id)")
    fetched["automation_runs"] = len(automation)
    automation = [{"rule_id": r["rule_id"], "status": r["status"], "error": r["error"], "created_at": r["created_at"],
                   "agent_status": (r["agent_runs"] or {}).get("status"),
                   "asset_id": (r["inspections"] or {}).get("asset_id")} for r in automation]
    automation = [r for r in automation if kept(r["asset_id"])]

    approvals = _all(request, "approvals", **window,
                     select="id,action,status,created_at,decided_at,incident_id:payload->>incident_id")
    fetched["approvals"] = len(approvals)
    asset_of = _assets_of(request, {a["incident_id"] for a in approvals if a["incident_id"]})
    approvals = [{**a, "asset_id": asset_of.get(a["incident_id"])} for a in approvals]
    approvals = [a for a in approvals if kept(a["asset_id"])]

    found = {"inspections": inspections, "incidents": incidents, "agent_runs": runs, "automation_runs": automation,
             "approvals": approvals}
    return {"start": start.isoformat(), "end": end.isoformat(), "asset_ids": asset_id, "limit": LIMIT,
            "truncated": [name for name, count in fetched.items() if count >= LIMIT],
            "own_inspections_only": bool(own_only(user)), **found}


def _assets_of(request: Request, incident_ids: set[str]) -> dict[str, str]:
    safe = sorted(i for i in incident_ids if re.match(r"^INC-[0-9]{4,12}$", i))
    found: dict[str, str] = {}
    for n in range(0, len(safe), 100):  # a web address has a maximum length
        rows = db(request).select("incidents", select="id,asset_id", id=f"in.({','.join(safe[n:n + 100])})")
        found |= {r["id"]: r["asset_id"] for r in rows}
    return found
