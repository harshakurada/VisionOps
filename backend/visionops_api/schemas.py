"""What the API accepts."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

Severity = Literal["low", "medium", "high", "critical"]
# The other statuses are reached by an approval or an assignment, never by hand.
Status = Literal["new", "under_investigation", "in_progress", "resolved", "rejected"]
# The strict pattern also keeps IDs safe to place in database filters.
RecordId = Annotated[str, Path(pattern=r"^[A-Z]{3}-[0-9]{4,12}$")]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewAsset(Body):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(pattern=r"^[a-z0-9_]{1,60}$")
    location: str = Field("", max_length=120)


class NewIncident(Body):
    title: str = Field(min_length=1, max_length=200)
    asset_id: str = Field(max_length=20)
    severity: Severity
    description: str = Field("", max_length=4000)


class IncidentChanges(Body):
    # Left out means unchanged. Resolving and rejecting need a note.
    status: Status = None
    severity: Severity = None
    technician_id: str = Field(None, pattern=r"^TEC-[0-9]{4,12}$")
    note: str = Field("", max_length=1000)


class UserChanges(Body):
    name: str = Field(None, min_length=1, max_length=120)
    role: Literal["operator", "engineer", "admin"] = None
    is_active: bool = None


class Verdict(Body):
    verdict: Literal["confirmed", "false_alarm"]


class Proposal(Body):
    description: str = Field(min_length=10, max_length=4000)


Skills = Annotated[list[Annotated[str, Field(pattern=r"^[a-z0-9_]{1,60}$")]], Field(max_length=60)]


class NewTechnician(Body):
    name: str = Field(min_length=1, max_length=120)
    skills: Skills = []  # product categories. Empty means any machine
    max_open: int = Field(3, ge=1, le=20)


class TechnicianChanges(Body):
    name: str = Field(None, min_length=1, max_length=120)
    skills: Skills = None
    max_open: int = Field(None, ge=1, le=20)
    is_active: bool = None


class Decision(Body):
    decision: Literal["approved", "rejected"]
    reason: str = Field("", max_length=500)

    @model_validator(mode="after")
    def rejection_needs_reason(self):
        if self.decision == "rejected" and not self.reason:
            raise ValueError("Add a reason before rejecting.")
        return self


class NewInvestigation(Body):
    incident_id: str = Field(pattern=r"^INC-[0-9]{4,12}$")


class NewRule(Body):
    name: str = Field(min_length=1, max_length=120)
    trigger: Literal["anomaly_detected"]
    min_score: float = Field(ge=0, le=1)
    action: Literal["start_agent_run"]
    is_enabled: bool = False


class RuleSwitch(Body):
    is_enabled: bool


class Search(Body):
    query: str = Field(min_length=2, max_length=1000)
    document_id: str | None = Field(None, pattern=r"^DOC-[0-9]{4,12}$")
    limit: int = Field(5, ge=1, le=20)


class Question(Body):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: UUID | None = None
    asset_id: str | None = Field(None, pattern=r"^AST-[0-9]{4,12}$")
