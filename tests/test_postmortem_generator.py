"""Tests for postmortem report generation using the mock LLM client."""

from datetime import UTC, datetime

from app.db.models import IncidentStatus
from app.schemas.incident import IncidentCreate
from app.services.incident_ingestion import IncidentIngestionService
from app.services.llm_client import MockLLMClient
from app.services.postmortem_generator import PostmortemGeneratorService

_REQUIRED_REPORT_KEYS = {
    "executive_summary",
    "root_cause_candidates",
    "what_went_well",
    "what_went_wrong",
    "corrective_actions",
    "preventive_actions",
    "open_questions",
    "severity",
    "severity_rationale",
    "timeline",
    "evidence_counts",
}


def _create_test_incident(db, incident_id="INC-PM-001", title=None, severity=None):
    service = IncidentIngestionService(db)
    payload = IncidentCreate(
        incident_id=incident_id,
        title=title or "SCADA complete failure on North Sea substation cluster",
        affected_service="Grid Management System",
        affected_region="Northern Europe",
        severity=severity,
        started_at=datetime(2024, 11, 15, 2, 14, tzinfo=UTC),
        resolved_at=datetime(2024, 11, 15, 4, 47, tzinfo=UTC),
        status=IncidentStatus.RESOLVED,
        customer_impact="Power monitoring interrupted for 12,000 customers",
    )
    incident, _ = service.create_incident(payload)
    return incident


class TestPostmortemGeneration:
    def test_report_has_all_required_sections(self, db):
        incident = _create_test_incident(db)
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        report = result["report"]
        content = report.content
        missing = _REQUIRED_REPORT_KEYS - set(content.keys())
        assert not missing, f"Report missing keys: {missing}"

    def test_report_executive_summary_is_non_empty_string(self, db):
        incident = _create_test_incident(db, "INC-PM-002")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        summary = result["report"].content.get("executive_summary", "")
        assert isinstance(summary, str)
        assert len(summary) > 50

    def test_report_root_cause_candidates_is_list(self, db):
        incident = _create_test_incident(db, "INC-PM-003")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        candidates = result["report"].content.get("root_cause_candidates", [])
        assert isinstance(candidates, list)
        assert len(candidates) >= 1

    def test_report_corrective_actions_have_required_fields(self, db):
        incident = _create_test_incident(db, "INC-PM-004")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        actions = result["report"].content.get("corrective_actions", [])
        assert len(actions) >= 1
        for action in actions:
            assert "description" in action

    def test_action_items_persisted_to_db(self, db):
        incident = _create_test_incident(db, "INC-PM-005")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        assert result["action_items_created"] > 0

    def test_mttr_computed_correctly(self, db):
        incident = _create_test_incident(db, "INC-PM-006")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        # 2:14 -> 4:47 = 153 minutes
        mttr = result["report"].content.get("mttr_minutes")
        assert mttr == 153

    def test_severity_auto_classified_when_missing(self, db):
        incident = _create_test_incident(db, "INC-PM-007", severity=None)
        # Ensure no severity is set
        incident.severity = None

        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        severity = result["report"].content.get("severity")
        assert severity is not None
        assert severity in ("SEV1", "SEV2", "SEV3", "SEV4")

    def test_model_used_is_mock(self, db):
        incident = _create_test_incident(db, "INC-PM-008")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        assert "mock" in result["report"].model_used

    def test_timeline_empty_when_no_evidence(self, db):
        incident = _create_test_incident(db, "INC-PM-009")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        timeline = result["report"].content.get("timeline", [])
        assert isinstance(timeline, list)
        assert len(timeline) == 0  # No logs/messages/notes added

    def test_generation_duration_recorded(self, db):
        incident = _create_test_incident(db, "INC-PM-010")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        assert result["report"].generation_duration_ms is not None
        assert result["report"].generation_duration_ms >= 0

    def test_evidence_counts_in_report(self, db):
        incident = _create_test_incident(db, "INC-PM-011")
        generator = PostmortemGeneratorService(db, llm_client=MockLLMClient())
        result = generator.generate(incident)

        counts = result["report"].content.get("evidence_counts", {})
        assert "log_entries" in counts
        assert "messages" in counts
        assert "maintenance_notes" in counts
        assert "timeline_events" in counts


class TestMockLLMDomainDetection:
    def test_energy_domain_detected(self):
        client = MockLLMClient()
        result = client.complete(
            system_prompt="",
            user_prompt="Service: Grid Management System\nTitle: SCADA failure on substation",
        )
        # Energy domain mock includes SCADA-related content
        summary = result.get("executive_summary", "").lower()
        assert any(term in summary for term in ["scada", "grid", "telemetry", "substation"])

    def test_logistics_domain_detected(self):
        client = MockLLMClient()
        result = client.complete(
            system_prompt="",
            user_prompt="Service: Fleet Management Platform\nTitle: Fleet tracking degraded",
        )
        summary = result.get("executive_summary", "").lower()
        assert any(
            term in summary for term in ["fleet", "tracking", "vehicle", "dispatch", "delivery"]
        )

    def test_mock_always_returns_required_keys(self):
        client = MockLLMClient()
        for domain_hint in [
            "grid energy scada",
            "fleet logistics delivery",
            "payment billing invoice",
            "api service",
        ]:
            result = client.complete(system_prompt="", user_prompt=domain_hint)
            for key in ("executive_summary", "root_cause_candidates", "corrective_actions"):
                assert key in result, f"Missing key {key!r} for domain hint {domain_hint!r}"
