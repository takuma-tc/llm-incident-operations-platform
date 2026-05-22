"""Initial schema: incidents, log_entries, incident_messages,
maintenance_notes, generated_reports, action_items.

Revision ID: 0001
Revises:
Create Date: 2024-11-01 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(50), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("affected_service", sa.String(200), nullable=False),
        sa.Column("affected_region", sa.String(100), nullable=True),
        sa.Column(
            "severity",
            sa.Enum("SEV1", "SEV2", "SEV3", "SEV4", name="severitylevel"),
            nullable=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "investigating",
                "mitigating",
                "resolved",
                "postmortem",
                "closed",
                name="incidentstatus",
            ),
            nullable=False,
            server_default="open",
        ),
        sa.Column("customer_impact", sa.Text, nullable=True),
        sa.Column("source_system", sa.String(100), nullable=True),
        sa.Column("raw_metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )
    op.create_index("ix_incidents_incident_id", "incidents", ["incident_id"], unique=True)

    op.create_table(
        "log_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(36), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("service", sa.String(200), nullable=True),
        sa.Column("host", sa.String(200), nullable=True),
        sa.Column("trace_id", sa.String(100), nullable=True),
        sa.Column("log_metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_log_entries_incident_id", "log_entries", ["incident_id"])
    op.create_index("ix_log_entries_timestamp", "log_entries", ["timestamp"])

    op.create_table(
        "incident_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(36), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sender", sa.String(200), nullable=False),
        sa.Column("channel", sa.String(200), nullable=True),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("platform", sa.String(50), nullable=True),
        sa.Column("message_metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_incident_messages_incident_id", "incident_messages", ["incident_id"])

    op.create_table(
        "maintenance_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(36), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("author", sa.String(200), nullable=False),
        sa.Column("category", sa.String(100), nullable=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("note_metadata", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_maintenance_notes_incident_id", "maintenance_notes", ["incident_id"])

    op.create_table(
        "generated_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(36), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("report_type", sa.String(50), nullable=False, server_default="postmortem"),
        sa.Column("content", sa.JSON, nullable=False),
        sa.Column("model_used", sa.String(100), nullable=True),
        sa.Column("llm_mode", sa.String(20), nullable=True),
        sa.Column("generation_duration_ms", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_generated_reports_incident_id", "generated_reports", ["incident_id"])

    op.create_table(
        "action_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("incident_id", sa.String(36), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column(
            "report_id",
            sa.String(36),
            sa.ForeignKey("generated_reports.id"),
            nullable=True,
        ),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("owner", sa.String(200), nullable=True),
        sa.Column(
            "priority",
            sa.Enum("P1", "P2", "P3", "P4", name="actionitempriority"),
            nullable=False,
            server_default="P2",
        ),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum("open", "in_progress", "done", "wont_do", name="actionitemstatus"),
            nullable=False,
            server_default="open",
        ),
        sa.Column("is_preventive", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
    )
    op.create_index("ix_action_items_incident_id", "action_items", ["incident_id"])


def downgrade() -> None:
    op.drop_table("action_items")
    op.drop_table("generated_reports")
    op.drop_table("maintenance_notes")
    op.drop_table("incident_messages")
    op.drop_table("log_entries")
    op.drop_table("incidents")

    # Drop custom enum types (PostgreSQL only)
    op.execute("DROP TYPE IF EXISTS severitylevel")
    op.execute("DROP TYPE IF EXISTS incidentstatus")
    op.execute("DROP TYPE IF EXISTS actionitempriority")
    op.execute("DROP TYPE IF EXISTS actionitemstatus")
