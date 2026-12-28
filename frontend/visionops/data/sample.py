"""Sample records for previewing the interface.

Nothing here comes from a model, a machine or an experiment. Every ID starts
with SAMPLE. Model metrics are never sampled: experiments() is always empty.
Edits live in the browser session only.
"""
import random
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from .provider import ApiError, NotConnected

NOT_CONNECTED = "This action needs the VisionOps backend, which is not connected yet."
YOU = "You (sample session)"


class SampleStore:
    """One session's editable copy of the sample records."""

    def __init__(self, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        rng = random.Random(7)

        def ago(**kwargs) -> str:
            return (now - timedelta(**kwargs)).isoformat()

        self.assets = [
            {"id": f"SAMPLE-AST-{i:02}", "name": name, "category": category, "location": place}
            for i, (name, category, place) in enumerate([
                ("Bottling line 1", "bottle", "Hall A"),
                ("Bottling line 2", "bottle", "Hall A"),
                ("Cable extruder", "cable", "Hall B"),
                ("Capsule press", "capsule", "Clean room"),
                ("Metal nut former", "metal_nut", "Hall B"),
                ("Screw machine", "screw", "Hall B"),
                ("Tile kiln exit", "tile", "Hall C"),
                ("PCB assembly", "pcb1", "Hall D"),
            ], 1)
        ]

        self.inspections = []
        for day in range(13, -1, -1):
            for _ in range(rng.randint(4, 9)):
                asset = rng.choice(self.assets)
                anomalous = rng.random() < 0.22
                score = rng.uniform(0.62, 0.95) if anomalous else rng.uniform(0.05, 0.42)
                self.inspections.append({
                    "id": f"SAMPLE-INS-{len(self.inspections) + 1:03}",
                    "created_at": ago(days=day, minutes=rng.randint(5, 600)),
                    "asset_id": asset["id"], "asset_name": asset["name"],
                    "source": rng.choice(["image", "image", "webcam", "video"]),
                    "status": "completed", "score": round(score, 2), "threshold": 0.5,
                    "is_anomaly": anomalous, "file_url": None, "heatmap_url": None,
                })
        self.inspections.sort(key=lambda r: r["created_at"], reverse=True)
        flagged = [r for r in self.inspections if r["is_anomaly"]]

        self.technicians = [
            {"id": f"SAMPLE-TEC-{i}", "name": f"Simulated technician {letter}", "skills": skills, "max_open": 3,
             "is_active": True, "open_jobs": jobs}
            for i, (letter, skills, jobs) in enumerate([("A", ["bottle", "capsule"], 1), ("B", ["cable", "pcb1"], 1),
                                                        ("C", [], 0)], 1)]
        self.priority_rules = [
            {"name": "Sample rule: flagged", "priority": "medium", "min_score": 0.0, "min_flagged": 1},
            {"name": "Sample rule: repeated", "priority": "high", "min_score": 0.0, "min_flagged": 3}]

        self.users = [
            {"id": f"SAMPLE-USR-{i}", "name": f"Sample {role}", "role": role, "is_active": True, "created_at": ago(days=20)}
            for i, role in enumerate(["admin", "engineer", "operator"], 1)]

        self.incidents = []
        for i, (title, severity, status) in enumerate([
            ("Surface mark needs review", "medium", "awaiting_approval"),
            ("Repeated flags on one machine", "high", "in_progress"),
            ("Print position looks off", "low", "awaiting_approval"),
            ("Edge damage on several parts", "critical", "new"),
            ("Tool wear suspected", "high", "assigned"),
            ("Surface crack reported", "medium", "resolved"),
            ("Residue on finished parts", "low", "resolved"),
            ("Joint looks irregular", "medium", "rejected"),
        ], 1):
            inspection = flagged[i % len(flagged)]
            created = ago(days=i, hours=2)
            self.incidents.append({
                "id": f"SAMPLE-INC-{i:03}", "title": title, "severity": severity, "status": status,
                "description": "Sample description for previewing the layout.",
                "asset_id": inspection["asset_id"], "asset_name": inspection["asset_name"],
                "inspection_id": inspection["id"], "created_at": created, "resolution": None,
                **({"technician_id": "SAMPLE-TEC-1", "assignee": "Simulated technician A"}
                   if status in ("assigned", "in_progress", "resolved") else {"technician_id": None, "assignee": None}),
                "events": [{"created_at": created, "actor": "Sample user", "event": "Incident created"}],
            })

        self.documents = [
            {"id": f"SAMPLE-DOC-{i}", "title": title, "license": "Sample", "pages": pages,
             "status": status, "created_at": ago(days=i * 2)}
            for i, (title, pages, status) in enumerate([
                ("Sample manual: conveyor motor", 48, "ready"),
                ("Sample procedure: lockout steps", 6, "ready"),
                ("Sample guide: extruder care", 22, "processing"),
            ], 1)
        ]

        self.approvals = [
            {"id": f"SAMPLE-APR-{i}", "action": "create_maintenance_ticket", "status": "pending",
             "run_id": f"SAMPLE-RUN-{i}", "created_at": ago(hours=i * 3),
             "payload": {"title": f"Maintenance: {r['title']}", "severity": r["severity"], "incident_id": r["id"],
                         "asset_id": r["asset_id"], "asset_name": r["asset_name"], "inspection_id": r["inspection_id"],
                         "description": "Sample proposal for previewing the approval step.", "sources": []}}
            for i, r in enumerate([self.incidents[0], self.incidents[2]], 1)
        ]

        def step(number, tool, chosen_by="rule"):
            return {"step_no": number, "tool": tool, "status": "completed", "chosen_by": chosen_by,
                    "why": "Sample reason", "input": {}, "output": {}, "latency_ms": None}

        self.agent_runs = [
            {"id": f"SAMPLE-RUN-{i}", "goal": f"Investigate {a['payload']['incident_id']}", "status": "waiting_approval",
             "outcome": "ticket_proposed", "incident_id": a["payload"]["incident_id"], "created_at": ago(hours=i * 3 + 1),
             "steps": [step(1, "get_inspection_result"), step(2, "get_machine_history"),
                       step(3, "search_maintenance_manual", "model"), step(4, "retrieve_safety_procedure", "model"),
                       step(5, "generate_incident_report"), step(6, "request_supervisor_approval", "model"),
                       step(7, "send_notification")]}
            for i, a in enumerate(self.approvals, 1)
        ]
        self.notifications = [
            {"id": i, "run_id": r["id"], "incident_id": r["incident_id"], "title": f"Approval needed for {r['incident_id']}",
             "recipient": "Supervisors", "message": "Sample message for previewing the layout.", "created_at": r["created_at"]}
            for i, r in enumerate(self.agent_runs, 1)
        ]

        self.automations = [
            {"id": "SAMPLE-RUL-1", "name": "Review every anomaly", "trigger": "anomaly_detected",
             "min_score": 0.5, "action": "start_agent_run", "is_enabled": True},
            {"id": "SAMPLE-RUL-2", "name": "Urgent review for high scores", "trigger": "anomaly_detected",
             "min_score": 0.85, "action": "start_agent_run", "is_enabled": False},
        ]
        self.automation_runs = {"SAMPLE-RUL-1": [
            {"created_at": r["created_at"], "inspection_id": r["id"], "status": "completed"} for r in flagged[:4]
        ]}

        self.audit_logs = []
        for r in self.inspections[:20]:
            self.log("Inspection completed", r["id"], "system", r["created_at"])
        for r in self.incidents:
            self.log("Incident created", r["id"], "Sample user", r["created_at"])

    def log(self, action: str, target: str, actor: str = YOU, when: str | None = None) -> None:
        self.audit_logs.append({
            "created_at": when or datetime.now(timezone.utc).isoformat(),
            "actor": actor, "action": action, "target_id": target,
        })
        self.audit_logs.sort(key=lambda r: r["created_at"], reverse=True)


class SampleProvider:
    live = False

    def __init__(self, store: SampleStore, state: str = "Sample data"):
        self.store, self.state = store, state

    def _read(self, rows: list) -> list:
        if self.state == "Slow loading":
            time.sleep(1.2)
        if self.state == "Error":
            raise ApiError("Preview of the error state. Nothing is actually broken.", "SAMPLE-REQUEST")
        return [] if self.state == "Empty" else rows

    @staticmethod
    def _find(rows: list[dict], record_id: str) -> dict:
        for row in rows:
            if row["id"] == record_id:
                return row
        raise ApiError("That record no longer exists.")

    # Reads
    def assets(self):
        return self._read(self.store.assets)

    def inspections(self):
        return self._read(self.store.inspections)

    def inspection(self, inspection_id):
        return self._find(self.store.inspections, inspection_id)

    def anomalies(self):
        return self._read([{"id": r["id"], "inspection_id": r["id"], "asset_name": r["asset_name"], "kind": "whole",
                            "score": r["score"], "area": None, "created_at": r["created_at"],
                            "verdict": r.get("verdict")} for r in self.store.inspections if r["is_anomaly"]])

    def users(self):
        return self._read(self.store.users)

    def videos(self):
        return self._read([])  # made from real dataset images, so there is nothing to sample

    def models(self):
        return self._read([])  # real fitted models only

    def documents(self):
        return self._read(self.store.documents)

    def conversations(self):
        return self._read([])  # only real answers are kept

    def agent_runs(self):
        return self._read(self.store.agent_runs)

    def agent_run(self, run_id):
        return self._find(self.store.agent_runs, run_id)

    def notifications(self):
        return self._read(self.store.notifications)

    def approvals(self):
        return self._read(self.store.approvals)

    def incidents(self):
        return self._read(self.store.incidents)

    def incident(self, incident_id):
        return self._find(self.store.incidents, incident_id)

    def technicians(self):
        return self._read(self.store.technicians)

    def priority_rules(self):
        return self._read(self.store.priority_rules)

    def automations(self):
        return self._read(self.store.automations)

    def automation_runs(self, rule_id):
        return self.store.automation_runs.get(rule_id, [])

    def audit_logs(self):
        return self._read(self.store.audit_logs)

    def experiments(self):
        return self._read([])

    def datasets(self):
        return self._read([])  # real datasets only, so there is nothing to sample

    def analytics(self, start, end, asset_ids=()):
        """The sample records in the shape of GET /analytics. Timings are made up like everything else here."""
        self._read([])
        empty, store = self.state == "Empty", self.store
        category = {a["id"]: a["category"] for a in store.assets}

        def kept(row: dict) -> bool:
            return (start.isoformat() <= row["created_at"][:10] <= end.isoformat()
                    and (not asset_ids or row.get("asset_id") in asset_ids))

        def later(when: str, hours: float) -> str:
            return (datetime.fromisoformat(when) + timedelta(hours=hours)).isoformat()

        inspections = [{**r, "category": category.get(r["asset_id"]), "verdict": r.get("verdict"),
                        "latency_ms": None, "method": None, "defect_type": None} for r in store.inspections]
        reached = {"approved": 1, "assigned": 2, "in_progress": 3, "resolved": 4}
        incidents = []
        for n, r in enumerate(store.incidents):
            stage = reached.get(r["status"], 0)
            times = [later(r["created_at"], h) for h in (2 + n, 3 + n, 5 + n * 2, 20 + n * 3)]
            incidents.append({key: r[key] for key in ("id", "asset_id", "asset_name", "severity", "status", "created_at")}
                             | {"ticket_at": times[0] if stage >= 1 else None,
                                "assigned_at": times[1] if stage >= 2 else None,
                                "started_at": times[2] if stage >= 3 else None,
                                "closed_at": times[3] if stage >= 4 else None})
        asset_of = {r["id"]: r["asset_id"] for r in store.incidents}
        runs = [{"id": r["id"], "trigger": "automation", "status": r["status"], "outcome": r.get("outcome"),
                 "created_at": r["created_at"], "finished_at": None, "asset_id": asset_of.get(r["incident_id"])}
                for r in store.agent_runs]
        by_inspection = {r["id"]: r["asset_id"] for r in store.inspections}
        automation = [{"rule_id": rule, "status": "started", "error": None, "created_at": r["created_at"],
                       "agent_status": "completed", "asset_id": by_inspection.get(r["inspection_id"])}
                      for rule, rows in store.automation_runs.items() for r in rows]
        approvals = [{"id": a["id"], "action": a["action"], "status": a["status"], "created_at": a["created_at"],
                      "decided_at": a.get("decided_at"), "incident_id": a["payload"]["incident_id"],
                      "asset_id": a["payload"]["asset_id"]} for a in store.approvals]
        found = {"inspections": inspections, "incidents": incidents, "agent_runs": runs,
                 "automation_runs": automation, "approvals": approvals}
        return {"start": start.isoformat(), "end": end.isoformat(), "asset_ids": list(asset_ids), "limit": 5000,
                "truncated": [], **{k: [] if empty else [r for r in rows if kept(r)] for k, rows in found.items()}}

    def dashboard(self):
        self._read([])
        empty = self.state == "Empty"
        assets = [] if empty else self.store.assets
        inspections = [] if empty else self.store.inspections
        incidents = [] if empty else self.store.incidents
        days: dict[str, dict] = {}
        for r in reversed(inspections):
            date = r["created_at"][:10]
            day = days.setdefault(date, {"date": date, "normal": 0, "anomalous": 0})
            day["anomalous" if r["is_anomaly"] else "normal"] += 1
        active = [r for r in incidents if r["status"] not in ("resolved", "rejected")]
        return {
            "machines": len(assets),
            "active_incidents": len(active),
            "anomalies": sum(r["is_anomaly"] for r in inspections),
            "pending_maintenance": sum(r["status"] in ("approved", "assigned") for r in incidents),
            "resolved_incidents": sum(r["status"] == "resolved" for r in incidents),
            "severity": dict(Counter(r["severity"] for r in active)),
            "daily": list(days.values()),
            "activity": [] if empty else self.store.audit_logs[:6],
        }

    # Session-only edits
    def create_asset(self, payload):
        if payload["name"] in [a["name"] for a in self.store.assets]:
            raise ApiError("A machine with that name already exists.")
        asset = {**payload, "id": f"SAMPLE-AST-{len(self.store.assets) + 1:02}"}
        self.store.assets.append(asset)
        self.store.log("Machine added", asset["id"])
        return asset

    def create_incident(self, payload):
        now = datetime.now(timezone.utc).isoformat()
        incident = {
            "description": "", "inspection_id": None, "technician_id": None, "assignee": None, **payload,
            "asset_name": self._find(self.store.assets, payload["asset_id"])["name"],
            "id": f"SAMPLE-INC-{len(self.store.incidents) + 1:03}", "status": "new", "created_at": now,
            "events": [{"created_at": now, "actor": YOU, "event": "Incident created"}],
        }
        self.store.incidents.insert(0, incident)
        self.store.log("Incident created", incident["id"])
        return incident

    def update_incident(self, incident_id, payload):
        incident, payload = self.incident(incident_id), dict(payload)
        if note := payload.pop("note", None):
            payload["resolution"] = note
        if technician_id := payload.get("technician_id"):
            payload["assignee"] = self._find(self.store.technicians, technician_id)["name"]
            if incident["status"] == "approved":
                payload["status"] = "assigned"
        for field, value in payload.items():
            if incident.get(field) == value:
                continue
            change = f"{field.capitalize()} changed from {incident.get(field) or 'none'} to {value or 'none'}"
            incident[field] = value
            incident["events"].append({
                "created_at": datetime.now(timezone.utc).isoformat(), "actor": YOU, "event": change,
            })
            self.store.log(change, incident_id)
        return incident

    def decide(self, approval_id, decision, reason):
        approval = self._find(self.store.approvals, approval_id)
        if approval["status"] != "pending":
            raise ApiError("This request was already decided.")
        approval.update(status=decision, reason=reason, decided_at=datetime.now(timezone.utc).isoformat())
        self.store.log(f"Request {decision}", approval_id)
        if approval["run_id"]:
            self._find(self.store.agent_runs, approval["run_id"]).update(
                status="completed", outcome="ticket_created" if decision == "approved" else "ticket_rejected")
        if decision == "approved":
            payload = approval["payload"]
            self.incident(payload["incident_id"])["tickets"] = [{
                "id": f"SAMPLE-TKT-{approval_id[-1]}", "title": payload["title"], "priority": payload["severity"],
                "description": payload["description"], "approval_id": approval_id}]
            self.update_incident(payload["incident_id"], {"status": "approved"})
            self.update_incident(payload["incident_id"], {"technician_id": "SAMPLE-TEC-3"})
        else:
            self.update_incident(approval["payload"]["incident_id"], {"status": "rejected", "note": reason})
        return approval

    def verify_inspection(self, inspection_id, verdict):
        inspection = self._find(self.store.inspections, inspection_id)
        inspection["verdict"] = verdict
        self.store.log("Detection confirmed" if verdict == "confirmed" else "Detection marked as a false alarm",
                       inspection_id)
        if verdict == "confirmed":
            self.create_incident({
                "title": f"Anomaly confirmed: {inspection['asset_name']}", "asset_id": inspection["asset_id"],
                "severity": "medium", "description": "Sample incident.", "inspection_id": inspection_id})
        return inspection

    def propose_ticket(self, incident_id, description):
        incident = self.incident(incident_id)
        self.store.approvals.append({
            "id": f"SAMPLE-APR-{len(self.store.approvals) + 1}", "action": "create_maintenance_ticket",
            "status": "pending", "run_id": None, "created_at": datetime.now(timezone.utc).isoformat(),
            "payload": {"title": f"Maintenance: {incident['title']}", "severity": incident["severity"],
                        "incident_id": incident_id, "asset_id": incident["asset_id"],
                        "asset_name": incident["asset_name"], "inspection_id": incident["inspection_id"],
                        "description": description, "sources": []}})
        self.update_incident(incident_id, {"status": "awaiting_approval"})

    def update_user(self, user_id, payload):
        self._find(self.store.users, user_id).update(payload)
        self.store.log("User changed", user_id)

    def create_technician(self, payload):
        self.store.technicians.append({**payload, "id": f"SAMPLE-TEC-{len(self.store.technicians) + 1}",
                                       "is_active": True, "open_jobs": 0})
        self.store.log("Technician added", self.store.technicians[-1]["id"])

    def update_technician(self, technician_id, payload):
        self._find(self.store.technicians, technician_id).update(payload)
        self.store.log("Technician changed", technician_id)

    def create_automation(self, payload):
        rule = {**payload, "id": f"SAMPLE-RUL-{len(self.store.automations) + 1}"}
        self.store.automations.append(rule)
        self.store.log("Rule created", rule["id"])
        return rule

    def set_automation(self, rule_id, enabled):
        rule = self._find(self.store.automations, rule_id)
        rule["is_enabled"] = enabled
        self.store.log(f"Rule turned {'on' if enabled else 'off'}", rule_id)
        return rule

    # Model-backed actions never return made-up results
    def _unavailable(self, *args, **kwargs):
        raise NotConnected(NOT_CONNECTED)

    inspect_image = inspect_dataset_image = inspect_video = check_frame = load_results = _unavailable
    upload_document = delete_document = search = ask = start_agent_run = cancel_agent_run = _unavailable
