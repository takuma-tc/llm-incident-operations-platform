"""Rule-based severity classifier for operational incidents.

Classification is deterministic and grounded in domain heuristics for energy
infrastructure and logistics operations.  The LLM is intentionally excluded
from this path — severity affects alerting pipelines and SLA obligations, so it
must be reproducible and auditable without API calls.

Priority ladder (highest wins):
  1. Safety-critical / regulatory / complete outage → SEV1
  2. Scheduled-maintenance / informational signals  → SEV4 (checked early to
     prevent false SEV1/2 matches on unrelated words)
  3. Degraded / partial / regional                  → SEV2
  4. Internal / minor / queue-backlog               → SEV3
  5. Duration fallback                              → SEV2 or SEV3
  6. Catch-all default                              → SEV3 (flagged for review)
"""

import re
from dataclasses import dataclass

from app.db.models import Incident, SeverityLevel


@dataclass
class ClassificationResult:
    severity: SeverityLevel
    confidence: float  # 0.0–1.0
    rationale: str
    matched_rule: str | None = None


# ── Pattern tables ────────────────────────────────────────────────────────────
# Each entry is (compiled_regex, human-readable rule name).

_SEV1 = [
    (re.compile(r"\b(complete|total|full)\s+(outage|failure|loss)\b", re.I), "complete outage"),
    (re.compile(r"\bscada\s+(failure|down|offline|unreachable|lost)\b", re.I), "SCADA failure"),
    (re.compile(r"\b(grid|power)\s+(failure|outage|blackout|collapse)\b", re.I), "grid failure"),
    (re.compile(r"\bsafety[- ]critical\b", re.I), "safety-critical system"),
    (
        re.compile(r"\ball\s+customers?\s+(affected|impacted|down)\b", re.I),
        "all customers affected",
    ),
    (re.compile(r"\bdata\s+loss\b", re.I), "data loss"),
    (re.compile(r"\bregulatory\b", re.I), "regulatory obligation triggered"),
    (re.compile(r"\bemergency\s+(shutdown|stop|halt|response)\b", re.I), "emergency condition"),
    (
        re.compile(r"\b(payment|billing)\b.{0,40}\b(blocked|failed|unavailable|down)\b", re.I),
        "payment blocked",
    ),
    (
        re.compile(
            r"\bproduction\s+(db|database|primary)\s+(down|failed|unavailable|unreachable)\b", re.I
        ),
        "prod DB failure",
    ),
    (
        re.compile(r"\bsubstation\s+\w+\s+(offline|down|unreachable|failed)\b", re.I),
        "substation offline",
    ),
    (re.compile(r"\b(zero|no)\s+(power|electricity)\s+(to|for|in)\b", re.I), "power loss to area"),
]

_SEV4 = [
    (
        re.compile(r"\b(scheduled|planned)\s+(maintenance|downtime|window)\b", re.I),
        "scheduled maintenance",
    ),
    (
        re.compile(r"\bcertificate\s+(rotation|renewal|expiry|expired)\b", re.I),
        "certificate rotation",
    ),
    (re.compile(r"\binformational\b", re.I), "informational event"),
    (
        re.compile(r"\bno\s+(customer|user|client)\s+(impact|visibility|effect)\b", re.I),
        "no customer impact",
    ),
    (re.compile(r"\bmaintenance\s+window\b", re.I), "maintenance window"),
    (re.compile(r"\bscheduled\s+restart\b", re.I), "scheduled restart"),
    (re.compile(r"\btest\s+(alert|notification|incident)\b", re.I), "test alert"),
]

_SEV2 = [
    (re.compile(r"\bpartial\s+(outage|failure|degradation)\b", re.I), "partial outage"),
    (
        re.compile(r"\bdegraded\s+(service|performance|availability|throughput)\b", re.I),
        "degraded service",
    ),
    (
        re.compile(
            r"\b(high|elevated|increased)\s+(error\s+rate|latency|response\s+time|p99)\b", re.I
        ),
        "elevated error rate",
    ),
    (
        re.compile(
            r"\b(regional|zone|az|availability\s+zone)\s+(outage|failure|issue|degradation)\b", re.I
        ),
        "regional issue",
    ),
    (
        re.compile(r"\bintermittent\s+(failure|errors?|connectivity|timeouts?)\b", re.I),
        "intermittent failures",
    ),
    (
        re.compile(r"\bfleet\s+tracking\b.{0,30}\b(down|unavailable|degraded|failing)\b", re.I),
        "fleet tracking impacted",
    ),
    (
        re.compile(r"\bsome\s+customers?\s+(affected|impacted|experiencing)\b", re.I),
        "some customers affected",
    ),
    (re.compile(r"\bsignificant\s+(customer\s+)?impact\b", re.I), "significant impact"),
    (re.compile(r"\bprimary\s+(db|database)\s+failover\b", re.I), "DB failover"),
    (re.compile(r"\breplication\s+(lag|delay|broken)\b", re.I), "replication lag"),
    (
        re.compile(
            r"\b~?\d{3,}\s+(customers?|users?|vehicles?|sites?)\s+(affected|impacted)\b", re.I
        ),
        "large user count affected",
    ),
]

_SEV3 = [
    (re.compile(r"\binternal\s+(service|system|tool|dashboard)\b", re.I), "internal system"),
    (
        re.compile(r"\blimited\s+(customer|user|client)\s+(impact|visibility)\b", re.I),
        "limited impact",
    ),
    (re.compile(r"\bworkaround\s+(available|in\s+place|applied)\b", re.I), "workaround available"),
    (re.compile(r"\bnon[- ]critical\b", re.I), "non-critical classification"),
    (re.compile(r"\b(queue|job)\s+(backlog|delay|buildup|backup)\b", re.I), "queue backlog"),
    (re.compile(r"\bminor\s+(degradation|issue|slowdown|disruption)\b", re.I), "minor degradation"),
    (
        re.compile(r"\bsmall\s+number\s+of\s+(customers?|users?)\b", re.I),
        "small user count affected",
    ),
    (
        re.compile(
            r"\b~?\d{1,2}\s+(customers?|users?|vehicles?|sites?)\s+(affected|impacted)\b", re.I
        ),
        "low user count affected",
    ),
]


class SeverityClassifier:
    """Classify incident severity using deterministic rule matching."""

    def classify(self, incident: Incident) -> ClassificationResult:
        corpus = " ".join(
            filter(
                None,
                [incident.title, incident.customer_impact, incident.affected_service],
            )
        )

        # Check SEV1 first — safety / complete outage always wins
        for pattern, rule in _SEV1:
            if pattern.search(corpus):
                return ClassificationResult(
                    severity=SeverityLevel.SEV1,
                    confidence=0.95,
                    rationale=f"Matched SEV1 rule: {rule}",
                    matched_rule=rule,
                )

        # Check SEV4 before SEV2/3 to avoid false escalation on maintenance events
        for pattern, rule in _SEV4:
            if pattern.search(corpus):
                return ClassificationResult(
                    severity=SeverityLevel.SEV4,
                    confidence=0.90,
                    rationale=f"Matched SEV4 rule: {rule}",
                    matched_rule=rule,
                )

        for pattern, rule in _SEV2:
            if pattern.search(corpus):
                return ClassificationResult(
                    severity=SeverityLevel.SEV2,
                    confidence=0.85,
                    rationale=f"Matched SEV2 rule: {rule}",
                    matched_rule=rule,
                )

        for pattern, rule in _SEV3:
            if pattern.search(corpus):
                return ClassificationResult(
                    severity=SeverityLevel.SEV3,
                    confidence=0.80,
                    rationale=f"Matched SEV3 rule: {rule}",
                    matched_rule=rule,
                )

        # Duration-based fallback when no keywords matched
        if incident.resolved_at and incident.started_at:
            duration_min = (incident.resolved_at - incident.started_at).total_seconds() / 60
            if duration_min > 120:
                return ClassificationResult(
                    severity=SeverityLevel.SEV2,
                    confidence=0.50,
                    rationale=f"Duration {duration_min:.0f} min suggests significant impact (no keywords matched)",
                )
            if duration_min > 30:
                return ClassificationResult(
                    severity=SeverityLevel.SEV3,
                    confidence=0.40,
                    rationale=f"Duration {duration_min:.0f} min, classifying as SEV3 (no keywords matched)",
                )

        return ClassificationResult(
            severity=SeverityLevel.SEV3,
            confidence=0.25,
            rationale="No classification pattern matched; defaulting to SEV3 — review required",
        )
