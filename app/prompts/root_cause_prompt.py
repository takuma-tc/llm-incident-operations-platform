"""Prompt for targeted root-cause analysis when a full postmortem is not needed."""

SYSTEM = """\
You are an expert SRE performing root cause analysis on an operational incident.
Focus on technical precision. For each candidate, briefly explain the evidence that
supports or contradicts it. Output JSON only.
"""


def build_user_prompt(
    title: str,
    service: str,
    timeline_text: str,
    log_sample: str,
) -> str:
    return f"""\
Incident: {title}
Service:  {service}

Timeline:
{timeline_text or "  (none)"}

Relevant logs:
{log_sample or "  (none)"}

Return JSON:
{{
  "primary_candidate": "<most likely root cause>",
  "supporting_evidence": ["<evidence item>", ...],
  "alternative_candidates": [
    {{"cause": "<description>", "evidence": "<supporting evidence>", "confidence": 0.0-1.0}},
    ...
  ],
  "recommended_next_steps": ["<diagnostic action>", ...]
}}
"""
