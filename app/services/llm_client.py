"""LLM client abstraction with real (OpenAI) and mock implementations.

The MockLLMClient returns deterministic, domain-realistic responses without
any API calls.  This allows the full platform to function — including report
generation — in local development and CI pipelines.

Switch between modes via the LLM_MODE environment variable:
  LLM_MODE=mock   → MockLLMClient (default, no API key required)
  LLM_MODE=real   → RealOpenAIClient (requires OPENAI_API_KEY)
"""

import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


class BaseLLMClient(ABC):
    @abstractmethod
    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: str = "json",
    ) -> dict[str, Any]:
        """Return a parsed JSON dict from the model output."""
        ...

    @property
    @abstractmethod
    def model_name(self) -> str: ...


# ── Real OpenAI client ────────────────────────────────────────────────────────


class RealOpenAIClient(BaseLLMClient):
    """Thin wrapper around the OpenAI Python SDK with structured output."""

    def __init__(self) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("openai package is required for real LLM mode") from exc

        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY must be set when LLM_MODE=real")

        self._client = OpenAI(api_key=settings.openai_api_key)
        self._model = settings.openai_model
        self._max_tokens = settings.openai_max_tokens

    @property
    def model_name(self) -> str:
        return self._model

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: str = "json",
    ) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "temperature": 0.2,  # Low temperature for factual operational reports
        }
        if response_format == "json":
            kwargs["response_format"] = {"type": "json_object"}

        response = self._client.chat.completions.create(**kwargs)
        content = response.choices[0].message.content or "{}"
        logger.debug("OpenAI response received (%d chars)", len(content))

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            logger.warning("OpenAI returned non-JSON content; wrapping in raw field")
            return {"raw": content}


# ── Mock client ───────────────────────────────────────────────────────────────


def _detect_domain(title: str, service: str) -> str:
    corpus = f"{title} {service}".lower()
    if any(k in corpus for k in ["grid", "power", "scada", "substation", "energy", "kwh", "mw"]):
        return "energy"
    if any(
        k in corpus for k in ["fleet", "logistics", "delivery", "dispatch", "tracking", "freight"]
    ):
        return "logistics"
    if any(k in corpus for k in ["payment", "billing", "invoice", "transaction", "stripe"]):
        return "payment"
    return "saas"


_MOCK_SUMMARIES: dict[str, str] = {
    "energy": (
        "A SCADA communication failure disrupted telemetry for grid substations in the affected region. "
        "Automated protection relays operated correctly, but real-time monitoring and remote control "
        "capability was unavailable for the outage window. Grid operations teams switched to manual "
        "procedures. Power delivery remained uninterrupted to end-consumers, but operational visibility "
        "was severely degraded."
    ),
    "logistics": (
        "The fleet management API became unavailable, causing live tracking data to stop updating for "
        "active vehicles in the affected region. Dispatch teams lost real-time ETAs and were unable to "
        "reroute in response to traffic or delivery exceptions. Customers with time-critical deliveries "
        "experienced missed SLA windows. Historical position data was preserved via offline buffering."
    ),
    "payment": (
        "Invoice processing jobs queued but failed to execute due to a database connection exhaustion "
        "on the billing service. Approximately 800 SMB customers received delayed invoice emails. "
        "No financial data was lost or corrupted. The backlog was cleared within two hours of "
        "resolution without manual intervention."
    ),
    "saas": (
        "A service degradation event affected core API endpoints, resulting in elevated error rates "
        "and increased p99 latency across the affected region. Automated health checks detected the "
        "issue; on-call engineers identified a database connection pool saturation as the proximate "
        "cause. Traffic was rerouted to the secondary region and the affected instance was recycled."
    ),
}

_MOCK_ROOT_CAUSES: dict[str, list[str]] = {
    "energy": [
        "Firmware bug in Siemens RTU 4.2.1 causing TCP keep-alive failure after 90-minute idle periods",
        "Network switch spanning-tree reconvergence triggered by adjacent port-channel failure",
        "Misconfigured firewall ACL blocking SCADA polling traffic after last week's security hardening",
    ],
    "logistics": [
        "Upstream API rate-limit tightened without coordination; fleet service exceeded new threshold",
        "Connection pool size not adjusted after fleet expanded from 200 to 280 active vehicles",
        "K8s pod OOM kill on fleet-api-worker-prod due to uncapped memory during batch position sync",
    ],
    "payment": [
        "PostgreSQL max_connections (100) reached due to connection leak in invoice-worker v2.3.1",
        "Billing queue consumer goroutine panic on malformed UTF-8 in customer note field",
        "Database CPU spike from unindexed full-table scan introduced in migration 0041",
    ],
    "saas": [
        "Database connection pool saturation after deployment of v3.2.1 introduced N+1 query pattern",
        "Memory pressure from large response objects not garbage collected promptly in high-traffic pods",
        "Cascading retry storm amplified load 4x when upstream service returned 503s",
    ],
}

_MOCK_CORRECTIVE_ACTIONS: dict[str, list[dict[str, str]]] = {
    "energy": [
        {
            "description": "Update Siemens RTU firmware to 4.2.3 across all 14 substations",
            "owner": "grid-ops-team",
            "priority": "P1",
        },
        {
            "description": "Implement SCADA heartbeat watchdog with automatic reconnect and alerting",
            "owner": "scada-engineering",
            "priority": "P1",
        },
        {
            "description": "Review firewall change management process to include SCADA dependency check",
            "owner": "network-security",
            "priority": "P2",
        },
    ],
    "logistics": [
        {
            "description": "Renegotiate rate-limit thresholds with upstream provider or implement caching layer",
            "owner": "platform-team",
            "priority": "P1",
        },
        {
            "description": "Set dynamic connection pool sizing based on active vehicle count",
            "owner": "fleet-backend",
            "priority": "P2",
        },
        {
            "description": "Add memory limits and vertical pod autoscaling to fleet-api-worker workloads",
            "owner": "infra-team",
            "priority": "P2",
        },
    ],
    "payment": [
        {
            "description": "Fix connection leak in invoice-worker; add connection pool monitoring alerts",
            "owner": "billing-team",
            "priority": "P1",
        },
        {
            "description": "Add input sanitization for customer note field in billing queue consumer",
            "owner": "billing-team",
            "priority": "P1",
        },
        {
            "description": "Add EXPLAIN ANALYZE review step to migration CI pipeline",
            "owner": "platform-dba",
            "priority": "P2",
        },
    ],
    "saas": [
        {
            "description": "Refactor N+1 query in API endpoint; add query count assertion to integration tests",
            "owner": "backend-team",
            "priority": "P1",
        },
        {
            "description": "Implement circuit breaker on upstream service calls to prevent retry storms",
            "owner": "platform-team",
            "priority": "P1",
        },
        {
            "description": "Set memory limits on API pods; tune JVM/GC settings for response object lifecycle",
            "owner": "infra-team",
            "priority": "P2",
        },
    ],
}

_MOCK_WENT_WELL: dict[str, list[str]] = {
    "energy": [
        "Protection relays operated autonomously without control system input",
        "On-call engineer responded within 4 minutes of first alert",
        "Runbook for SCADA reconnect procedure was current and accurate",
    ],
    "logistics": [
        "Offline GPS buffering preserved all position history with no data loss",
        "Dispatch teams executed manual procedure playbook effectively",
        "Customer communications were sent within 30 minutes of incident declaration",
    ],
    "payment": [
        "No financial data was corrupted or permanently lost",
        "Automated backlog drain cleared the queue without manual SQL intervention",
        "Monitoring detected the queue backlog within 3 minutes of onset",
    ],
    "saas": [
        "Automated failover to secondary region reduced customer impact duration",
        "Incident response process followed correctly; clear owner identified quickly",
        "Rollback was prepared and tested within 15 minutes",
    ],
}


class MockLLMClient(BaseLLMClient):
    """Deterministic mock that returns domain-appropriate postmortem content."""

    @property
    def model_name(self) -> str:
        return "mock-deterministic-v1"

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: str = "json",
    ) -> dict[str, Any]:
        # Extract domain hints from the prompt text
        domain = "saas"
        for candidate in ("energy", "logistics", "payment"):
            if candidate in user_prompt.lower() or candidate in system_prompt.lower():
                domain = candidate
                break

        # Attempt finer extraction from title/service if present
        for line in user_prompt.splitlines():
            if "title:" in line.lower() or "service:" in line.lower():
                d = _detect_domain(line, "")
                if d != "saas":
                    domain = d
                    break

        return {
            "executive_summary": _MOCK_SUMMARIES[domain],
            "root_cause_candidates": _MOCK_ROOT_CAUSES[domain],
            "contributing_factors": [
                "Insufficient monitoring coverage for this failure mode",
                "Change management process did not surface dependency risk",
                "Alert threshold not calibrated for current traffic baseline",
            ],
            "what_went_well": _MOCK_WENT_WELL[domain],
            "what_went_wrong": [
                "Alert-to-acknowledgement time exceeded SLO target",
                "Incident runbook did not cover this specific failure scenario",
                "Root cause identification took longer than expected due to noisy logs",
            ],
            "corrective_actions": _MOCK_CORRECTIVE_ACTIONS[domain],
            "preventive_actions": [
                {
                    "description": "Conduct quarterly chaos engineering exercise targeting this service",
                    "owner": "TBD",
                    "priority": "P2",
                },
                {
                    "description": "Update incident runbook with findings from this postmortem",
                    "owner": "on-call-rotation",
                    "priority": "P2",
                },
                {
                    "description": "Review alert thresholds and add coverage for detected blind spot",
                    "owner": "observability-team",
                    "priority": "P3",
                },
            ],
            "open_questions": [
                "Is the root cause fully confirmed or are there additional contributing factors?",
                "Were any other incidents caused by the same underlying issue?",
                "Has the fix been validated in a staging environment?",
            ],
            "customer_impact_summary": (
                "Customers in the affected region experienced service disruption for the duration "
                "of the incident. SLA obligations should be reviewed against contractual thresholds."
            ),
        }


# ── Factory ───────────────────────────────────────────────────────────────────


def get_llm_client() -> BaseLLMClient:
    """Return the appropriate LLM client based on LLM_MODE setting."""
    if settings.llm_mode == "real":
        logger.info("LLM mode: real (OpenAI %s)", settings.openai_model)
        return RealOpenAIClient()
    logger.info("LLM mode: mock (no API calls)")
    return MockLLMClient()
