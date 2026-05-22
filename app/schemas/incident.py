from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.db.models import IncidentStatus, SeverityLevel


class IncidentCreate(BaseModel):
    incident_id: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Human-readable identifier, e.g. INC-2024-001",
        examples=["INC-2024-001"],
    )
    title: str = Field(..., min_length=5, max_length=500)
    affected_service: str = Field(..., min_length=1, max_length=200)
    affected_region: str | None = None
    severity: SeverityLevel | None = Field(
        None,
        description="Leave empty to let the platform classify automatically",
    )
    started_at: datetime
    resolved_at: datetime | None = None
    status: IncidentStatus = IncidentStatus.OPEN
    customer_impact: str | None = None
    source_system: str | None = None
    raw_metadata: dict[str, Any] | None = None

    @model_validator(mode="after")
    def resolved_after_started(self) -> "IncidentCreate":
        if self.resolved_at and self.resolved_at < self.started_at:
            raise ValueError("resolved_at must be after started_at")
        return self


class IncidentUpdate(BaseModel):
    title: str | None = None
    severity: SeverityLevel | None = None
    status: IncidentStatus | None = None
    resolved_at: datetime | None = None
    customer_impact: str | None = None


class IncidentResponse(BaseModel):
    id: UUID
    incident_id: str
    title: str
    affected_service: str
    affected_region: str | None
    severity: SeverityLevel | None
    started_at: datetime
    resolved_at: datetime | None
    status: IncidentStatus
    customer_impact: str | None
    source_system: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IncidentListResponse(BaseModel):
    total: int
    items: list[IncidentResponse]


class CSVIngestionResult(BaseModel):
    imported: int
    skipped: int
    errors: list[str]
