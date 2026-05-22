from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import ActionItemPriority, ActionItemStatus


class ReportGenerationRequest(BaseModel):
    report_type: str = Field(
        default="postmortem", description="Currently only 'postmortem' is supported"
    )
    include_action_items: bool = True


class TimelineEventSchema(BaseModel):
    timestamp: datetime
    event_type: str
    source: str
    actor: str | None
    content: str
    confidence: float


class ActionItemCreate(BaseModel):
    description: str
    owner: str | None = None
    priority: ActionItemPriority = ActionItemPriority.P2
    due_date: datetime | None = None
    is_preventive: bool = False


class ActionItemResponse(BaseModel):
    id: UUID
    incident_id: UUID
    report_id: UUID | None
    description: str
    owner: str | None
    priority: ActionItemPriority
    due_date: datetime | None
    status: ActionItemStatus
    is_preventive: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class PostmortemContent(BaseModel):
    """Structured sections of a postmortem report."""

    incident_overview: str
    timeline_summary: str
    customer_impact: str
    root_cause_candidates: list[str]
    contributing_factors: list[str]
    what_went_well: list[str]
    what_went_wrong: list[str]
    corrective_actions: list[dict[str, Any]]
    preventive_actions: list[dict[str, Any]]
    open_questions: list[str]
    severity_rationale: str
    executive_summary: str
    detection_gap_minutes: int | None = None
    mttr_minutes: int | None = None


class GeneratedReportResponse(BaseModel):
    id: UUID
    incident_id: UUID
    report_type: str
    content: dict[str, Any]
    model_used: str | None
    llm_mode: str | None
    generation_duration_ms: int | None
    created_at: datetime

    model_config = {"from_attributes": True}
