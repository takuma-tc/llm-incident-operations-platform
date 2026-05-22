FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps: psycopg2 needs libpq at both build and runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# ── Production dependencies (no dev tools) ───────────────────────────────────
FROM base AS prod-deps
COPY pyproject.toml .
# Install only production dependencies — pytest/ruff must not land in the image
RUN pip install --upgrade pip && pip install -e "."

# ── Development image (adds test/lint tooling on top) ────────────────────────
FROM prod-deps AS dev
RUN pip install -e ".[dev]"

# ── Production image ──────────────────────────────────────────────────────────
FROM prod-deps AS production
COPY . .
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
