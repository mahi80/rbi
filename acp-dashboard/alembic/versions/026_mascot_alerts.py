"""Create mascot_alerts table — v54.0 Mythos rogue-detector backing store.

Revision ID: 026
Revises: 025
Create Date: 2026-04-26

The Mythos scanner ticks every 30s and writes one row per detected signal
(heartbeat silence, fresh P1/P2 incident, control spike, budget runaway,
undeclared sub-agent). The `signature` column is the idempotency key —
the scheduler skips inserts when an unacknowledged row with the same
signature already exists in the recent window, so a 5-minute heartbeat
gap doesn't generate 10 alerts.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "026"
down_revision: Union[str, None] = "025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mascot_alerts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("severity", sa.String(16), nullable=False, index=True),
        sa.Column("issue_type", sa.String(64), nullable=False, index=True),
        sa.Column("agent_id", sa.String(128), nullable=True, index=True),
        sa.Column("title", sa.String(512), nullable=False, server_default=""),
        sa.Column("message", sa.Text, nullable=False, server_default=""),
        sa.Column("action_cta_json", sa.Text, nullable=False, server_default="[]"),
        sa.Column("context_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("signature", sa.String(255), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime, nullable=False,
                  server_default=sa.func.now(), index=True),
        sa.Column("acknowledged_at", sa.DateTime, nullable=True),
        sa.Column("acknowledged_by", sa.String(255), nullable=True),
        sa.Column("seen", sa.Boolean, nullable=False, server_default=sa.text("false")),
    )
    # Composite index used on every scanner tick for dedup lookup.
    op.create_index(
        "ix_mascot_alerts_signature_acknowledged",
        "mascot_alerts",
        ["signature", "acknowledged_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_mascot_alerts_signature_acknowledged",
                  table_name="mascot_alerts")
    op.drop_table("mascot_alerts")
