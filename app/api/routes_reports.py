import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import require_api_key
from app.db.repositories import IncidentRepository, ReportRepository
from app.db.session import get_db
from app.schemas.report import GeneratedReportResponse, ReportGenerationRequest
from app.services.postmortem_generator import PostmortemGeneratorService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["reports"])


@router.post(
    "/incidents/{incident_id}/generate-report",
    response_model=GeneratedReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a postmortem report for an incident",
    description=(
        "Assembles all available evidence (logs, messages, maintenance notes), "
        "builds a timeline, classifies severity if not already set, then calls "
        "the configured LLM to generate a structured postmortem. "
        "Action items are extracted and persisted automatically."
    ),
)
def generate_report(
    incident_id: str,
    request: ReportGenerationRequest | None = None,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    inc_repo = IncidentRepository(db)
    incident = inc_repo.get_by_incident_id(incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id!r} not found",
        )

    generator = PostmortemGeneratorService(db)
    try:
        result = generator.generate(incident)
    except Exception as exc:
        logger.exception("Report generation failed for %s", incident_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Report generation failed: {exc}",
        ) from exc

    return result["report"]


@router.get(
    "/reports/{report_id}",
    response_model=GeneratedReportResponse,
    summary="Retrieve a generated report by ID",
)
def get_report(
    report_id: str,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    repo = ReportRepository(db)
    report = repo.get_by_pk(report_id)
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report {report_id!r} not found",
        )
    return report


@router.get(
    "/incidents/{incident_id}/reports",
    response_model=list[GeneratedReportResponse],
    summary="List all reports for an incident",
)
def list_reports_for_incident(
    incident_id: str,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    inc_repo = IncidentRepository(db)
    incident = inc_repo.get_by_incident_id(incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id!r} not found",
        )

    repo = ReportRepository(db)
    return repo.list_for_incident(incident.id)
