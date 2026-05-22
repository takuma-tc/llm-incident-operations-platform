"""Incident ingestion service.

Handles bulk ingestion of incident data from:
  - CSV exports (batch incident records)
  - Individual incident creation via the API

Post-ingestion, automatically runs rule-based severity classification if
severity was not explicitly provided by the caller.
"""

import csv
import io
import logging
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models import IncidentStatus, SeverityLevel
from app.db.repositories import IncidentRepository
from app.schemas.incident import CSVIngestionResult, IncidentCreate
from app.services.severity_classifier import SeverityClassifier

logger = logging.getLogger(__name__)

_REQUIRED_CSV_COLUMNS = {"incident_id", "title", "affected_service", "started_at"}

_classifier = SeverityClassifier()


def _parse_datetime(value: str) -> datetime | None:
    if not value or not value.strip():
        return None
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(value.strip(), fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt
        except ValueError:
            continue
    raise ValueError(f"Unrecognised datetime format: {value!r}")


class IncidentIngestionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self._repo = IncidentRepository(db)

    def create_incident(self, payload: IncidentCreate):
        existing = self._repo.get_by_incident_id(payload.incident_id)
        if existing:
            return existing, False  # (incident, was_created)

        data = payload.model_dump()
        incident = self._repo.create(data)

        # Auto-classify severity if not supplied
        if incident.severity is None:
            result = _classifier.classify(incident)
            self._repo.update_severity(incident, result.severity)
            logger.info(
                "Auto-classified %s as %s (confidence=%.2f, rule=%r)",
                incident.incident_id,
                result.severity,
                result.confidence,
                result.matched_rule,
            )

        return incident, True

    def ingest_csv(self, csv_content: str) -> CSVIngestionResult:
        reader = csv.DictReader(io.StringIO(csv_content))
        if not reader.fieldnames:
            return CSVIngestionResult(imported=0, skipped=0, errors=["Empty or invalid CSV"])

        missing = _REQUIRED_CSV_COLUMNS - set(reader.fieldnames)
        if missing:
            return CSVIngestionResult(
                imported=0,
                skipped=0,
                errors=[f"CSV missing required columns: {sorted(missing)}"],
            )

        imported = 0
        skipped = 0
        errors: list[str] = []

        for row_num, row in enumerate(reader, start=2):
            try:
                started_at = _parse_datetime(row["started_at"])
                if not started_at:
                    raise ValueError("started_at is required")

                resolved_at = _parse_datetime(row.get("resolved_at", ""))

                raw_severity = row.get("severity", "").strip().upper() or None
                severity = SeverityLevel(raw_severity) if raw_severity else None

                raw_status = row.get("status", "open").strip().lower() or "open"
                try:
                    status = IncidentStatus(raw_status)
                except ValueError:
                    status = IncidentStatus.OPEN

                payload = IncidentCreate(
                    incident_id=row["incident_id"].strip(),
                    title=row["title"].strip(),
                    affected_service=row["affected_service"].strip(),
                    affected_region=row.get("affected_region", "").strip() or None,
                    severity=severity,
                    started_at=started_at,
                    resolved_at=resolved_at,
                    status=status,
                    customer_impact=row.get("customer_impact", "").strip() or None,
                    source_system=row.get("source_system", "").strip() or None,
                )
                _, was_created = self.create_incident(payload)
                if was_created:
                    imported += 1
                else:
                    skipped += 1
                    logger.debug("Skipped duplicate: %s", row["incident_id"])

            except Exception as exc:
                msg = f"Row {row_num}: {exc}"
                errors.append(msg)
                logger.warning("CSV ingestion error — %s", msg)

        logger.info(
            "CSV ingestion complete: imported=%d skipped=%d errors=%d",
            imported,
            skipped,
            len(errors),
        )
        return CSVIngestionResult(imported=imported, skipped=skipped, errors=errors)
