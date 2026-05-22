"""Postmortem report generation service.

Orchestrates:
  1. Evidence assembly (logs, messages, notes, timeline)
  2. Severity classification
  3. MTTR and detection-gap computation
  4. LLM-assisted content generation
  5. Structured report persistence
  6. Action item extraction and persistence
"""

import logging
import time
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models import Incident, SeverityLevel
from app.db.repositories import (
    ActionItemRepository,
    LogEntryRepository,
    MaintenanceNoteRepository,
    MessageRepository,
    ReportRepository,
)
from app.prompts.postmortem_prompt import SYSTEM, build_user_prompt
from app.services.llm_client import BaseLLMClient, get_llm_client
from app.services.severity_classifier import SeverityClassifier
from app.services.timeline_builder import TimelineBuilder

logger = logging.getLogger(__name__)

_MAX_EVIDENCE_ITEMS = 20  # Cap evidence per source to keep prompts manageable


def _format_timeline(events: list[dict]) -> str:
    lines = []
    for e in events:
        ts = e["timestamp"][:19].replace("T", " ")
        lines.append(
            f"  [{ts}] [{e['event_type'].upper():14s}] ({e['source']}) {e['content'][:200]}"
        )
    return "\n".join(lines)


def _format_logs(log_entries) -> str:
    sample = log_entries[:_MAX_EVIDENCE_ITEMS]
    lines = []
    for e in sample:
        ts = e.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"  [{ts}] [{e.level:8s}] {e.service or 'unknown'}: {e.message[:200]}")
    return "\n".join(lines)


def _format_messages(messages) -> str:
    sample = messages[:_MAX_EVIDENCE_ITEMS]
    lines = []
    for m in sample:
        ts = m.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"  [{ts}] <{m.sender}> #{m.channel or '?'}: {m.message[:200]}")
    return "\n".join(lines)


def _format_notes(notes) -> str:
    lines = []
    for n in notes:
        ts = n.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"  [{ts}] [{n.category or 'note':10s}] {n.author}: {n.content[:200]}")
    return "\n".join(lines)


def _compute_mttr(incident: Incident) -> int | None:
    if incident.resolved_at and incident.started_at:
        return int((incident.resolved_at - incident.started_at).total_seconds() / 60)
    return None


def _compute_detection_gap(incident: Incident, timeline_events: list[dict]) -> int | None:
    """Minutes from incident start to first detection event."""
    for event in timeline_events:
        if event["event_type"] == "detection":
            try:
                det_ts = datetime.fromisoformat(event["timestamp"])
                if det_ts.tzinfo is None:
                    det_ts = det_ts.replace(tzinfo=UTC)
                started = incident.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=UTC)
                return max(0, int((det_ts - started).total_seconds() / 60))
            except Exception:
                pass
    return None


class PostmortemGeneratorService:
    def __init__(self, db: Session, llm_client: BaseLLMClient | None = None) -> None:
        self.db = db
        self._llm = llm_client or get_llm_client()
        self._classifier = SeverityClassifier()
        self._timeline_builder = TimelineBuilder()
        self._log_repo = LogEntryRepository(db)
        self._msg_repo = MessageRepository(db)
        self._note_repo = MaintenanceNoteRepository(db)
        self._report_repo = ReportRepository(db)
        self._action_repo = ActionItemRepository(db)

    def generate(self, incident: Incident) -> dict:
        t_start = time.monotonic()

        # ── Evidence assembly ─────────────────────────────────────────────────
        log_entries = self._log_repo.get_for_incident(incident.id)
        messages = self._msg_repo.get_for_incident(incident.id)
        notes = self._note_repo.get_for_incident(incident.id)

        timeline_events = self._timeline_builder.build(incident, log_entries, messages, notes)
        timeline_serialized = self._timeline_builder.to_serializable(timeline_events)

        # ── Severity ──────────────────────────────────────────────────────────
        if incident.severity is None:
            cls_result = self._classifier.classify(incident)
            severity = cls_result.severity
            severity_rationale = cls_result.rationale
        else:
            severity = incident.severity
            severity_rationale = "Severity provided explicitly at incident creation"

        # ── Metrics ───────────────────────────────────────────────────────────
        mttr = _compute_mttr(incident)
        detection_gap = _compute_detection_gap(incident, timeline_serialized)

        # ── Build LLM prompt ──────────────────────────────────────────────────
        user_prompt = build_user_prompt(
            incident_id=incident.incident_id,
            title=incident.title,
            service=incident.affected_service,
            region=incident.affected_region,
            severity=severity.value if isinstance(severity, SeverityLevel) else str(severity),
            started_at=incident.started_at.isoformat(),
            resolved_at=incident.resolved_at.isoformat() if incident.resolved_at else None,
            mttr_minutes=mttr,
            customer_impact=incident.customer_impact,
            timeline_text=_format_timeline(timeline_serialized),
            log_sample=_format_logs(log_entries),
            message_sample=_format_messages(messages),
            note_sample=_format_notes(notes),
            severity_rationale=severity_rationale,
        )

        logger.info(
            "Generating postmortem for %s via %s (events=%d logs=%d msgs=%d notes=%d)",
            incident.incident_id,
            self._llm.model_name,
            len(timeline_events),
            len(log_entries),
            len(messages),
            len(notes),
        )

        llm_output = self._llm.complete(system_prompt=SYSTEM, user_prompt=user_prompt)

        duration_ms = int((time.monotonic() - t_start) * 1000)

        # ── Assemble final structured report ──────────────────────────────────
        report_content = {
            **llm_output,
            "severity": severity.value if isinstance(severity, SeverityLevel) else str(severity),
            "severity_rationale": severity_rationale,
            "mttr_minutes": mttr,
            "detection_gap_minutes": detection_gap,
            "timeline": timeline_serialized,
            "evidence_counts": {
                "log_entries": len(log_entries),
                "messages": len(messages),
                "maintenance_notes": len(notes),
                "timeline_events": len(timeline_events),
            },
        }

        # ── Persist report ────────────────────────────────────────────────────
        report = self._report_repo.create(
            {
                "incident_id": str(incident.id),
                "report_type": "postmortem",
                "content": report_content,
                "model_used": self._llm.model_name,
                "llm_mode": "mock" if "mock" in self._llm.model_name else "real",
                "generation_duration_ms": duration_ms,
            }
        )

        # ── Persist action items ──────────────────────────────────────────────
        all_actions = [
            *llm_output.get("corrective_actions", []),
            *[{**a, "_preventive": True} for a in llm_output.get("preventive_actions", [])],
        ]
        action_rows = []
        for action in all_actions:
            if not isinstance(action, dict) or not action.get("description"):
                continue
            priority_raw = str(action.get("priority", "P2")).upper()
            if priority_raw not in ("P1", "P2", "P3", "P4"):
                priority_raw = "P2"
            action_rows.append(
                {
                    "incident_id": str(incident.id),
                    "report_id": str(report.id),
                    "description": action["description"],
                    "owner": action.get("owner") or None,
                    "priority": priority_raw,
                    "is_preventive": bool(action.get("_preventive", False)),
                }
            )
        if action_rows:
            self._action_repo.create_bulk(action_rows)

        logger.info(
            "Postmortem generated for %s in %dms (actions=%d)",
            incident.incident_id,
            duration_ms,
            len(action_rows),
        )
        return {"report": report, "action_items_created": len(action_rows)}
