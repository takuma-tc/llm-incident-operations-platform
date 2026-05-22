"""Tests for incident ingestion: CSV parsing and single-record creation."""

import textwrap
from datetime import UTC, datetime

from app.db.models import SeverityLevel
from app.schemas.incident import IncidentCreate
from app.services.incident_ingestion import IncidentIngestionService
from tests.conftest import API_KEY_HEADERS

# ── CSV ingestion ─────────────────────────────────────────────────────────────

VALID_CSV = textwrap.dedent("""\
    incident_id,title,affected_service,affected_region,severity,started_at,resolved_at,status,customer_impact,source_system
    INC-T-001,SCADA heartbeat failure - test substation,Grid Management System,Northern Europe,SEV1,2024-11-15 02:14:00,2024-11-15 04:47:00,resolved,"Power monitoring interrupted for 12000 customers",PagerDuty
    INC-T-002,Fleet API degradation - EU West,Fleet Management Platform,EU-West,SEV2,2024-11-18 09:32:00,2024-11-18 11:15:00,resolved,"250 vehicles without live tracking",Prometheus
""")

DUPLICATE_CSV = textwrap.dedent("""\
    incident_id,title,affected_service,started_at
    INC-T-001,Duplicate entry,Some Service,2024-11-15 02:14:00
""")

MISSING_COLUMNS_CSV = textwrap.dedent("""\
    title,affected_service
    Some incident,Some service
""")

INVALID_DATE_CSV = textwrap.dedent("""\
    incident_id,title,affected_service,started_at
    INC-T-BAD,Bad date incident,Service,not-a-date
""")


def test_csv_ingestion_valid(db):
    service = IncidentIngestionService(db)
    result = service.ingest_csv(VALID_CSV)

    assert result.imported == 2
    assert result.skipped == 0
    assert result.errors == []


def test_csv_ingestion_skips_duplicates(db):
    service = IncidentIngestionService(db)
    # First import
    r1 = service.ingest_csv(VALID_CSV)
    assert r1.imported == 2

    # Re-import same CSV — should skip both
    r2 = service.ingest_csv(VALID_CSV)
    assert r2.imported == 0
    assert r2.skipped == 2


def test_csv_ingestion_missing_required_columns(db):
    service = IncidentIngestionService(db)
    result = service.ingest_csv(MISSING_COLUMNS_CSV)

    assert result.imported == 0
    assert len(result.errors) > 0
    assert "missing required columns" in result.errors[0].lower()


def test_csv_ingestion_invalid_date(db):
    service = IncidentIngestionService(db)
    result = service.ingest_csv(INVALID_DATE_CSV)

    assert result.imported == 0
    assert len(result.errors) == 1
    assert "Row 2" in result.errors[0]


def test_csv_ingestion_empty(db):
    service = IncidentIngestionService(db)
    result = service.ingest_csv("")
    assert result.imported == 0
    assert len(result.errors) > 0


# ── Single incident creation ──────────────────────────────────────────────────


def test_create_incident_auto_classifies_severity(db):
    """Incident without severity should be auto-classified."""
    service = IncidentIngestionService(db)
    payload = IncidentCreate(
        incident_id="INC-AUTO-001",
        title="SCADA complete failure - all substations offline",
        affected_service="Grid Management System",
        started_at=datetime(2024, 11, 1, 3, 0, tzinfo=UTC),
    )
    incident, created = service.create_incident(payload)

    assert created is True
    assert incident.severity == SeverityLevel.SEV1


def test_create_incident_preserves_explicit_severity(db):
    service = IncidentIngestionService(db)
    payload = IncidentCreate(
        incident_id="INC-EXPLICIT-001",
        title="Minor queue backlog",
        affected_service="Billing Service",
        started_at=datetime(2024, 11, 1, 3, 0, tzinfo=UTC),
        severity=SeverityLevel.SEV4,
    )
    incident, created = service.create_incident(payload)

    assert incident.severity == SeverityLevel.SEV4


def test_create_incident_idempotent(db):
    service = IncidentIngestionService(db)
    payload = IncidentCreate(
        incident_id="INC-IDEM-001",
        title="Test incident",
        affected_service="Test Service",
        started_at=datetime(2024, 11, 1, 3, 0, tzinfo=UTC),
    )
    _, created1 = service.create_incident(payload)
    _, created2 = service.create_incident(payload)

    assert created1 is True
    assert created2 is False


# ── API integration ───────────────────────────────────────────────────────────


def test_api_create_incident(client):
    resp = client.post(
        "/incidents",
        json={
            "incident_id": "INC-API-001",
            "title": "Freight dispatch complete outage - EU Central",
            "affected_service": "Freight Dispatch Platform",
            "started_at": "2024-11-28T07:15:00Z",
            "status": "open",
        },
        headers=API_KEY_HEADERS,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["incident_id"] == "INC-API-001"
    assert data["severity"] is not None  # auto-classified


def test_api_create_duplicate_incident_returns_409(client):
    payload = {
        "incident_id": "INC-DUP-001",
        "title": "Some incident",
        "affected_service": "Some Service",
        "started_at": "2024-11-01T03:00:00Z",
    }
    client.post("/incidents", json=payload, headers=API_KEY_HEADERS)
    resp = client.post("/incidents", json=payload, headers=API_KEY_HEADERS)
    assert resp.status_code == 409


def test_api_create_incident_unauthorized(client):
    resp = client.post(
        "/incidents",
        json={
            "incident_id": "INC-AUTH-001",
            "title": "Test",
            "affected_service": "Test",
            "started_at": "2024-11-01T03:00:00Z",
        },
    )
    assert resp.status_code == 401
