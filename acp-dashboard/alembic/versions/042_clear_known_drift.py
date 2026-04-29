"""Clear KNOWN_DRIFT — add columns + complaints table that were declared on
SQLAlchemy models but never had a corresponding migration.

Revision ID: 042
Revises: 041
Create Date: 2026-04-29

Surfaced by scripts/check_model_schema.py on first run. Five drift items
on `main`:

  * agents.workflow_edges_json            — Text, default "[]"
                                            (canonical workflow_edges_json
                                             bug from CLAUDE.md DR smoke-test
                                             2026-04-27 row 4)
  * agents.updated_at                     — DateTime, default now() / onupdate
  * onboarding_requests.workflow_edges_json — Text, default "[]"
  * notification_config.updated_at        — DateTime, default now() / onupdate
  * complaints                            — entire RBI Rec 18 customer-complaints
                                            table (frontend has /api/complaints
                                            hooks; prod has been hand-patched)

Idempotent — uses inspect() + IF-NOT-EXISTS-style guards so it's safe on
prod (vm-mirofish PG was hand-patched at some point and already has these
columns/tables) AND on fresh DBs (DR, dev, CI Postgres service container).

Same pattern as 041 (sa.inspect + cols set + conditional add_column).

No backfill: the columns have defaults that apply to existing rows
(complaints is a fresh table). The Python-level onupdate=datetime.utcnow
on `updated_at` columns is a Python ORM concern and doesn't need a
schema-level trigger.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "042"
down_revision: Union[str, None] = "041"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    # ── agents ────────────────────────────────────────────────────────
    agent_cols = {c["name"] for c in insp.get_columns("agents")}
    if "workflow_edges_json" not in agent_cols:
        op.add_column(
            "agents",
            sa.Column("workflow_edges_json", sa.Text, nullable=True, server_default="[]"),
        )
    if "updated_at" not in agent_cols:
        op.add_column(
            "agents",
            sa.Column(
                "updated_at",
                sa.DateTime,
                nullable=True,
                server_default=sa.func.now(),
            ),
        )

    # ── onboarding_requests ───────────────────────────────────────────
    onboarding_cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    if "workflow_edges_json" not in onboarding_cols:
        op.add_column(
            "onboarding_requests",
            sa.Column("workflow_edges_json", sa.Text, nullable=True, server_default="[]"),
        )

    # ── notification_config ───────────────────────────────────────────
    notif_cols = {c["name"] for c in insp.get_columns("notification_config")}
    if "updated_at" not in notif_cols:
        op.add_column(
            "notification_config",
            sa.Column(
                "updated_at",
                sa.DateTime,
                nullable=True,
                server_default=sa.func.now(),
            ),
        )

    # ── complaints (RBI Rec 18) ───────────────────────────────────────
    if "complaints" not in set(insp.get_table_names()):
        op.create_table(
            "complaints",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("complaint_type", sa.String(64), nullable=True),
            sa.Column("severity", sa.String(16), nullable=True, server_default="MEDIUM"),
            sa.Column("agent_id", sa.String(128), nullable=True),
            sa.Column("agent_name", sa.String(255), nullable=True, server_default=""),
            sa.Column("bu", sa.String(64), nullable=True, server_default=""),
            sa.Column("process_name", sa.String(128), nullable=True, server_default=""),
            sa.Column("customer_id", sa.String(128), nullable=True, server_default=""),
            sa.Column("customer_name", sa.String(255), nullable=True, server_default=""),
            sa.Column("channel", sa.String(64), nullable=True, server_default="manual"),
            sa.Column("title", sa.String(512), nullable=True, server_default=""),
            sa.Column("description", sa.Text, nullable=True, server_default=""),
            sa.Column("status", sa.String(32), nullable=True, server_default="OPEN"),
            sa.Column("resolution", sa.Text, nullable=True, server_default=""),
            sa.Column("assigned_to", sa.String(255), nullable=True, server_default=""),
            sa.Column("sla_hours", sa.Integer, nullable=True, server_default="72"),
            sa.Column("created_at", sa.DateTime, nullable=True, server_default=sa.func.now()),
            sa.Column("resolved_at", sa.DateTime, nullable=True),
            sa.Column("escalated_to_rbi", sa.Boolean, nullable=True, server_default=sa.false()),
            sa.Column("source_system", sa.String(128), nullable=True, server_default=""),
        )
        # Indices match the index=True declarations on ComplaintModel.
        op.create_index("ix_complaints_complaint_type", "complaints", ["complaint_type"])
        op.create_index("ix_complaints_agent_id", "complaints", ["agent_id"])
        op.create_index("ix_complaints_bu", "complaints", ["bu"])
        op.create_index("ix_complaints_status", "complaints", ["status"])
        op.create_index("ix_complaints_created_at", "complaints", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "complaints" in set(insp.get_table_names()):
        op.drop_index("ix_complaints_created_at", table_name="complaints")
        op.drop_index("ix_complaints_status", table_name="complaints")
        op.drop_index("ix_complaints_bu", table_name="complaints")
        op.drop_index("ix_complaints_agent_id", table_name="complaints")
        op.drop_index("ix_complaints_complaint_type", table_name="complaints")
        op.drop_table("complaints")

    notif_cols = {c["name"] for c in insp.get_columns("notification_config")}
    if "updated_at" in notif_cols:
        op.drop_column("notification_config", "updated_at")

    onboarding_cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    if "workflow_edges_json" in onboarding_cols:
        op.drop_column("onboarding_requests", "workflow_edges_json")

    agent_cols = {c["name"] for c in insp.get_columns("agents")}
    if "updated_at" in agent_cols:
        op.drop_column("agents", "updated_at")
    if "workflow_edges_json" in agent_cols:
        op.drop_column("agents", "workflow_edges_json")
