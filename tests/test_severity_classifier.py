"""Tests for the rule-based severity classifier."""

from datetime import UTC, datetime

from app.db.models import Incident, IncidentStatus, SeverityLevel
from app.services.severity_classifier import SeverityClassifier


def _make_incident(
    title: str,
    service: str = "Test Service",
    customer_impact: str | None = None,
    duration_minutes: int | None = None,
) -> Incident:
    inc = Incident()
    inc.id = "test-id"
    inc.incident_id = "INC-TEST"
    inc.title = title
    inc.affected_service = service
    inc.customer_impact = customer_impact
    inc.started_at = datetime(2024, 11, 1, 2, 0, tzinfo=UTC)
    inc.status = IncidentStatus.OPEN
    if duration_minutes is not None:
        from datetime import timedelta

        inc.resolved_at = inc.started_at + timedelta(minutes=duration_minutes)
    else:
        inc.resolved_at = None
    return inc


class TestSEV1Classification:
    classifier = SeverityClassifier()

    def test_complete_outage_is_sev1(self):
        inc = _make_incident("Complete outage of payment processing")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1
        assert r.confidence >= 0.90

    def test_scada_failure_is_sev1(self):
        inc = _make_incident("SCADA failure detected on North Sea cluster")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1

    def test_grid_failure_is_sev1(self):
        inc = _make_incident("Grid failure - regional power distribution interrupted")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1

    def test_data_loss_is_sev1(self):
        inc = _make_incident("Data loss detected in production database")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1

    def test_all_customers_affected_is_sev1(self):
        inc = _make_incident(
            "API down", customer_impact="All customers affected by complete outage"
        )
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1

    def test_safety_critical_keyword_is_sev1(self):
        inc = _make_incident("Safety-critical control system unreachable")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1

    def test_payment_blocked_is_sev1(self):
        inc = _make_incident("Payment processing blocked - transactions failing")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1


class TestSEV4Classification:
    classifier = SeverityClassifier()

    def test_scheduled_maintenance_is_sev4(self):
        inc = _make_incident("Scheduled maintenance: database index rebuild")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV4

    def test_certificate_rotation_is_sev4(self):
        inc = _make_incident("TLS certificate rotation for CDN edge nodes")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV4

    def test_no_customer_impact_is_sev4(self):
        inc = _make_incident("Internal tool update", customer_impact="No customer impact expected")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV4

    def test_sev4_checked_before_sev2_sev3(self):
        """Scheduled maintenance should not be escalated to SEV2 by other keyword matches."""
        inc = _make_incident("Scheduled maintenance window - brief service restart")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV4


class TestSEV2Classification:
    classifier = SeverityClassifier()

    def test_partial_outage_is_sev2(self):
        inc = _make_incident("Partial outage affecting EU-West region")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2

    def test_degraded_service_is_sev2(self):
        inc = _make_incident("Degraded service performance on fleet tracking API")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2

    def test_elevated_error_rate_is_sev2(self):
        inc = _make_incident("High error rate on dispatch API - 42% failures")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2

    def test_fleet_tracking_down_is_sev2(self):
        inc = _make_incident("Fleet tracking API degraded — vehicles without live positions")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2

    def test_db_failover_is_sev2(self):
        inc = _make_incident("Primary database failover triggered on db-prod-03")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2


class TestSEV3Classification:
    classifier = SeverityClassifier()

    def test_internal_service_is_sev3(self):
        inc = _make_incident("Internal monitoring dashboard unresponsive")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3

    def test_queue_backlog_is_sev3(self):
        inc = _make_incident("Invoice processing queue backlog - 800 jobs delayed")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3

    def test_limited_customer_impact_is_sev3(self):
        inc = _make_incident(
            "API slowdown", customer_impact="Limited customer visibility into issue"
        )
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3

    def test_workaround_available_is_sev3(self):
        inc = _make_incident("Feature flag service down; workaround available via direct config")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3


class TestDurationFallback:
    classifier = SeverityClassifier()

    def test_long_duration_defaults_to_sev2(self):
        inc = _make_incident("Unknown service disruption xyz", duration_minutes=150)
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV2
        assert r.confidence <= 0.55

    def test_medium_duration_defaults_to_sev3(self):
        inc = _make_incident("Unknown service disruption xyz", duration_minutes=45)
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3
        assert r.confidence <= 0.45

    def test_no_keywords_no_duration_defaults_to_sev3(self):
        inc = _make_incident("Incident without any recognisable keywords xyzzy")
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV3
        assert r.confidence <= 0.30


class TestSEV1PriorityOverSEV4:
    classifier = SeverityClassifier()

    def test_safety_critical_beats_scheduled_maintenance(self):
        """SEV1 keywords should win even when SEV4 keywords are also present."""
        inc = _make_incident(
            "Scheduled maintenance safety-critical SCADA system - complete failure"
        )
        r = self.classifier.classify(inc)
        assert r.severity == SeverityLevel.SEV1
