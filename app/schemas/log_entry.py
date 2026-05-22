from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class LogEntryCreate(BaseModel):
    timestamp: datetime
    level: str = Field(..., description="ERROR | WARN | INFO | DEBUG | CRITICAL")
    message: str
    service: str | None = None
    host: str | None = None
    trace_id: str | None = None
    log_metadata: dict[str, Any] | None = None


class LogEntryBatchCreate(BaseModel):
    entries: list[LogEntryCreate] = Field(..., min_length=1, max_length=5000)


class LogEntryResponse(BaseModel):
    id: UUID
    incident_id: UUID
    timestamp: datetime
    level: str
    message: str
    service: str | None
    host: str | None
    trace_id: str | None

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    timestamp: datetime
    sender: str = Field(..., min_length=1, max_length=200)
    channel: str | None = None
    message: str = Field(..., min_length=1)
    platform: str = "slack"
    message_metadata: dict[str, Any] | None = None


class MessageBatchCreate(BaseModel):
    messages: list[MessageCreate] = Field(..., min_length=1, max_length=1000)


class MessageResponse(BaseModel):
    id: UUID
    incident_id: UUID
    timestamp: datetime
    sender: str
    channel: str | None
    message: str
    platform: str

    model_config = {"from_attributes": True}


class MaintenanceNoteCreate(BaseModel):
    timestamp: datetime
    author: str = Field(..., min_length=1, max_length=200)
    category: str | None = Field(
        None,
        description="change | deploy | config | infra | observation",
    )
    content: str = Field(..., min_length=1)
    note_metadata: dict[str, Any] | None = None


class MaintenanceNoteBatchCreate(BaseModel):
    notes: list[MaintenanceNoteCreate] = Field(..., min_length=1, max_length=500)


class MaintenanceNoteResponse(BaseModel):
    id: UUID
    incident_id: UUID
    timestamp: datetime
    author: str
    category: str | None
    content: str

    model_config = {"from_attributes": True}
