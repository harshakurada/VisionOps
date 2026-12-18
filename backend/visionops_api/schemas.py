"""What the API accepts."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

Severity = Literal["low", "medium", "high", "critical"]
Status = Literal["open", "scheduled", "in_progress", "resolved"]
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
    # Left out means unchanged. Only the assignee may be cleared with null.
    status: Status = None
    severity: Severity = None
    assignee: str | None = Field(None, max_length=120)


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
