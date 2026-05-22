#!/usr/bin/env python3
"""Export generated postmortem reports and action items to BigQuery.

Requires: pip install 'llm-incident-operations-platform[bigquery]'
Requires: BIGQUERY_PROJECT_ID, BIGQUERY_DATASET_ID environment variables.

Usage:
    python scripts/export_reports_to_bigquery.py
    python scripts/export_reports_to_bigquery.py --incident-id INC-2024-001
    python scripts/export_reports_to_bigquery.py --print-ddl
"""

import argparse
import logging
import sys
from pathlib import Path

# Allow running from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.models import Base
from app.db.repositories import ActionItemRepository, IncidentRepository, ReportRepository
from app.db.session import SessionLocal, engine
from app.services.analytics_export import BigQueryExporter

configure_logging()
logger = logging.getLogger("export_reports")


def export_all(exporter: BigQueryExporter) -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        inc_repo = IncidentRepository(db)
        rpt_repo = ReportRepository(db)
        act_repo = ActionItemRepository(db)

        incidents = inc_repo.list(skip=0, limit=1000)
        exported = 0
        for incident in incidents:
            reports = rpt_repo.list_for_incident(incident.id)
            for report in reports:
                ok = exporter.export_report(report, incident)
                if ok:
                    action_items = act_repo.get_for_incident(incident.id)
                    report_items = [a for a in action_items if str(a.report_id) == str(report.id)]
                    exporter.export_action_items(report_items, incident)
                    exported += 1
        logger.info("Exported %d reports to BigQuery", exported)
    finally:
        db.close()


def export_one(exporter: BigQueryExporter, incident_id: str) -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        inc_repo = IncidentRepository(db)
        incident = inc_repo.get_by_incident_id(incident_id)
        if not incident:
            logger.error("Incident %s not found", incident_id)
            sys.exit(1)

        rpt_repo = ReportRepository(db)
        act_repo = ActionItemRepository(db)
        reports = rpt_repo.list_for_incident(incident.id)

        if not reports:
            logger.warning("No reports found for incident %s", incident_id)
            return

        for report in reports:
            ok = exporter.export_report(report, incident)
            if ok:
                action_items = act_repo.get_for_incident(incident.id)
                report_items = [a for a in action_items if str(a.report_id) == str(report.id)]
                exporter.export_action_items(report_items, incident)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Export incident reports to BigQuery")
    parser.add_argument("--incident-id", help="Export only this incident's reports")
    parser.add_argument(
        "--print-ddl", action="store_true", help="Print BigQuery table DDL and exit"
    )
    args = parser.parse_args()

    if args.print_ddl:
        print(BigQueryExporter.get_schema_ddl())
        return

    if not settings.bigquery_project_id:
        logger.error(
            "BIGQUERY_PROJECT_ID is not set. Set it in .env or as an environment variable."
        )
        sys.exit(1)

    try:
        exporter = BigQueryExporter()
    except Exception as e:
        logger.error("Failed to initialise BigQuery client: %s", e)
        sys.exit(1)

    if args.incident_id:
        export_one(exporter, args.incident_id)
    else:
        export_all(exporter)


if __name__ == "__main__":
    main()
