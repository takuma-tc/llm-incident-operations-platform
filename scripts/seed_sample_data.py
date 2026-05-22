#!/usr/bin/env python3
"""Seed the database with sample incidents, logs, messages, and maintenance notes.

Reads from the data/ directory and populates the platform via its REST API.
Designed to be run after `alembic upgrade head` and application startup.

Usage:
    python scripts/seed_sample_data.py
    python scripts/seed_sample_data.py --base-url http://localhost:8000
    python scripts/seed_sample_data.py --api-key my-secret-key
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import httpx

DATA_DIR = Path(__file__).parent.parent / "data"


def seed_incidents(client: httpx.Client, base_url: str) -> list[str]:
    """Import incidents from CSV and return list of incident_ids created."""
    csv_path = DATA_DIR / "sample_incidents.csv"
    if not csv_path.exists():
        print(f"[WARN] {csv_path} not found, skipping incidents")
        return []

    with open(csv_path, "rb") as f:
        response = client.post(
            f"{base_url}/incidents/import/csv",
            files={"file": ("sample_incidents.csv", f, "text/csv")},
        )

    if response.status_code == 200:
        result = response.json()
        print(
            f"[OK] Incidents: imported={result['imported']}, skipped={result['skipped']}, errors={len(result['errors'])}"
        )
        if result["errors"]:
            for err in result["errors"]:
                print(f"     ERROR: {err}")
    else:
        print(f"[FAIL] CSV import: {response.status_code} {response.text}")
        return []

    # Return all known incident IDs for evidence seeding
    incident_ids = []
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            incident_ids.append(row["incident_id"])
    return incident_ids


def seed_messages(client: httpx.Client, base_url: str) -> None:
    """Ingest Slack messages from JSON file."""
    json_path = DATA_DIR / "sample_slack_messages.json"
    if not json_path.exists():
        print(f"[WARN] {json_path} not found, skipping messages")
        return

    with open(json_path) as f:
        all_messages = json.load(f)

    # Group by incident_id
    by_incident: dict[str, list] = {}
    for msg in all_messages:
        iid = msg.pop("incident_id")
        by_incident.setdefault(iid, []).append(msg)

    for incident_id, messages in by_incident.items():
        resp = client.post(
            f"{base_url}/incidents/{incident_id}/messages",
            json={"messages": messages},
        )
        if resp.status_code in (200, 201):
            print(f"[OK] Messages for {incident_id}: {len(messages)} ingested")
        elif resp.status_code == 404:
            print(f"[SKIP] Messages for {incident_id}: incident not found (not in CSV?)")
        else:
            print(f"[FAIL] Messages for {incident_id}: {resp.status_code}")


def seed_logs(client: httpx.Client, base_url: str) -> None:
    """Ingest application logs from JSONL file."""
    jsonl_path = DATA_DIR / "sample_application_logs.jsonl"
    if not jsonl_path.exists():
        print(f"[WARN] {jsonl_path} not found, skipping logs")
        return

    by_incident: dict[str, list] = {}
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            iid = entry.pop("incident_id")
            by_incident.setdefault(iid, []).append(entry)

    for incident_id, entries in by_incident.items():
        resp = client.post(
            f"{base_url}/incidents/{incident_id}/logs",
            json={"entries": entries},
        )
        if resp.status_code in (200, 201):
            print(f"[OK] Logs for {incident_id}: {len(entries)} ingested")
        elif resp.status_code == 404:
            print(f"[SKIP] Logs for {incident_id}: incident not found")
        else:
            print(f"[FAIL] Logs for {incident_id}: {resp.status_code}")


def seed_maintenance_notes(client: httpx.Client, base_url: str) -> None:
    """Ingest maintenance notes from CSV file."""
    csv_path = DATA_DIR / "sample_maintenance_notes.csv"
    if not csv_path.exists():
        print(f"[WARN] {csv_path} not found, skipping maintenance notes")
        return

    by_incident: dict[str, list] = {}
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            iid = row.pop("incident_id")
            by_incident.setdefault(iid, []).append(
                {
                    "timestamp": row["timestamp"],
                    "author": row["author"],
                    "category": row["category"],
                    "content": row["content"],
                }
            )

    for incident_id, notes in by_incident.items():
        resp = client.post(
            f"{base_url}/incidents/{incident_id}/maintenance-notes",
            json={"notes": notes},
        )
        if resp.status_code in (200, 201):
            print(f"[OK] Notes for {incident_id}: {len(notes)} ingested")
        elif resp.status_code == 404:
            print(f"[SKIP] Notes for {incident_id}: incident not found")
        else:
            print(f"[FAIL] Notes for {incident_id}: {resp.status_code}")


def generate_sample_report(client: httpx.Client, base_url: str, incident_id: str) -> None:
    """Generate a postmortem report for the given incident."""
    resp = client.post(
        f"{base_url}/incidents/{incident_id}/generate-report",
        json={},
    )
    if resp.status_code == 201:
        data = resp.json()
        print(f"[OK] Report generated for {incident_id}: id={data['id']} mode={data['llm_mode']}")
    else:
        print(f"[FAIL] Report generation for {incident_id}: {resp.status_code} {resp.text}")


def main():
    parser = argparse.ArgumentParser(description="Seed sample data into the Incident Ops Platform")
    parser.add_argument("--base-url", default="http://localhost:8000", help="API base URL")
    parser.add_argument("--api-key", default="dev-api-key-change-in-production")
    parser.add_argument(
        "--generate-reports", action="store_true", help="Generate postmortem reports after seeding"
    )
    args = parser.parse_args()

    print(f"Seeding data to {args.base_url}")
    print("-" * 60)

    headers = {"X-API-Key": args.api_key}
    with httpx.Client(headers=headers, timeout=30) as client:
        # Verify connectivity
        health = client.get(f"{args.base_url}/health")
        if health.status_code != 200:
            print(f"[FAIL] Health check failed: {health.status_code}. Is the app running?")
            sys.exit(1)
        print(f"[OK] Connected to {args.base_url} (mode: {health.json().get('llm_mode', '?')})")

        incident_ids = seed_incidents(client, args.base_url)
        seed_messages(client, args.base_url)
        seed_logs(client, args.base_url)
        seed_maintenance_notes(client, args.base_url)

        if args.generate_reports and incident_ids:
            print("\nGenerating postmortem reports...")
            for iid in incident_ids[:3]:  # Generate for first 3 incidents
                generate_sample_report(client, args.base_url, iid)

    print("\nSeeding complete.")


if __name__ == "__main__":
    main()
