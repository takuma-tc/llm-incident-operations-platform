"""BigQuery analytics export module (optional).

Exports generated postmortem reports and action items to BigQuery for
cross-incident analytics, trending, and SLA reporting.

Requires: pip install llm-incident-operations-platform[bigquery]

Usage (standalone):
  python -m app.services.analytics_export --incident-id INC-2024-001
  python -m app.services.analytics_export --all-unexported
"""

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

from app.core.config import settings

logger = logging.getLogger(__name__)


def _require_bigquery():
    try:
        from google.cloud import bigquery as bq

        return bq
    except ImportError as exc:
        raise RuntimeError(
            "google-cloud-bigquery is not installed. "
            "Run: pip install 'llm-incident-operations-platform[bigquery]'"
        ) from exc


class BigQueryExporter:
    """Exports report data to BigQuery tables for analytics."""

    REPORTS_TABLE = "incident_reports"
    ACTION_ITEMS_TABLE = "action_items"

    def __init__(self) -> None:
        bq = _require_bigquery()
        if not settings.bigquery_project_id:
            raise RuntimeError("BIGQUERY_PROJECT_ID must be set for BigQuery export")
        self._client = bq.Client(project=settings.bigquery_project_id)
        self._dataset = settings.bigquery_dataset_id

    def _table_ref(self, table_name: str) -> str:
        return f"{settings.bigquery_project_id}.{self._dataset}.{table_name}"

    def export_report(self, report, incident) -> bool:
        """Export a single GeneratedReport to BigQuery."""
        row = {
            "report_id": str(report.id),
            "incident_id": str(incident.id),
            "incident_ref": incident.incident_id,
            "incident_title": incident.title,
            "affected_service": incident.affected_service,
            "affected_region": incident.affected_region,
            "severity": incident.severity.value if incident.severity else None,
            "status": incident.status.value,
            "started_at": incident.started_at.isoformat() if incident.started_at else None,
            "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
            "mttr_minutes": report.content.get("mttr_minutes"),
            "detection_gap_minutes": report.content.get("detection_gap_minutes"),
            "report_type": report.report_type,
            "model_used": report.model_used,
            "llm_mode": report.llm_mode,
            "generation_duration_ms": report.generation_duration_ms,
            "evidence_log_entries": report.content.get("evidence_counts", {}).get("log_entries", 0),
            "evidence_messages": report.content.get("evidence_counts", {}).get("messages", 0),
            "timeline_events": report.content.get("evidence_counts", {}).get("timeline_events", 0),
            "root_cause_count": len(report.content.get("root_cause_candidates", [])),
            "executive_summary": report.content.get("executive_summary", ""),
            "report_created_at": report.created_at.isoformat(),
            "exported_at": datetime.now(UTC).isoformat(),
        }

        errors = self._client.insert_rows_json(self._table_ref(self.REPORTS_TABLE), [row])
        if errors:
            logger.error("BigQuery insert error (reports): %s", errors)
            return False

        logger.info("Exported report %s to BigQuery", report.id)
        return True

    def export_action_items(self, action_items, incident) -> int:
        """Export action items to BigQuery. Returns count of rows inserted."""
        if not action_items:
            return 0

        rows = [
            {
                "action_item_id": str(item.id),
                "incident_id": str(incident.id),
                "incident_ref": incident.incident_id,
                "report_id": str(item.report_id) if item.report_id else None,
                "description": item.description,
                "owner": item.owner,
                "priority": item.priority.value if item.priority else None,
                "status": item.status.value if item.status else None,
                "is_preventive": item.is_preventive,
                "due_date": item.due_date.isoformat() if item.due_date else None,
                "created_at": item.created_at.isoformat(),
                "exported_at": datetime.now(UTC).isoformat(),
            }
            for item in action_items
        ]

        errors = self._client.insert_rows_json(self._table_ref(self.ACTION_ITEMS_TABLE), rows)
        if errors:
            logger.error("BigQuery insert error (action_items): %s", errors)
            return 0

        logger.info("Exported %d action items to BigQuery", len(rows))
        return len(rows)

    @classmethod
    def get_schema_ddl(cls) -> str:
        """Return CREATE TABLE DDL statements for initial BigQuery setup."""
        return f"""
-- Run once to create analytics tables in your BigQuery dataset.

CREATE TABLE IF NOT EXISTS `{settings.bigquery_project_id}.{settings.bigquery_dataset_id}.incident_reports` (
  report_id              STRING NOT NULL,
  incident_id            STRING NOT NULL,
  incident_ref           STRING,
  incident_title         STRING,
  affected_service       STRING,
  affected_region        STRING,
  severity               STRING,
  status                 STRING,
  started_at             TIMESTAMP,
  resolved_at            TIMESTAMP,
  mttr_minutes           INT64,
  detection_gap_minutes  INT64,
  report_type            STRING,
  model_used             STRING,
  llm_mode               STRING,
  generation_duration_ms INT64,
  evidence_log_entries   INT64,
  evidence_messages      INT64,
  timeline_events        INT64,
  root_cause_count       INT64,
  executive_summary      STRING,
  report_created_at      TIMESTAMP,
  exported_at            TIMESTAMP
)
PARTITION BY DATE(started_at)
CLUSTER BY affected_service, severity;

CREATE TABLE IF NOT EXISTS `{settings.bigquery_project_id}.{settings.bigquery_dataset_id}.action_items` (
  action_item_id  STRING NOT NULL,
  incident_id     STRING NOT NULL,
  incident_ref    STRING,
  report_id       STRING,
  description     STRING,
  owner           STRING,
  priority        STRING,
  status          STRING,
  is_preventive   BOOL,
  due_date        TIMESTAMP,
  created_at      TIMESTAMP,
  exported_at     TIMESTAMP
)
PARTITION BY DATE(created_at)
CLUSTER BY priority, status;
"""
