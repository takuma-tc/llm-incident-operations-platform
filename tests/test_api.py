"""Integration tests for all API endpoints."""

from tests.conftest import API_KEY_HEADERS

# ── Health ────────────────────────────────────────────────────────────────────


def test_health_returns_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] in ("ok", "degraded")
    assert "timestamp" in data
    assert data["llm_mode"] == "mock"


def test_health_no_auth_required(client):
    """Health endpoint must be accessible without API key for load balancer probes."""
    resp = client.get("/health")
    assert resp.status_code == 200


# ── Incident lifecycle ────────────────────────────────────────────────────────


class TestIncidentAPI:
    def test_list_incidents_empty(self, client):
        resp = client.get("/incidents", headers=API_KEY_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data

    def test_create_and_retrieve_incident(self, client):
        payload = {
            "incident_id": "INC-API-E2E-001",
            "title": "Fleet tracking API degraded - EU West",
            "affected_service": "Fleet Management Platform",
            "affected_region": "EU-West",
            "started_at": "2024-11-18T09:32:00Z",
            "status": "investigating",
            "customer_impact": "250 vehicles without live tracking",
            "source_system": "Prometheus",
        }
        create_resp = client.post("/incidents", json=payload, headers=API_KEY_HEADERS)
        assert create_resp.status_code == 201
        created = create_resp.json()

        assert created["incident_id"] == "INC-API-E2E-001"
        assert created["affected_service"] == "Fleet Management Platform"
        assert created["severity"] is not None  # auto-classified

        # Retrieve by incident_id
        get_resp = client.get(f"/incidents/{created['incident_id']}", headers=API_KEY_HEADERS)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == created["id"]

    def test_get_nonexistent_incident_returns_404(self, client):
        resp = client.get("/incidents/INC-NOTEXIST", headers=API_KEY_HEADERS)
        assert resp.status_code == 404

    def test_list_incidents_pagination(self, client):
        # Create 3 incidents
        for i in range(1, 4):
            client.post(
                "/incidents",
                json={
                    "incident_id": f"INC-PAGE-{i:03d}",
                    "title": f"Paginated test incident {i}",
                    "affected_service": "Test Service",
                    "started_at": "2024-11-01T03:00:00Z",
                },
                headers=API_KEY_HEADERS,
            )

        resp = client.get("/incidents?skip=0&limit=2", headers=API_KEY_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) <= 2


# ── CSV import ───────────────────────────────────────────────────────────────


class TestCSVImport:
    def test_import_valid_csv(self, client):
        csv_content = (
            "incident_id,title,affected_service,started_at,severity,status\n"
            "INC-CSV-001,Fleet API outage,Fleet Management,2024-11-01T08:00:00Z,SEV2,investigating\n"
            "INC-CSV-002,Payment gateway down,Payment Service,2024-11-02T14:30:00Z,,open\n"
        )
        resp = client.post(
            "/incidents/import/csv",
            files={"file": ("incidents.csv", csv_content.encode(), "text/csv")},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["imported"] == 2
        assert data["skipped"] == 0
        assert data["errors"] == []

    def test_import_csv_skips_duplicates(self, client):
        csv_content = (
            "incident_id,title,affected_service,started_at\n"
            "INC-CSV-DUP,Duplicate test,Test Service,2024-11-01T00:00:00Z\n"
        )
        files = {"file": ("incidents.csv", csv_content.encode(), "text/csv")}
        client.post("/incidents/import/csv", files=files, headers=API_KEY_HEADERS)
        resp = client.post("/incidents/import/csv", files=files, headers=API_KEY_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["skipped"] == 1
        assert data["imported"] == 0

    def test_import_csv_rejects_non_csv(self, client):
        resp = client.post(
            "/incidents/import/csv",
            files={"file": ("data.json", b"{}", "application/json")},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 400

    def test_import_csv_missing_required_columns(self, client):
        csv_content = "id,name\n1,test\n"
        resp = client.post(
            "/incidents/import/csv",
            files={"file": ("bad.csv", csv_content.encode(), "text/csv")},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["imported"] == 0
        assert len(data["errors"]) > 0


# ── Incident update ───────────────────────────────────────────────────────────


class TestIncidentUpdate:
    def _create(self, client, incident_id="INC-PATCH-001"):
        client.post(
            "/incidents",
            json={
                "incident_id": incident_id,
                "title": "Original title",
                "affected_service": "Test Service",
                "started_at": "2024-11-01T00:00:00Z",
                "status": "open",
            },
            headers=API_KEY_HEADERS,
        )
        return incident_id

    def test_patch_status_and_impact(self, client):
        iid = self._create(client)
        resp = client.patch(
            f"/incidents/{iid}",
            json={"status": "investigating", "customer_impact": "100 users affected"},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "investigating"
        assert data["customer_impact"] == "100 users affected"
        assert data["title"] == "Original title"

    def test_patch_nonexistent_incident_returns_404(self, client):
        resp = client.patch(
            "/incidents/INC-GHOST-PATCH",
            json={"status": "resolved"},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 404


# ── Evidence ingestion ────────────────────────────────────────────────────────


class TestEvidenceIngestion:
    def _create_incident(self, client, incident_id="INC-EVID-001"):
        client.post(
            "/incidents",
            json={
                "incident_id": incident_id,
                "title": "SCADA failure test",
                "affected_service": "Grid Management System",
                "started_at": "2024-11-15T02:14:00Z",
            },
            headers=API_KEY_HEADERS,
        )
        return incident_id

    def test_add_log_entries(self, client):
        iid = self._create_incident(client, "INC-LOG-001")
        resp = client.post(
            f"/incidents/{iid}/logs",
            json={
                "entries": [
                    {
                        "timestamp": "2024-11-15T02:14:00Z",
                        "level": "ERROR",
                        "message": "SCADA heartbeat timeout",
                        "service": "scada-polling-service",
                    },
                    {
                        "timestamp": "2024-11-15T02:15:00Z",
                        "level": "CRITICAL",
                        "message": "SCADA connection lost",
                        "service": "scada-polling-service",
                    },
                ]
            },
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert len(data) == 2
        assert data[0]["level"] == "ERROR"

    def test_add_messages(self, client):
        iid = self._create_incident(client, "INC-MSG-001")
        resp = client.post(
            f"/incidents/{iid}/messages",
            json={
                "messages": [
                    {
                        "timestamp": "2024-11-15T02:17:00Z",
                        "sender": "lars.petersen",
                        "channel": "incidents-critical",
                        "message": "On-call here. Confirming SCADA failure. Escalating.",
                        "platform": "slack",
                    }
                ]
            },
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 201
        assert len(resp.json()) == 1

    def test_add_maintenance_notes(self, client):
        iid = self._create_incident(client, "INC-NOTE-001")
        resp = client.post(
            f"/incidents/{iid}/maintenance-notes",
            json={
                "notes": [
                    {
                        "timestamp": "2024-11-15T03:10:00Z",
                        "author": "lars.petersen",
                        "category": "observation",
                        "content": "Siemens RTU firmware bug identified as root cause candidate",
                    }
                ]
            },
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 201
        assert resp.json()[0]["author"] == "lars.petersen"

    def test_add_evidence_to_nonexistent_incident_returns_404(self, client):
        resp = client.post(
            "/incidents/INC-GHOST/logs",
            json={
                "entries": [{"timestamp": "2024-11-01T00:00:00Z", "level": "ERROR", "message": "x"}]
            },
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 404


# ── Report generation ─────────────────────────────────────────────────────────


class TestReportGeneration:
    def _setup_incident_with_evidence(self, client, incident_id="INC-RPT-001"):
        client.post(
            "/incidents",
            json={
                "incident_id": incident_id,
                "title": "SCADA complete failure on North Sea cluster",
                "affected_service": "Grid Management System",
                "affected_region": "Northern Europe",
                "started_at": "2024-11-15T02:14:00Z",
                "resolved_at": "2024-11-15T04:47:00Z",
                "status": "resolved",
                "customer_impact": "Power monitoring interrupted for 12,000 customers",
            },
            headers=API_KEY_HEADERS,
        )
        client.post(
            f"/incidents/{incident_id}/logs",
            json={
                "entries": [
                    {
                        "timestamp": "2024-11-15T02:14:00Z",
                        "level": "CRITICAL",
                        "message": "SCADA heartbeat lost",
                        "service": "scada-polling-service",
                    },
                    {
                        "timestamp": "2024-11-15T03:45:00Z",
                        "level": "INFO",
                        "message": "SCADA telemetry restored",
                        "service": "scada-polling-service",
                    },
                ]
            },
            headers=API_KEY_HEADERS,
        )
        client.post(
            f"/incidents/{incident_id}/messages",
            json={
                "messages": [
                    {
                        "timestamp": "2024-11-15T02:17:00Z",
                        "sender": "lars.petersen",
                        "channel": "incidents-critical",
                        "message": "On-call here. Escalating to grid ops team.",
                    },
                    {
                        "timestamp": "2024-11-15T04:47:00Z",
                        "sender": "maren.haugen",
                        "channel": "incidents-critical",
                        "message": "RESOLVED. Sub-07 stable for 60 minutes.",
                    },
                ]
            },
            headers=API_KEY_HEADERS,
        )
        return incident_id

    def test_generate_report_returns_201(self, client):
        iid = self._setup_incident_with_evidence(client)
        resp = client.post(
            f"/incidents/{iid}/generate-report",
            json={},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 201

    def test_generated_report_has_required_content(self, client):
        iid = self._setup_incident_with_evidence(client, "INC-RPT-002")
        resp = client.post(f"/incidents/{iid}/generate-report", json={}, headers=API_KEY_HEADERS)
        assert resp.status_code == 201
        data = resp.json()

        assert "content" in data
        assert "executive_summary" in data["content"]
        assert "root_cause_candidates" in data["content"]
        assert "timeline" in data["content"]
        assert data["llm_mode"] in ("mock", "real")

    def test_retrieve_report_by_id(self, client):
        iid = self._setup_incident_with_evidence(client, "INC-RPT-003")
        gen_resp = client.post(
            f"/incidents/{iid}/generate-report", json={}, headers=API_KEY_HEADERS
        )
        report_id = gen_resp.json()["id"]

        get_resp = client.get(f"/reports/{report_id}", headers=API_KEY_HEADERS)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == report_id

    def test_get_nonexistent_report_returns_404(self, client):
        resp = client.get("/reports/00000000-0000-0000-0000-000000000000", headers=API_KEY_HEADERS)
        assert resp.status_code == 404

    def test_generate_report_for_nonexistent_incident_returns_404(self, client):
        resp = client.post(
            "/incidents/INC-GHOST-RPT/generate-report",
            json={},
            headers=API_KEY_HEADERS,
        )
        assert resp.status_code == 404

    def test_list_reports_for_incident(self, client):
        iid = self._setup_incident_with_evidence(client, "INC-RPT-004")
        # Generate two reports
        client.post(f"/incidents/{iid}/generate-report", json={}, headers=API_KEY_HEADERS)
        client.post(f"/incidents/{iid}/generate-report", json={}, headers=API_KEY_HEADERS)

        resp = client.get(f"/incidents/{iid}/reports", headers=API_KEY_HEADERS)
        assert resp.status_code == 200
        assert len(resp.json()) >= 2


# ── Authentication ────────────────────────────────────────────────────────────


class TestAuthentication:
    def test_missing_api_key_returns_401(self, client):
        resp = client.get("/incidents")
        assert resp.status_code == 401

    def test_wrong_api_key_returns_401(self, client):
        resp = client.get("/incidents", headers={"X-API-Key": "wrong-key"})
        assert resp.status_code == 401

    def test_valid_api_key_allowed(self, client):
        resp = client.get("/incidents", headers=API_KEY_HEADERS)
        assert resp.status_code == 200
