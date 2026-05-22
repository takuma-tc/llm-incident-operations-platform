"""Repository layer: all database access goes through these classes.

Services call repositories; routes never touch SQLAlchemy directly.
Each repository method flushes but does not commit — the session
lifecycle (and commit/rollback) is managed by the get_db dependency.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import (
    ActionItem,
    GeneratedReport,
    Incident,
    IncidentMessage,
    IncidentStatus,
    LogEntry,
    MaintenanceNote,
    SeverityLevel,
)


class IncidentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, data: dict[str, Any]) -> Incident:
        incident = Incident(**data)
        self.db.add(incident)
        self.db.flush()
        self.db.refresh(incident)
        return incident

    def get_by_pk(self, pk: str | UUID) -> Incident | None:
        return self.db.get(Incident, str(pk))

    def get_by_incident_id(self, incident_id: str) -> Incident | None:
        stmt = select(Incident).where(Incident.incident_id == incident_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list(self, skip: int = 0, limit: int = 50) -> list[Incident]:
        stmt = select(Incident).order_by(desc(Incident.created_at)).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def update(self, incident: Incident, data: dict[str, Any]) -> Incident:
        for key, value in data.items():
            setattr(incident, key, value)
        self.db.flush()
        self.db.refresh(incident)
        return incident

    def update_severity(self, incident: Incident, severity: SeverityLevel) -> Incident:
        incident.severity = severity
        self.db.flush()
        return incident

    def update_status(self, incident: Incident, status: IncidentStatus) -> Incident:
        incident.status = status
        self.db.flush()
        return incident

    def count(self) -> int:
        from sqlalchemy import func

        return self.db.execute(select(func.count(Incident.id))).scalar_one()


class LogEntryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_bulk(self, entries: list[dict[str, Any]]) -> list[LogEntry]:
        db_entries = [LogEntry(**e) for e in entries]
        self.db.add_all(db_entries)
        self.db.flush()
        return db_entries

    def get_for_incident(self, incident_pk: str | UUID) -> list[LogEntry]:
        stmt = (
            select(LogEntry)
            .where(LogEntry.incident_id == str(incident_pk))
            .order_by(LogEntry.timestamp)
        )
        return list(self.db.execute(stmt).scalars().all())


class MessageRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_bulk(self, messages: list[dict[str, Any]]) -> list[IncidentMessage]:
        db_msgs = [IncidentMessage(**m) for m in messages]
        self.db.add_all(db_msgs)
        self.db.flush()
        return db_msgs

    def get_for_incident(self, incident_pk: str | UUID) -> list[IncidentMessage]:
        stmt = (
            select(IncidentMessage)
            .where(IncidentMessage.incident_id == str(incident_pk))
            .order_by(IncidentMessage.timestamp)
        )
        return list(self.db.execute(stmt).scalars().all())


class MaintenanceNoteRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_bulk(self, notes: list[dict[str, Any]]) -> list[MaintenanceNote]:
        db_notes = [MaintenanceNote(**n) for n in notes]
        self.db.add_all(db_notes)
        self.db.flush()
        return db_notes

    def get_for_incident(self, incident_pk: str | UUID) -> list[MaintenanceNote]:
        stmt = (
            select(MaintenanceNote)
            .where(MaintenanceNote.incident_id == str(incident_pk))
            .order_by(MaintenanceNote.timestamp)
        )
        return list(self.db.execute(stmt).scalars().all())


class ReportRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, data: dict[str, Any]) -> GeneratedReport:
        report = GeneratedReport(**data)
        self.db.add(report)
        self.db.flush()
        self.db.refresh(report)
        return report

    def get_by_pk(self, pk: str | UUID) -> GeneratedReport | None:
        return self.db.get(GeneratedReport, str(pk))

    def list_for_incident(self, incident_pk: str | UUID) -> list[GeneratedReport]:
        stmt = (
            select(GeneratedReport)
            .where(GeneratedReport.incident_id == str(incident_pk))
            .order_by(desc(GeneratedReport.created_at))
        )
        return list(self.db.execute(stmt).scalars().all())


class ActionItemRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_bulk(self, items: list[dict[str, Any]]) -> list[ActionItem]:
        db_items = [ActionItem(**i) for i in items]
        self.db.add_all(db_items)
        self.db.flush()
        return db_items

    def get_for_incident(self, incident_pk: str | UUID) -> list[ActionItem]:
        stmt = (
            select(ActionItem)
            .where(ActionItem.incident_id == str(incident_pk))
            .order_by(ActionItem.priority, ActionItem.created_at)
        )
        return list(self.db.execute(stmt).scalars().all())
