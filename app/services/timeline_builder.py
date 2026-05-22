"""Timeline builder: aggregates events from all evidence sources into a
single chronologically ordered timeline with classified event types.

Sources:
  - LogEntry records (application / infrastructure logs)
  - IncidentMessage records (Slack, Teams, etc.)
  - MaintenanceNote records (change records, runbook notes)

Classification uses keyword scoring against pre-defined patterns.  When no
keywords match, temporal position within the incident window is used as a
fallback signal.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

from app.db.models import (
    Incident,
    IncidentMessage,
    LogEntry,
    MaintenanceNote,
    TimelineEventType,
)

# ── Classification patterns ───────────────────────────────────────────────────

_PATTERNS: dict[TimelineEventType, list[str]] = {
    TimelineEventType.DETECTION: [
        r"\b(alert|alarm|firing|triggered|detected|monitoring|threshold\s+exceeded)\b",
        r"\b(pagerduty|opsgenie|prometheus|alertmanager|datadog|grafana\s+alert)\b",
        r"\b(first\s+report|initial\s+report|reported\s+by|customer\s+report|user\s+complaint)\b",
        r"\b(heartbeat\s+(lost|missing)|health\s+check\s+failed)\b",
        r"\b(no\s+heartbeat|connection\s+timeout|not\s+responding)\b",
    ],
    TimelineEventType.ESCALATION: [
        r"\b(escalat|paged|on[-\s]?call|incident\s+commander|ic\s+assigned)\b",
        r"\b(bridge|war\s+room|incident\s+channel|all\s+hands|calling\s+in)\b",
        r"\b(severity\s+(upgrade|escalation)|bumping\s+to\s+sev)\b",
        r"\b(notif(ied|ying)|waking\s+up|looping\s+in)\b",
    ],
    TimelineEventType.INVESTIGATION: [
        r"\b(investigat|diagnos|analyz|check(ing)?|examining|reviewing|looking\s+at)\b",
        r"\b(root\s+cause|hypothesis|suspect|could\s+be|might\s+be|seems\s+like)\b",
        r"\b(logs?|traces?|metrics?|dashboard|grafana|kibana|splunk|cloudwatch)\b",
        r"\b(ssh(ing)?|kubectl|exec|querying|running\s+query)\b",
        r"\b(high\s+cpu|memory\s+(leak|spike)|disk\s+full|connection\s+pool)\b",
    ],
    TimelineEventType.MITIGATION: [
        r"\b(rollback|revert(ing)?|restart(ing)?|redeploy(ing)?|failover|switching)\b",
        r"\b(applying|applied|deploying|disabling|enabling|scaling)\b",
        r"\b(mitigat|workaround|temporary\s+fix|hotfix|patch)\b",
        r"\b(traffic\s+rerouted?|circuit\s+breaker|rate\s+limit|load\s+shed)\b",
        r"\b(flushing\s+cache|clearing\s+queue|restarted\s+service)\b",
    ],
    TimelineEventType.RESOLUTION: [
        r"\b(resolved|fixed|restored|recovered|back\s+to\s+normal|stable)\b",
        r"\b(incident\s+(closed|resolved)|marking\s+resolved|all\s+clear)\b",
        r"\b(service\s+restored|fully\s+operational|error\s+rate\s+normal)\b",
        r"\b(postmortem|post[-\s]mortem|retrospective|blameless)\b",
    ],
    TimelineEventType.FOLLOW_UP: [
        r"\b(action\s+item|todo|follow[-\s]?up|ticket|jira|linear|github\s+issue)\b",
        r"\b(preventive|prevent\s+future|avoid\s+next\s+time|lessons?\s+learned)\b",
        r"\b(improve|runbook|documentation|training|playbook\s+update)\b",
        r"\b(retrospective\s+meeting|review\s+session|post[-\s]mortem\s+meeting)\b",
    ],
}

# Pre-compile all patterns once at import time
_COMPILED: dict[TimelineEventType, list[re.Pattern]] = {
    etype: [re.compile(p, re.IGNORECASE) for p in patterns] for etype, patterns in _PATTERNS.items()
}


@dataclass
class TimelineEvent:
    timestamp: datetime
    event_type: TimelineEventType
    source: str  # "log_entry" | "message" | "maintenance_note"
    actor: str | None
    content: str
    source_id: str  # UUID of the originating record
    confidence: float = 1.0
    extra: dict = field(default_factory=dict)


def _classify(
    content: str,
    timestamp: datetime,
    started_at: datetime,
    resolved_at: datetime | None,
) -> tuple[TimelineEventType, float]:
    scores: dict[TimelineEventType, float] = {et: 0.0 for et in TimelineEventType}

    for etype, patterns in _COMPILED.items():
        for pattern in patterns:
            if pattern.search(content):
                scores[etype] += 1.0

    best_type = max(scores, key=lambda k: scores[k])
    best_score = scores[best_type]

    if best_score > 0:
        # Confidence scales with number of pattern hits, capped at 1.0
        return best_type, min(best_score / 3.0, 1.0)

    # Temporal fallback: use position within incident window
    if resolved_at and resolved_at > started_at:
        total = (resolved_at - started_at).total_seconds()
        elapsed = max((timestamp - started_at).total_seconds(), 0)
        position = elapsed / total
        if position <= 0.10:
            return TimelineEventType.DETECTION, 0.30
        elif position <= 0.30:
            return TimelineEventType.ESCALATION, 0.25
        elif position <= 0.65:
            return TimelineEventType.INVESTIGATION, 0.25
        elif position <= 0.85:
            return TimelineEventType.MITIGATION, 0.25
        else:
            return TimelineEventType.RESOLUTION, 0.25

    return TimelineEventType.INVESTIGATION, 0.20


class TimelineBuilder:
    """Aggregate all evidence and return a sorted, classified timeline."""

    def build(
        self,
        incident: Incident,
        log_entries: list[LogEntry],
        messages: list[IncidentMessage],
        maintenance_notes: list[MaintenanceNote],
    ) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []

        for entry in log_entries:
            etype, conf = _classify(
                entry.message, entry.timestamp, incident.started_at, incident.resolved_at
            )
            actor = entry.service or entry.host
            events.append(
                TimelineEvent(
                    timestamp=entry.timestamp,
                    event_type=etype,
                    source="log_entry",
                    actor=actor,
                    content=f"[{entry.level}] {entry.message}",
                    source_id=str(entry.id),
                    confidence=conf,
                    extra={"level": entry.level, "service": entry.service, "host": entry.host},
                )
            )

        for msg in messages:
            etype, conf = _classify(
                msg.message, msg.timestamp, incident.started_at, incident.resolved_at
            )
            events.append(
                TimelineEvent(
                    timestamp=msg.timestamp,
                    event_type=etype,
                    source="message",
                    actor=msg.sender,
                    content=msg.message,
                    source_id=str(msg.id),
                    confidence=conf,
                    extra={"channel": msg.channel, "platform": msg.platform},
                )
            )

        for note in maintenance_notes:
            etype, conf = _classify(
                note.content, note.timestamp, incident.started_at, incident.resolved_at
            )
            events.append(
                TimelineEvent(
                    timestamp=note.timestamp,
                    event_type=etype,
                    source="maintenance_note",
                    actor=note.author,
                    content=note.content,
                    source_id=str(note.id),
                    confidence=conf,
                    extra={"category": note.category},
                )
            )

        events.sort(key=lambda e: e.timestamp)
        return events

    def to_serializable(self, events: list[TimelineEvent]) -> list[dict]:
        return [
            {
                "timestamp": e.timestamp.isoformat(),
                "event_type": e.event_type.value,
                "source": e.source,
                "actor": e.actor,
                "content": e.content,
                "confidence": round(e.confidence, 2),
                "extra": e.extra,
            }
            for e in events
        ]
