"""Prompt for full structured postmortem report generation."""

SYSTEM = """\
You are a senior SRE writing a blameless postmortem for an engineering team.
Your audience is both technical responders and engineering leadership.
Output valid JSON matching the schema below — no markdown, no fencing.
Be specific. Use exact timestamps, service names, and error messages from the
evidence. Do not pad with generic statements.
"""


def build_user_prompt(
    incident_id: str,
    title: str,
    service: str,
    region: str | None,
    severity: str,
    started_at: str,
    resolved_at: str | None,
    mttr_minutes: int | None,
    customer_impact: str | None,
    timeline_text: str,
    log_sample: str,
    message_sample: str,
    note_sample: str,
    severity_rationale: str,
) -> str:
    mttr_str = f"{mttr_minutes} minutes" if mttr_minutes is not None else "ongoing"

    return f"""\
INCIDENT EVIDENCE PACKAGE

Metadata:
  ID:               {incident_id}
  Title:            {title}
  Service:          {service}
  Region:           {region or "not specified"}
  Severity:         {severity}
  Severity basis:   {severity_rationale}
  Started:          {started_at}
  Resolved:         {resolved_at or "not yet resolved"}
  MTTR:             {mttr_str}
  Customer impact:  {customer_impact or "not documented"}

Timeline:
{timeline_text or "  (no events recorded)"}

Application logs (sample):
{log_sample or "  (none)"}

Slack / team messages (sample):
{message_sample or "  (none)"}

Maintenance and change notes:
{note_sample or "  (none)"}

Generate a postmortem JSON with exactly these keys:
{{
  "incident_overview":      "<2-3 sentence factual summary of what happened>",
  "timeline_summary":       "<prose description of the key phases>",
  "customer_impact":        "<specific, quantified impact if possible>",
  "root_cause_candidates":  ["<candidate 1>", ...],
  "contributing_factors":   ["<factor 1>", ...],
  "what_went_well":         ["<item 1>", ...],
  "what_went_wrong":        ["<item 1>", ...],
  "corrective_actions":     [{{"description": "", "owner": "", "priority": "P1|P2|P3"}}],
  "preventive_actions":     [{{"description": "", "owner": "", "priority": "P1|P2|P3"}}],
  "open_questions":         ["<question 1>", ...],
  "executive_summary":      "<non-technical 3-5 sentence summary>",
  "customer_impact_summary": "<customer-facing language>"
}}
"""
