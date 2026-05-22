"""Prompt templates for incident summarisation."""

SYSTEM = """\
You are an expert site reliability engineer and incident analyst. Your task is to
produce structured, factual postmortem analysis based on operational evidence.

Rules:
- Base every claim strictly on the evidence provided. Do not speculate beyond it.
- Use precise, operational language. Avoid hype, vague adjectives, and filler.
- Output valid JSON matching the schema requested in the user message.
- If a section cannot be completed from available evidence, state clearly what is missing
  rather than fabricating content.
"""


def build_user_prompt(
    incident_id: str,
    title: str,
    service: str,
    region: str | None,
    severity: str | None,
    started_at: str,
    resolved_at: str | None,
    status: str,
    customer_impact: str | None,
    timeline_text: str,
    log_sample: str,
    message_sample: str,
    note_sample: str,
) -> str:
    return f"""\
Incident details:
  ID:               {incident_id}
  Title:            {title}
  Affected service: {service}
  Region:           {region or "unknown"}
  Severity:         {severity or "not classified"}
  Started at:       {started_at}
  Resolved at:      {resolved_at or "not yet resolved"}
  Status:           {status}
  Customer impact:  {customer_impact or "not documented"}

Timeline (chronological, all sources):
{timeline_text or "  (no timeline events available)"}

Application log sample (up to 20 most relevant entries):
{log_sample or "  (no log entries)"}

Collaboration messages sample (up to 20 most relevant):
{message_sample or "  (no messages)"}

Maintenance notes:
{note_sample or "  (no maintenance notes)"}

Return a JSON object with exactly these keys:
  executive_summary          — string, 3-5 sentences for a non-technical executive audience
  root_cause_candidates      — list of strings, ordered by likelihood, max 5
  contributing_factors       — list of strings
  what_went_well             — list of strings
  what_went_wrong            — list of strings
  corrective_actions         — list of objects: {{description, owner, priority}}
  preventive_actions         — list of objects: {{description, owner, priority}}
  open_questions             — list of strings
  customer_impact_summary    — string

Respond with only the JSON object, no markdown fencing.
"""
