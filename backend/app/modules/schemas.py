from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Pin(Input):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0, le=5000)
    confirmed_by_user: Literal[True]
    source: Literal["GPS_CONFIRMED", "MANUAL"]
    address: str = Field(default="", max_length=240)


class Submit(Input):
    text: str = Field(min_length=5, max_length=5000)
    language_hint: Literal["en", "hi", "mr", "auto"] = "auto"
    incident_location: Pin | None = None
    sensitive: bool = False
    asset: str | None = Field(None, max_length=80)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=4)
    policy_answers: dict = Field(default_factory=dict, max_length=32)
    transcript_confirmed: bool = False


class Route(Input):
    category: str = Field(min_length=2, max_length=60)
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"]
    officer: UUID
    policy_version: int = Field(gt=0)
    incident: UUID | None = None


class Action(Input):
    version: int = Field(gt=0)
    action: Literal[
        "assign",
        "start",
        "resolve",
        "close",
        "reopen",
        "clarify",
        "reply",
        "unlink",
        "retry",
        "confirm_service",
        "feedback",
        "proceed",
    ]
    note: str = Field(default="", max_length=1000)
    route: Route | None = None
    score: int | None = Field(None, ge=1, le=5)
    evidence: UUID | None = None
    service_code: str | None = Field(None, max_length=60)


class Policy(Input):
    department: str = Field(min_length=2, max_length=80)
    category: str = Field(pattern="^[A-Za-z0-9_-]{2,60}$")
    review: bool = True
    restricted: bool = False
    radius: int = Field(ge=0, le=2000)
    hours: int = Field(gt=0, le=8760)
    active: bool = True


class Roster(Input):
    tier: int | None = Field(None, ge=0, le=2, strict=True)
    uid: UUID
    department: str
    capacity: int = Field(gt=0, le=500)
    available: bool = True


class Decision(Input):
    decision: Literal["approve", "modify", "reject", "clarify"]
    version: int
    comment: str = Field(min_length=3, max_length=500)
    route: Route | None = None


class Summary(BaseModel):
    id: UUID
    tracking_id: str
    status: str
    processing_status: str
    created: datetime
    category: str | None
    priority: str | None
    due: datetime | None
    level: int
    restricted: bool


class Receipt(Summary):
    extracted: dict | None = None
    original_text: str
    language: str
    asset: str | None
    estimate: dict | None
    resolved: datetime | None
    version: int
    incident: UUID | None
    officer: UUID | None = None
    policy_version: int | None = None


class Detail(Receipt):
    human_intervention_required: bool = False
    deadlines: list[dict] = Field(default_factory=list)
    silence: dict | None = None
    policy: dict | None = None
    service_correction: dict | None = None
    work: dict | None = None
    location: dict | None
    evidence_checks: list[dict] | None = None
    attachments: list[dict]
    history: list[dict]
    audit: list[dict] | None = None


class TaskDraft(Input):
    title: str = Field(min_length=3, max_length=120)
    department: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)
    hours: int = Field(default=48, ge=1, le=720)
    required: bool = True
    needs: list[int] = Field(default_factory=list, max_length=11)
    after: list[UUID] = Field(default_factory=list, max_length=11)


class TaskPlan(Input):
    tasks: list[TaskDraft] = Field(min_length=1, max_length=12)


class TaskAction(Input):
    action: Literal["start", "progress", "complete", "transfer", "reassign"]
    note: str = Field(default="", max_length=500)
    department: str | None = Field(None, max_length=120)
