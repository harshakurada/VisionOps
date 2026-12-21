"""Starts the agent on new incidents that came from an inspection, when an automation rule says so."""
import logging

from .errors import Problem

log = logging.getLogger("visionops")


class Automation:
    def __init__(self, db, agent):
        self._db, self._agent = db, agent

    def incident_created(self, incident_id: str, inspection_id: str, score: float, actor: str,
                         request_id: str) -> str | None:
        """Returns the ID of the run it started. Never fails: the incident is already saved and must stay usable."""
        try:
            return self._apply(incident_id, inspection_id, score, actor, request_id)
        except Exception:
            log.exception("The automation rules could not be applied to %s", incident_id)
            return None

    def _apply(self, incident_id, inspection_id, score, actor, request_id) -> str | None:
        run_id = None
        for rule in self._db.select("automation_rules", select="id", is_enabled="is.true", trigger="eq.anomaly_detected",
                                    min_score=f"lte.{score}", order="min_score.desc,id"):
            started, why = None, "Another rule already started the agent."
            if not run_id:
                started, why = self._start(incident_id, actor, request_id)
                run_id = started
            self._db.call("record_automation", p_rule_id=rule["id"], p_inspection_id=inspection_id, p_run_id=started,
                          p_status="started" if started else "skipped", p_error=why)
        return run_id

    def _start(self, incident_id, actor, request_id) -> tuple[str | None, str | None]:
        if not self._agent.ready:
            return None, "The agent needs a Groq key."
        try:
            self._agent.check_space()
            run_id = self._db.call("start_investigation", p_actor=actor, p_incident_id=incident_id,
                                   p_request_id=request_id, p_trigger="automation")
        except Problem as problem:
            return None, problem.message
        self._agent.submit(run_id)
        return run_id, None
