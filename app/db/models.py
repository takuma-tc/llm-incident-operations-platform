"""SQLAlchemy ORM models.

The GUID TypeDecorator ensures UUID columns work transparently on both
PostgreSQL (native UUID) and SQLite (used in tests as CHAR(36)).
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class GUID(TypeDecorator):
    """Database-agnostic UUID stored as CHAR(36) on non-native-UUID backends."""

    impl = String(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return uuid.UUID(value) if isinstance(value, str) else value


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


# ── Enumerations ──────────────────────────────────────────────────────────────


class SeverityLevel(StrEnum):
    SEV1 = "SEV1"
    SEV2 = "SEV2"
    SEV3 = "SEV3"
    SEV4 = "SEV4"


class IncidentStatus(StrEnum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATING = "mitigating"
    RESOLVED = "resolved"
    POSTMORTEM = "postmortem"
    CLOSED = "closed"


class TimelineEventType(StrEnum):
    DETECTION = "detection"
    ESCALATION = "escalation"
    INVESTIGATION = "investigation"
    MITIGATION = "mitigation"
    RESOLUTION = "resolution"
    FOLLOW_UP = "follow_up"


class ActionItemPriority(StrEnum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class ActionItemStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    WONT_DO = "wont_do"


# ── ORM Models ────────────────────────────────────────────────────────────────


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(String(50), unique=True, nullable=False, index=True)
    title = Column(String(500), nullable=False)
    affected_service = Column(String(200), nullable=False)
    affected_region = Column(String(100), nullable=True)
    severity = Column(Enum(SeverityLevel), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(Enum(IncidentStatus), nullable=False, default=IncidentStatus.OPEN)
    customer_impact = Column(Text, nullable=True)
    source_system = Column(String(100), nullable=True)
    raw_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    log_entries = relationship("LogEntry", back_populates="incident", cascade="all, delete-orphan")
    messages = relationship(
        "IncidentMessage", back_populates="incident", cascade="all, delete-orphan"
    )
    maintenance_notes = relationship(
        "MaintenanceNote", back_populates="incident", cascade="all, delete-orphan"
    )
    reports = relationship(
        "GeneratedReport", back_populates="incident", cascade="all, delete-orphan"
    )
    action_items = relationship(
        "ActionItem", back_populates="incident", cascade="all, delete-orphan"
    )


class LogEntry(Base):
    __tablename__ = "log_entries"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(GUID, ForeignKey("incidents.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    level = Column(String(20), nullable=False)  # ERROR, WARN, INFO, DEBUG, CRITICAL
    message = Column(Text, nullable=False)
    service = Column(String(200), nullable=True)
    host = Column(String(200), nullable=True)
    trace_id = Column(String(100), nullable=True)
    log_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    incident = relationship("Incident", back_populates="log_entries")


class IncidentMessage(Base):
    __tablename__ = "incident_messages"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(GUID, ForeignKey("incidents.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    sender = Column(String(200), nullable=False)
    channel = Column(String(200), nullable=True)
    message = Column(Text, nullable=False)
    platform = Column(String(50), nullable=True, default="slack")
    message_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    incident = relationship("Incident", back_populates="messages")


class MaintenanceNote(Base):
    __tablename__ = "maintenance_notes"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(GUID, ForeignKey("incidents.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    author = Column(String(200), nullable=False)
    # change | deploy | config | infra | observation
    category = Column(String(100), nullable=True)
    content = Column(Text, nullable=False)
    note_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    incident = relationship("Incident", back_populates="maintenance_notes")


class GeneratedReport(Base):
    __tablename__ = "generated_reports"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(GUID, ForeignKey("incidents.id"), nullable=False, index=True)
    report_type = Column(String(50), nullable=False, default="postmortem")
    content = Column(JSON, nullable=False)  # Structured postmortem sections
    model_used = Column(String(100), nullable=True)
    llm_mode = Column(String(20), nullable=True)  # "real" or "mock"
    generation_duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))

    incident = relationship("Incident", back_populates="reports")
    action_items = relationship("ActionItem", back_populates="report", cascade="all, delete-orphan")


class ActionItem(Base):
    __tablename__ = "action_items"

    id = Column(GUID, primary_key=True, default=_uuid)
    incident_id = Column(GUID, ForeignKey("incidents.id"), nullable=False, index=True)
    report_id = Column(GUID, ForeignKey("generated_reports.id"), nullable=True)
    description = Column(Text, nullable=False)
    owner = Column(String(200), nullable=True)
    priority = Column(Enum(ActionItemPriority), nullable=False, default=ActionItemPriority.P2)
    due_date = Column(DateTime(timezone=True), nullable=True)
    status = Column(Enum(ActionItemStatus), nullable=False, default=ActionItemStatus.OPEN)
    is_preventive = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    incident = relationship("Incident", back_populates="action_items")
    report = relationship("GeneratedReport", back_populates="action_items")
