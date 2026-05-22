# LLM Incident Operations Platform

An AI-assisted platform for operational incident analysis, timeline reconstruction, and structured postmortem generation. Built for engineering and operations teams in energy, logistics, and infrastructure-heavy industries.

---

## Business Context

Operations-heavy companies — grid operators, freight platforms, SaaS infrastructure providers — run on-call rotations and generate significant incident documentation. The challenge is not the volume of incidents; it is the quality and consistency of the analysis that follows them.

After an incident, engineers typically spend 2–4 hours:
- Pulling logs from 3–4 different systems
- Reconstructing a timeline from Slack messages, alerts, and runbook notes
- Drafting a postmortem document with inconsistent structure across teams
- Identifying action items that may or may not be followed up on

This platform ingests evidence from all those sources, builds a deterministic timeline, classifies severity using rule-based logic, and uses an LLM to generate a structured postmortem draft — grounded entirely in the evidence that was stored.

The LLM assists the analyst; it does not replace operational judgment.

---

## Architecture

```mermaid
graph TD
    A[CSV / API Ingestion] -->|Incidents| B[(PostgreSQL)]
    C[Log Entries JSONL] -->|Logs| B
    D[Slack Messages JSON] -->|Messages| B
    E[Maintenance Notes CSV] -->|Notes| B

    B --> F[Timeline Builder]
    B --> G[Severity Classifier]
    F --> H[Postmortem Generator]
    G --> H
    H -->|Prompts| I[LLM Client]
    I -->|Mock Mode| J[MockLLMClient - Deterministic]
    I -->|Real Mode| K[OpenAI GPT-4o-mini]
    H --> L[Generated Reports + Action Items]
    L --> B
    L --> M[BigQuery Export - Optional]

    subgraph FastAPI Application
        N["POST /incidents"]
        O["POST /{id}/logs"]
        P["POST /{id}/messages"]
        Q["POST /{id}/maintenance-notes"]
        R["POST /{id}/generate-report"]
        S["GET /reports/{id}"]
    end
```

### Data Flow

1. **Ingestion** — Incidents arrive via CSV bulk import or individual API calls. Log entries, Slack messages, and maintenance notes are attached per incident.
2. **Classification** — Severity is classified deterministically using regex pattern tables (SEV1–SEV4). No LLM involvement in this step.
3. **Timeline Assembly** — All evidence sources are merged, sorted chronologically, and each event is classified (detection / escalation / investigation / mitigation / resolution / follow-up) using keyword scoring.
4. **Report Generation** — The postmortem generator builds a structured evidence package from the database, sends it to the LLM with a precise prompt, and stores the structured JSON response.
5. **Action Items** — Corrective and preventive actions from the report are parsed and persisted as individual `ActionItem` records with owner and priority.
6. **Export (optional)** — Reports and action items can be exported to BigQuery for cross-incident trending and SLA analytics.

---

## Tech Stack

| Layer | Technology |
|---|---|
| API | FastAPI 0.111, Python 3.11+ |
| Database | PostgreSQL 16, SQLAlchemy 2.0, Alembic |
| Validation | Pydantic v2 |
| LLM | OpenAI GPT-4o-mini (real mode) or deterministic mock (default) |
| Containerisation | Docker, Docker Compose |
| CI | GitHub Actions |
| Linting | Ruff |
| Testing | pytest, SQLite in-memory |
| Analytics (optional) | Google BigQuery |

---

## Repository Structure

```
llm-incident-operations-platform/
├── app/
│   ├── main.py                        # FastAPI application entrypoint
│   ├── api/
│   │   ├── routes_incidents.py        # Incident CRUD + evidence ingestion
│   │   ├── routes_reports.py          # Report generation and retrieval
│   │   └── routes_health.py           # Health check (no auth required)
│   ├── core/
│   │   ├── config.py                  # Pydantic settings from environment
│   │   ├── logging.py                 # Structured JSON logging
│   │   └── security.py                # X-API-Key authentication
│   ├── db/
│   │   ├── session.py                 # SQLAlchemy engine + get_db dependency
│   │   ├── models.py                  # ORM models (GUID TypeDecorator for SQLite compat)
│   │   └── repositories.py            # Repository pattern — all DB access
│   ├── schemas/
│   │   ├── incident.py                # Incident request/response schemas
│   │   ├── log_entry.py               # Log, message, maintenance note schemas
│   │   └── report.py                  # Report and action item schemas
│   ├── services/
│   │   ├── incident_ingestion.py      # CSV + single-record ingestion
│   │   ├── timeline_builder.py        # Multi-source timeline aggregation
│   │   ├── severity_classifier.py     # Rule-based SEV1–SEV4 classification
│   │   ├── llm_client.py              # OpenAI + mock client implementations
│   │   ├── postmortem_generator.py    # Orchestrates report generation
│   │   └── analytics_export.py        # BigQuery export module
│   └── prompts/
│       ├── incident_summary_prompt.py
│       ├── root_cause_prompt.py
│       └── postmortem_prompt.py
├── alembic/                           # Database migrations
├── data/                              # Realistic sample data (energy/logistics domain)
├── tests/                             # pytest suite (no external dependencies)
├── scripts/
│   ├── seed_sample_data.py            # Populates DB via API
│   └── export_reports_to_bigquery.py  # Analytics export
├── .github/workflows/ci.yml
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
└── .env.example
```

---

## Local Setup

### Prerequisites

- Python 3.11+
- Docker and Docker Compose (for PostgreSQL)

### With Docker (recommended)

```bash
git clone https://github.com/your-handle/llm-incident-operations-platform
cd llm-incident-operations-platform

cp .env.example .env
# Edit .env if needed — defaults work for local development

docker compose up --build
```

The API will be available at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`

### Without Docker (SQLite for development)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env
# Set DATABASE_URL=sqlite:///./incident_ops.db for SQLite

# No migration needed — tables are created on startup in non-production mode
uvicorn app.main:app --reload
```

### Seed sample data

```bash
# After app is running:
python scripts/seed_sample_data.py

# Seed and generate postmortem reports for the first 3 incidents:
python scripts/seed_sample_data.py --generate-reports
```

---

## API Reference

All endpoints except `/health` require an `X-API-Key` header.

### Health check

```bash
curl http://localhost:8000/health
```

```json
{
  "status": "ok",
  "timestamp": "2024-11-15T10:30:00+00:00",
  "version": "1.0.0",
  "environment": "development",
  "llm_mode": "mock",
  "database": "connected"
}
```

### Create an incident

```bash
curl -X POST http://localhost:8000/incidents \
  -H "X-API-Key: dev-api-key-change-in-production" \
  -H "Content-Type: application/json" \
  -d '{
    "incident_id": "INC-2024-001",
    "title": "SCADA Communication Failure - North Sea Substation 7",
    "affected_service": "Grid Management System",
    "affected_region": "Northern Europe",
    "started_at": "2024-11-15T02:14:00Z",
    "resolved_at": "2024-11-15T04:47:00Z",
    "status": "resolved",
    "customer_impact": "Power monitoring interrupted for 12,000 customers"
  }'
```

### Bulk import from CSV

```bash
curl -X POST http://localhost:8000/incidents/import/csv \
  -H "X-API-Key: dev-api-key-change-in-production" \
  -F "file=@data/sample_incidents.csv"
```

### Ingest application logs

```bash
curl -X POST http://localhost:8000/incidents/INC-2024-001/logs \
  -H "X-API-Key: dev-api-key-change-in-production" \
  -H "Content-Type: application/json" \
  -d '{
    "entries": [
      {
        "timestamp": "2024-11-15T02:13:48Z",
        "level": "CRITICAL",
        "message": "SCADA heartbeat timeout: substation-07 did not respond in 30000ms",
        "service": "scada-polling-service",
        "host": "scada-poll-01.grid.internal"
      }
    ]
  }'
```

### Ingest Slack messages

```bash
curl -X POST http://localhost:8000/incidents/INC-2024-001/messages \
  -H "X-API-Key: dev-api-key-change-in-production" \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {
        "timestamp": "2024-11-15T02:17:10Z",
        "sender": "lars.petersen",
        "channel": "incidents-critical",
        "message": "On-call here. Confirmed SCADA failure. Escalating to grid ops.",
        "platform": "slack"
      }
    ]
  }'
```

### Generate postmortem report

```bash
curl -X POST http://localhost:8000/incidents/INC-2024-001/generate-report \
  -H "X-API-Key: dev-api-key-change-in-production" \
  -H "Content-Type: application/json" \
  -d '{}'
```

Response (abbreviated):

```json
{
  "id": "a1b2c3d4-...",
  "incident_id": "e5f6...",
  "report_type": "postmortem",
  "model_used": "mock-deterministic-v1",
  "llm_mode": "mock",
  "generation_duration_ms": 12,
  "content": {
    "executive_summary": "A SCADA communication failure disrupted telemetry...",
    "root_cause_candidates": [
      "Firmware bug in Siemens RTU 4.2.1 causing TCP keep-alive failure...",
      "Network switch spanning-tree reconvergence triggered by adjacent port failure"
    ],
    "what_went_well": ["Protection relays operated autonomously", "..."],
    "what_went_wrong": ["Alert-to-acknowledgement time exceeded SLO", "..."],
    "corrective_actions": [
      {"description": "Update Siemens RTU firmware to 4.2.3", "owner": "grid-ops-team", "priority": "P1"}
    ],
    "severity": "SEV1",
    "mttr_minutes": 153,
    "timeline": [...]
  }
}
```

### Retrieve a report

```bash
curl http://localhost:8000/reports/{report_id} \
  -H "X-API-Key: dev-api-key-change-in-production"
```

---

## Mock LLM Mode

By default (`LLM_MODE=mock`), the platform runs fully offline. The `MockLLMClient` returns deterministic, domain-appropriate postmortem content based on keyword detection in the incident title and service name.

**Domain detection:**
- Incidents mentioning `SCADA`, `grid`, `substation`, `energy` → energy infrastructure responses
- Incidents mentioning `fleet`, `logistics`, `dispatch`, `tracking` → logistics responses
- Incidents mentioning `payment`, `billing`, `invoice` → payment system responses
- All other incidents → SaaS infrastructure responses

The mock returns realistic, structured JSON with:
- Plausible root cause candidates
- Realistic corrective and preventive actions with owners and priorities
- Domain-specific `what_went_well` / `what_went_wrong` lists

This means the full report generation pipeline — including action item extraction and DB persistence — works without any API key.

## Switching to Real OpenAI Mode

1. Add your API key to `.env`:
   ```
   LLM_MODE=real
   OPENAI_API_KEY=sk-...
   OPENAI_MODEL=gpt-4o-mini
   ```
2. Restart the application.

The `RealOpenAIClient` uses `response_format: json_object` and `temperature: 0.2` for factual, deterministic output. Token usage scales with evidence volume; a typical postmortem with 20 log entries and 10 Slack messages costs approximately 2,000–3,000 tokens.

---

## Testing

Tests run against an in-memory SQLite database with no external dependencies:

```bash
pytest tests/ -v
```

Test coverage:

| Test file | What it covers |
|---|---|
| `test_ingestion.py` | CSV parsing, duplicate handling, API ingestion, auth |
| `test_timeline_builder.py` | Event ordering, keyword classification, temporal fallback |
| `test_severity_classifier.py` | All SEV1–SEV4 rules, duration fallback, priority ordering |
| `test_postmortem_generator.py` | Report structure, MTTR computation, action item persistence, domain detection |
| `test_api.py` | Full API lifecycle: create, evidence ingest, report generation, retrieval |

CI runs on Python 3.11 and 3.12 on every push.

---

## Design Decisions

### Rule-based severity, not LLM-based

Severity classification uses regex pattern tables, not the LLM. Severity determines alerting, SLA obligations, and regulatory thresholds — it must be reproducible, auditable, and fast. The classifier runs in microseconds and produces a `matched_rule` field for explainability.

### Repository pattern

All database access goes through repository classes (`IncidentRepository`, `LogEntryRepository`, etc.). Routes and services never import SQLAlchemy directly. This makes testing straightforward (SQLite in-memory) and keeps the business logic portable.

### Evidence-grounded prompts

Every LLM prompt contains the full evidence package: timeline, log sample, message sample, maintenance notes. The system prompt explicitly instructs the model to base claims on evidence and flag gaps rather than speculate. This reduces hallucination risk in operational contexts where fabricated root causes could misdirect engineering effort.

### GUID TypeDecorator

The `GUID` TypeDecorator stores UUIDs as `CHAR(36)` on SQLite and uses native UUID on PostgreSQL. This allows the test suite to use SQLite without any test-specific branching in the model code.

### Mock mode is first-class

The mock client is not a stub — it returns complete, domain-appropriate JSON that exercises the full parsing, persistence, and action-item extraction pipeline. CI always runs in mock mode; no API key is ever needed to validate the platform.

---

## Security Considerations

- **API key authentication** via `X-API-Key` header on all endpoints except `/health`. Rotate keys via environment variable without redeployment.
- **No credentials in git** — `.env.example` is the only committed config file; `.env` is in `.gitignore`.
- **Secrets scope** — OpenAI key is only accessed inside `RealOpenAIClient.__init__`, never logged.
- **Input validation** — All ingestion endpoints use Pydantic models with explicit field constraints. CSV uploads are parsed defensively with per-row error isolation.
- **SQL injection** — SQLAlchemy ORM with parameterised queries throughout; no raw SQL string interpolation.
- **Upgrade path** — For customer-facing deployments, replace the API key mechanism with OAuth2/JWT. The `require_api_key` dependency is a single point of substitution.

---

## Monitoring Considerations

The `/health` endpoint returns database connectivity status and LLM mode. In production:
- Wire `/health` to your load balancer health check (no auth required by design)
- Instrument `generation_duration_ms` (stored on every report) for LLM latency alerting
- Alert on `llm_mode=real` + elevated error rates if OpenAI API availability degrades
- Export `evidence_counts` from reports to BigQuery for coverage tracking (incidents with zero logs are a data quality signal)

---

## Scalability Considerations

- **Horizontal scaling** — The application is stateless; all state in PostgreSQL. Run multiple replicas behind a load balancer.
- **Database** — Connection pooling configured via `pool_size=10, max_overflow=20`. Adjust for your replica count. The `incidents.incident_id` column is indexed for O(1) lookup.
- **LLM concurrency** — Report generation is synchronous in the current implementation. For high-throughput deployments, move `PostmortemGeneratorService.generate()` into a task queue (Celery, ARQ) and return a job ID immediately.
- **BigQuery export** — The export script is designed for nightly batch runs. For real-time export, use PostgreSQL logical replication → Pub/Sub → BigQuery Dataflow.

---

## BigQuery Analytics Export

```bash
# Print CREATE TABLE DDL for your BigQuery dataset
python scripts/export_reports_to_bigquery.py --print-ddl

# Export all reports
BIGQUERY_PROJECT_ID=my-project python scripts/export_reports_to_bigquery.py

# Export one incident
BIGQUERY_PROJECT_ID=my-project python scripts/export_reports_to_bigquery.py \
  --incident-id INC-2024-001
```

The export creates two BigQuery tables:
- `incident_reports` — one row per generated report, partitioned by `started_at`, clustered by `affected_service, severity`
- `action_items` — one row per action item, partitioned by `created_at`, clustered by `priority, status`

Sample analytics query:

```sql
SELECT
  affected_service,
  severity,
  COUNT(*) AS incident_count,
  AVG(mttr_minutes) AS avg_mttr_minutes,
  COUNTIF(detection_gap_minutes > 15) AS slow_detection_count
FROM `project.incident_ops_analytics.incident_reports`
WHERE DATE(started_at) >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY)
GROUP BY 1, 2
ORDER BY incident_count DESC;
```

---

## Freelance Relevance

This project targets the following client profiles:

**European energy / utilities companies**
Regulatory incident reporting (BNetzA, ENTSO-E, NIS2) requires structured, auditable postmortems. This platform provides a reproducible, traceable pipeline from raw evidence to report.

**Logistics and freight operators**
Fleet incidents, dispatch outages, and tachograph compliance events require structured timelines with clear owner attribution. The platform's maintenance note and action item tracking maps directly to operational workflow.

**SaaS infrastructure teams**
Any team running an on-call rotation benefits from consistent postmortem structure and automated action item extraction from Slack-style incident channels.

**Data engineering teams**
The BigQuery export module and structured JSON reports enable cross-incident analytics, SLA trending, and alert quality measurement — work that otherwise falls to data engineers after the fact.

Skills demonstrated:
- Production FastAPI application design (repository pattern, dependency injection, structured logging)
- PostgreSQL schema design with Alembic migrations
- LLM integration with mock mode, prompt engineering, and structured output parsing
- Rule-based NLP (severity classification, event classification) without ML dependency
- Docker, CI/CD, pytest, Pydantic v2

---

## License

MIT
