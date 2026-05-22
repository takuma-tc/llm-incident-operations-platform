import logging

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.security import require_api_key
from app.db.repositories import (
    ActionItemRepository,
    IncidentRepository,
    LogEntryRepository,
    MaintenanceNoteRepository,
    MessageRepository,
)
from app.db.session import get_db
from app.schemas.incident import (
    CSVIngestionResult,
    IncidentCreate,
    IncidentListResponse,
    IncidentResponse,
    IncidentUpdate,
)
from app.schemas.log_entry import (
    LogEntryBatchCreate,
    LogEntryResponse,
    MaintenanceNoteBatchCreate,
    MaintenanceNoteResponse,
    MessageBatchCreate,
    MessageResponse,
)
from app.services.incident_ingestion import IncidentIngestionService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _get_incident_or_404(incident_id: str, db: Session):
    repo = IncidentRepository(db)
    incident = repo.get_by_incident_id(incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id!r} not found",
        )
    return incident


# ── Incident CRUD ─────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new incident",
)
def create_incident(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    service = IncidentIngestionService(db)
    incident, was_created = service.create_incident(payload)
    if not was_created:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Incident {payload.incident_id!r} already exists",
        )
    return incident


@router.get("", response_model=IncidentListResponse, summary="List incidents")
def list_incidents(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    repo = IncidentRepository(db)
    items = repo.list(skip=skip, limit=limit)
    total = repo.count()
    return IncidentListResponse(total=total, items=items)


@router.get("/{incident_id}", response_model=IncidentResponse, summary="Get incident details")
def get_incident(
    incident_id: str,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    return _get_incident_or_404(incident_id, db)


@router.patch(
    "/{incident_id}", response_model=IncidentResponse, summary="Partially update an incident"
)
def update_incident(
    incident_id: str,
    payload: IncidentUpdate,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    incident = _get_incident_or_404(incident_id, db)
    repo = IncidentRepository(db)
    return repo.update(incident, payload.model_dump(exclude_none=True))


# ── CSV bulk ingestion ────────────────────────────────────────────────────────


@router.post(
    "/import/csv",
    response_model=CSVIngestionResult,
    summary="Bulk import incidents from CSV",
)
async def import_csv(
    file: UploadFile = File(..., description="CSV with incident records"),
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    if not file.filename or not file.filename.endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted",
        )
    content = await file.read()
    try:
        csv_text = content.decode("utf-8")
    except UnicodeDecodeError:
        csv_text = content.decode("latin-1")

    service = IncidentIngestionService(db)
    return service.ingest_csv(csv_text)


# ── Evidence ingestion ────────────────────────────────────────────────────────


@router.post(
    "/{incident_id}/logs",
    response_model=list[LogEntryResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest application log entries",
)
def add_logs(
    incident_id: str,
    payload: LogEntryBatchCreate,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    incident = _get_incident_or_404(incident_id, db)
    repo = LogEntryRepository(db)
    entries = repo.create_bulk(
        [
            {
                "incident_id": str(incident.id),
                **e.model_dump(),
            }
            for e in payload.entries
        ]
    )
    return entries


@router.post(
    "/{incident_id}/messages",
    response_model=list[MessageResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest Slack / collaboration messages",
)
def add_messages(
    incident_id: str,
    payload: MessageBatchCreate,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    incident = _get_incident_or_404(incident_id, db)
    repo = MessageRepository(db)
    messages = repo.create_bulk(
        [
            {
                "incident_id": str(incident.id),
                **m.model_dump(),
            }
            for m in payload.messages
        ]
    )
    return messages


@router.post(
    "/{incident_id}/maintenance-notes",
    response_model=list[MaintenanceNoteResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest maintenance / change notes",
)
def add_maintenance_notes(
    incident_id: str,
    payload: MaintenanceNoteBatchCreate,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    incident = _get_incident_or_404(incident_id, db)
    repo = MaintenanceNoteRepository(db)
    notes = repo.create_bulk(
        [
            {
                "incident_id": str(incident.id),
                **n.model_dump(),
            }
            for n in payload.notes
        ]
    )
    return notes


# ── Action items ──────────────────────────────────────────────────────────────


@router.get(
    "/{incident_id}/action-items",
    summary="List action items for an incident",
)
def get_action_items(
    incident_id: str,
    db: Session = Depends(get_db),
    _key: str = Depends(require_api_key),
):
    incident = _get_incident_or_404(incident_id, db)
    repo = ActionItemRepository(db)
    return repo.get_for_incident(incident.id)
