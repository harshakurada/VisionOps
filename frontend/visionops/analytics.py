"""Turns the records from GET /analytics into the numbers on the analytics page.

Every figure is counted from records. Nothing is estimated or filled in: a rate with no records is None.
"""
from datetime import date, timedelta

import pandas as pd

# How far an incident got, in order. Each stage is measured from the moment the incident was reported.
STAGES = [("ticket_at", "Ticket approved"), ("assigned_at", "Technician assigned"),
          ("started_at", "Work started"), ("closed_at", "Resolved")]
AGENT_DONE = ("completed", "waiting_approval")  # the investigation finished its job; a person decides next
ANOTHER_RULE = "Another rule already started the agent."


def frame(rows: list[dict], times=("created_at",)) -> pd.DataFrame:
    data = pd.DataFrame(rows)
    for field in times:
        if field in data:
            data[field] = pd.to_datetime(data[field], utc=True, format="ISO8601")
    return data


def rate(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def days(start: date, end: date) -> list[str]:
    return [(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)]


def per_day(rows: list[dict], start: date, end: date, group, names: list[str]) -> list[dict]:
    """Records per UTC day, split by group(row) into names. Days without records are zero, never left out."""
    out = {d: {"date": d, **dict.fromkeys(names, 0)} for d in days(start, end)}
    for row in rows:
        day, name = row["created_at"][:10], group(row)
        if day in out and name in names:
            out[day][name] += 1
    return list(out.values())


# Inspections ----------------------------------------------------------------------------------------------------

def finished(inspections: list[dict]) -> list[dict]:
    return [r for r in inspections if r.get("status") == "completed" and r.get("is_anomaly") is not None]


def anomalies_over_time(inspections: list[dict], start: date, end: date) -> list[dict]:
    return per_day(finished(inspections), start, end, lambda r: "anomalous" if r["is_anomaly"] else "normal",
                   ["normal", "anomalous"])


def review_counts(inspections: list[dict]) -> dict:
    flagged = [r for r in finished(inspections) if r["is_anomaly"]]
    confirmed = sum(r.get("verdict") == "confirmed" for r in flagged)
    false_alarms = sum(r.get("verdict") == "false_alarm" for r in flagged)
    return {"inspections": len(finished(inspections)), "flagged": len(flagged), "confirmed": confirmed,
            "false_alarms": false_alarms, "unreviewed": len(flagged) - confirmed - false_alarms,
            "confirmed_share": rate(confirmed, confirmed + false_alarms)}


def flagged_by_category(inspections: list[dict]) -> dict[str, int]:
    """Flagged inspections per product category, most first. The models do not name a defect type."""
    counts = pd.Series([r.get("category") or "unknown" for r in finished(inspections) if r["is_anomaly"]],
                       dtype=object).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


def known_defect_types(inspections: list[dict]) -> list[dict]:
    """Dataset images carry the publisher's defect label. Counts how the model did on each label."""
    rows = [r for r in finished(inspections) if r.get("defect_type")]
    out: dict[tuple, dict] = {}
    for r in rows:
        key = (r.get("category") or "unknown", r["defect_type"])
        item = out.setdefault(key, {"category": key[0], "defect_type": key[1], "images": 0, "flagged": 0})
        item["images"] += 1
        item["flagged"] += bool(r["is_anomaly"])
    return sorted(out.values(), key=lambda i: (-i["images"], i["category"], i["defect_type"]))


def score_ratios(inspections: list[dict]) -> list[dict]:
    """Each score divided by its own model's threshold, so models with different scales can share one axis."""
    return [{"ratio": r["score"] / r["threshold"], "is_anomaly": r["is_anomaly"], "id": r["id"]}
            for r in finished(inspections) if r.get("score") is not None and r.get("threshold")]


def live_models(inspections: list[dict]) -> list[dict]:
    """How each method did on this system's own inspections. Verdicts come from people, not from a test set."""
    out = []
    for method in sorted({r.get("method") or "Unknown" for r in finished(inspections)}):
        mine = [r for r in finished(inspections) if (r.get("method") or "Unknown") == method]
        reviews = review_counts(mine)
        latency = [r["latency_ms"] for r in mine if r.get("latency_ms") is not None]
        out.append({"method": method, "inspections": len(mine), "flagged": reviews["flagged"],
                    "confirmed": reviews["confirmed"], "false_alarms": reviews["false_alarms"],
                    "confirmed_share": reviews["confirmed_share"],
                    "median_latency_ms": float(pd.Series(latency).median()) if latency else None})
    return out


# Incidents ------------------------------------------------------------------------------------------------------

def incident_state(status: str) -> str:
    return "resolved" if status == "resolved" else "rejected" if status == "rejected" else "pending"


def severity_counts(incidents: list[dict]) -> dict[str, int]:
    return {s: sum(r["severity"] == s for r in incidents) for s in ("low", "medium", "high", "critical")}


def by_machine(incidents: list[dict]) -> list[dict]:
    """Incidents per machine, most first, split by where they stand now."""
    out: dict[str, dict] = {}
    for r in incidents:
        name = r.get("asset_name") or r["asset_id"]
        item = out.setdefault(name, {"machine": name, "incidents": 0, "pending": 0, "resolved": 0, "rejected": 0,
                                     "critical_or_high": 0, "last_reported_at": r["created_at"]})
        item["incidents"] += 1
        item[incident_state(r["status"])] += 1
        item["critical_or_high"] += r["severity"] in ("critical", "high")
        item["last_reported_at"] = max(item["last_reported_at"], r["created_at"])
    return sorted(out.values(), key=lambda i: (-i["incidents"], i["machine"]))


def state_over_time(incidents: list[dict], start: date, end: date) -> list[dict]:
    return per_day(incidents, start, end, lambda r: incident_state(r["status"]), ["resolved", "pending", "rejected"])


def hours_between(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    return (pd.Timestamp(b) - pd.Timestamp(a)).total_seconds() / 3600


def response_times(incidents: list[dict]) -> list[dict]:
    """Median and slowest hours from the report to each stage, over the incidents that reached it."""
    out = []
    for field, name in STAGES:
        hours = [h for r in incidents if r["status"] != "rejected"
                 and (h := hours_between(r["created_at"], r.get(field))) is not None]
        series = pd.Series(hours, dtype=float)
        out.append({"stage": name, "incidents": len(hours),
                    "median_hours": float(series.median()) if hours else None,
                    "slowest_hours": float(series.max()) if hours else None})
    return out


def incident_timings(incidents: list[dict]) -> list[dict]:
    return [{"id": r["id"], "machine": r.get("asset_name"), "severity": r["severity"], "status": r["status"],
             "created_at": r["created_at"],
             **{f"hours_to_{field.removesuffix('_at')}": hours_between(r["created_at"], r.get(field))
                for field, _ in STAGES}} for r in incidents]


# Agent, automation and approvals --------------------------------------------------------------------------------

def agent_summary(runs: list[dict]) -> dict:
    counts = {s: sum(r["status"] == s for r in runs)
              for s in ("completed", "waiting_approval", "failed", "cancelled", "running")}
    done = counts["completed"] + counts["waiting_approval"]
    ended = len(runs) - counts["running"]
    outcomes = {o: sum(r.get("outcome") == o for r in runs)
                for o in ("ticket_proposed", "ticket_created", "ticket_rejected", "person_needed")}
    return {"runs": len(runs), "counts": counts, "done": done, "ended": ended, "completion": rate(done, ended),
            "outcomes": outcomes, "automatic": sum(r.get("trigger") == "automation" for r in runs)}


def automation_result(row: dict) -> str:
    if row["status"] == "started":
        status = row.get("agent_status")
        if status in AGENT_DONE:
            return "succeeded"
        return "running" if status == "running" else "failed" if status in ("failed", "cancelled") else "unknown"
    return "already_covered" if row.get("error") == ANOTHER_RULE else "could_not_start"


def automation_summary(rows: list[dict]) -> dict:
    counts = {k: 0 for k in ("succeeded", "failed", "could_not_start", "running", "already_covered", "unknown")}
    for row in rows:
        counts[automation_result(row)] += 1
    judged = counts["succeeded"] + counts["failed"] + counts["could_not_start"]
    reasons = pd.Series([r.get("error") for r in rows if automation_result(r) == "could_not_start"],
                        dtype=object).value_counts()
    return {"runs": len(rows), "counts": counts, "judged": judged, "success": rate(counts["succeeded"], judged),
            "reasons": [{"reason": str(k), "times": int(v)} for k, v in reasons.items()]}


def approval_summary(approvals: list[dict]) -> dict:
    counts = {s: sum(a["status"] == s for a in approvals) for s in ("approved", "rejected", "pending")}
    decided = counts["approved"] + counts["rejected"]
    hours = [h for a in approvals if a["status"] != "pending"
             and (h := hours_between(a["created_at"], a.get("decided_at"))) is not None]
    return {"requests": len(approvals), "counts": counts, "decided": decided,
            "approval_rate": rate(counts["approved"], decided),
            "median_decision_hours": float(pd.Series(hours).median()) if hours else None}


# Experiments ----------------------------------------------------------------------------------------------------

def method_comparison(experiments: list[dict], dataset: str, metric: str) -> pd.DataFrame:
    """One row per category, one column per method, with the mean over seeds."""
    rows = [r for r in experiments if r["dataset"] == dataset and r.get(metric) is not None]
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).pivot_table(index="category", columns="method", values=metric, aggfunc="mean")


# The report -----------------------------------------------------------------------------------------------------

def percent(value: float | None) -> str:
    return "not enough records" if value is None else f"{value:.0%}"


def hours_text(value: float | None) -> str:
    if value is None:
        return "not reached yet"
    return f"{value * 60:.0f} min" if value < 1 else f"{value:.1f} h" if value < 48 else f"{value / 24:.1f} days"


def report(data: dict, live: bool, machines: list[str], experiments: list[dict], filters: list[str] = ()) -> str:
    """A plain-text summary of the page for the chosen filters, in Markdown."""
    reviews = review_counts(data["inspections"])
    agent, auto = agent_summary(data["agent_runs"]), automation_summary(data["automation_runs"])
    approvals = approval_summary(data["approvals"])
    incidents = data["incidents"]
    states = {s: sum(incident_state(r["status"]) == s for r in incidents) for s in ("resolved", "pending", "rejected")}
    kind = ("Measured: every number is counted from records saved by VisionOps." if live else
            "ILLUSTRATIVE ONLY: made-up sample records for previewing the interface. Not results.")
    lines = [
        "# VisionOps analytics report", "",
        f"Dates: {data['start']} to {data['end']} (UTC). Machines: {', '.join(machines) or 'all'}.", "", kind, "",
        *[line for note in filters for line in (note, "")],
        "## Inspections",
        f"- Finished inspections: {reviews['inspections']}; flagged: {reviews['flagged']}.",
        f"- Flags confirmed by a person: {reviews['confirmed']}; false alarms: {reviews['false_alarms']}; "
        f"not reviewed: {reviews['unreviewed']}.",
        f"- Share of reviewed flags that were confirmed: {percent(reviews['confirmed_share'])}.",
        "- Flagged by product category: " + (", ".join(f"{k} {v}" for k, v in
                                                       flagged_by_category(data["inspections"]).items()) or "none"),
        "", "## Incidents",
        f"- Reported: {len(incidents)}; resolved: {states['resolved']}; pending: {states['pending']}; "
        f"rejected: {states['rejected']}.",
        "- By severity: " + ", ".join(f"{k} {v}" for k, v in severity_counts(incidents).items()) + ".",
        *[f"- Report to {s['stage'].lower()}: median {hours_text(s['median_hours'])} over {s['incidents']} incidents."
          for s in response_times(incidents)],
        "", "## Agent, automation and approvals",
        f"- Investigations: {agent['runs']}; finished their job: {agent['done']} of {agent['ended']} that ended "
        f"({percent(agent['completion'])}).",
        f"- Automation rules: {auto['counts']['succeeded']} succeeded of "
        f"{auto['judged']} judged ({percent(auto['success'])}).",
        f"- Approval requests: {approvals['requests']}; approved {approvals['counts']['approved']}, rejected "
        f"{approvals['counts']['rejected']}, pending {approvals['counts']['pending']}; approval rate "
        f"{percent(approvals['approval_rate'])}; median decision time {hours_text(approvals['median_decision_hours'])}.",
        "", "## Model performance (offline test sets)",
    ]
    if experiments:
        means = pd.DataFrame(experiments).groupby(["dataset", "method"])["image_auroc"].mean()
        lines += [f"- {d} {m}: mean image AUROC {v:.3f}" for (d, m), v in means.dropna().items()]
    else:
        lines.append("- Not measured yet. No sample scores are shown.")
    if data.get("truncated"):
        lines += ["", f"Note: only the newest {data['limit']} records of {', '.join(data['truncated'])} were counted."]
    return "\n".join(lines) + "\n"
