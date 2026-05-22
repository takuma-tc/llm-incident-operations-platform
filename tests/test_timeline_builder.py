"""Tests for the timeline builder: ordering, classification, and multi-source aggregation."""

from datetime import datetime

from app.db.models import (
    Incident,
    IncidentMessage,
    IncidentStatus,
    LogEntry,
    MaintenanceNote,
    SeverityLevel,
    TimelineEventType,
)
from app.services.timeline_builder import TimelineBuilder


def _make_incident(start="2024-11-15T02:00:00Z", end="2024-11-15T05:00:00Z") -> Incident:
    inc = Incident()
    inc.id = "test-incident-001"
    inc.incident_id = "INC-TL-001"
    inc.title = "Test incident"
    inc.affected_service = "Test Service"
    inc.started_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
    inc.resolved_at = datetime.fromisoformat(end.replace("Z", "+00:00")) if end else None
    inc.status = IncidentStatus.RESOLVED
    inc.severity = SeverityLevel.SEV2
    return inc


def _make_log(ts: str, message: str, level="ERROR", service=None) -> LogEntry:
    e = LogEntry()
    e.id = f"log-{ts}"
    e.timestamp = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    e.level = level
    e.message = message
    e.service = service
    e.host = "host-01"
    return e


def _make_message(ts: str, message: str, sender="engineer") -> IncidentMessage:
    m = IncidentMessage()
    m.id = f"msg-{ts}"
    m.timestamp = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    m.sender = sender
    m.channel = "incidents"
    m.message = message
    m.platform = "slack"
    return m


def _make_note(ts: str, content: str, author="engineer") -> MaintenanceNote:
    n = MaintenanceNote()
    n.id = f"note-{ts}"
    n.timestamp = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    n.author = author
    n.content = content
    n.category = "observation"
    return n


class TestTimelineOrdering:
    def test_events_sorted_chronologically(self):
        builder = TimelineBuilder()
        incident = _make_incident()

        logs = [
            _make_log("2024-11-15T04:00:00Z", "Service restored"),
            _make_log("2024-11-15T02:30:00Z", "High error rate detected"),
        ]
        messages = [
            _make_message("2024-11-15T03:00:00Z", "Rolling back deployment"),
        ]

        events = builder.build(incident, logs, messages, [])
        timestamps = [e.timestamp for e in events]
        assert timestamps == sorted(timestamps)

    def test_mixed_sources_sorted_together(self):
        builder = TimelineBuilder()
        incident = _make_incident()

        logs = [_make_log("2024-11-15T02:10:00Z", "SCADA heartbeat timeout")]
        messages = [_make_message("2024-11-15T02:05:00Z", "Alert firing: SCADA failure")]
        notes = [_make_note("2024-11-15T02:15:00Z", "On-call engineer paged")]

        events = builder.build(incident, logs, messages, notes)
        assert len(events) == 3
        assert events[0].source == "message"  # earliest
        assert events[1].source == "log_entry"
        assert events[2].source == "maintenance_note"

    def test_empty_sources_returns_empty_list(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        events = builder.build(incident, [], [], [])
        assert events == []


class TestTimelineClassification:
    def test_detection_classified_from_alert_keywords(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        logs = [
            _make_log("2024-11-15T02:00:10Z", "ALERT FIRING: HeartbeatLost - threshold exceeded")
        ]
        events = builder.build(incident, logs, [], [])
        assert events[0].event_type == TimelineEventType.DETECTION

    def test_escalation_classified_from_paged_keyword(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        msgs = [
            _make_message("2024-11-15T02:05:00Z", "Paged on-call engineer and incident commander")
        ]
        events = builder.build(incident, [], msgs, [])
        assert events[0].event_type == TimelineEventType.ESCALATION

    def test_investigation_classified_from_root_cause_keyword(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        msgs = [
            _make_message(
                "2024-11-15T02:20:00Z", "Investigating root cause — checking Grafana dashboards"
            )
        ]
        events = builder.build(incident, [], msgs, [])
        assert events[0].event_type == TimelineEventType.INVESTIGATION

    def test_mitigation_classified_from_rollback_keyword(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        msgs = [
            _make_message(
                "2024-11-15T03:30:00Z", "Rolling back to previous version — mitigation applied"
            )
        ]
        events = builder.build(incident, [], msgs, [])
        assert events[0].event_type == TimelineEventType.MITIGATION

    def test_resolution_classified_from_resolved_keyword(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        msgs = [
            _make_message("2024-11-15T04:50:00Z", "RESOLVED. Service fully restored and stable.")
        ]
        events = builder.build(incident, [], msgs, [])
        assert events[0].event_type == TimelineEventType.RESOLUTION

    def test_follow_up_classified_from_action_item_keyword(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        notes = [
            _make_note(
                "2024-11-15T05:00:00Z",
                "Action items: (1) update runbook, (2) create Jira follow-up ticket",
            )
        ]
        events = builder.build(incident, [], [], notes)
        assert events[0].event_type == TimelineEventType.FOLLOW_UP

    def test_temporal_fallback_for_unknown_content(self):
        """Events without keywords get classified by temporal position."""
        builder = TimelineBuilder()
        incident = _make_incident()
        # Event very early in incident window -> should be DETECTION
        logs = [_make_log("2024-11-15T02:01:00Z", "xyzzy qwerty unknown content")]
        events = builder.build(incident, logs, [], [])
        # Temporal position ~1.7% through the window -> DETECTION
        assert events[0].event_type == TimelineEventType.DETECTION

    def test_confidence_higher_with_multiple_pattern_matches(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        # Multiple mitigation keywords in same message
        msgs = [
            _make_message(
                "2024-11-15T03:00:00Z",
                "Rolling back and restarting the service; workaround applied, mitigation in progress",
            )
        ]
        events = builder.build(incident, [], msgs, [])
        assert events[0].confidence > 0.5


class TestTimelineSerialization:
    def test_to_serializable_contains_required_keys(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        logs = [_make_log("2024-11-15T02:10:00Z", "ALERT: heartbeat failure", service="scada")]
        events = builder.build(incident, logs, [], [])
        serialized = builder.to_serializable(events)

        assert len(serialized) == 1
        item = serialized[0]
        assert "timestamp" in item
        assert "event_type" in item
        assert "source" in item
        assert "content" in item
        assert "confidence" in item

    def test_actor_set_from_service_field(self):
        builder = TimelineBuilder()
        incident = _make_incident()
        logs = [_make_log("2024-11-15T02:10:00Z", "Error", service="scada-polling-service")]
        events = builder.build(incident, logs, [], [])
        assert events[0].actor == "scada-polling-service"
