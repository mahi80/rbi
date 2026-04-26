"""mascot_alert_feedback — v56.0 reward-signal capture for Mythos.

Revision ID: 031
Revises: 030
Create Date: 2026-04-26

Every operator interaction with a mascot alert (Pause / Kill / Dismiss
clicks on a Watch-tab card, plus a 24h "no action" expired sweep) lands
as a row here. The shape maps cleanly to acp_evolve.RewardModel via
mascot_feedback.to_reward_signals(), so v56.2 has a clean upstream
when the genetic algo wakes up.

Indexed for time-window queries (the evolver only ever asks "last 7
days") and for joining back to the originating alert.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "031"
down_revision: Union[str, None] = "030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "mascot_alert_feedback" not in inspector.get_table_names():
        op.create_table(
            "mascot_alert_feedback",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("alert_id", sa.String(64), nullable=False, index=True),
            # pause | kill | dismiss | expired (and reserved: ack, override, rating)
            sa.Column("event_type", sa.String(32), nullable=False, index=True),
            sa.Column("operator_email", sa.String(255), nullable=True),
            sa.Column("agent_id", sa.String(128), nullable=True, index=True),
            sa.Column("issue_type", sa.String(64), nullable=True, index=True),
            sa.Column("severity", sa.String(16), nullable=True),
            sa.Column("bu", sa.String(64), nullable=True, index=True),
            # Time-to-action: alert.created_at → this row's created_at,
            # in seconds. Captures operator latency (a strong implicit
            # quality signal for v56.2 fitness scoring).
            sa.Column("time_to_action_seconds", sa.Integer, nullable=True),
            sa.Column("notes", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now(), index=True),
        )
    existing = {ix["name"] for ix in inspector.get_indexes("mascot_alert_feedback")}
    if "ix_mascot_alert_feedback_alert_event" not in existing:
        op.create_index(
            "ix_mascot_alert_feedback_alert_event",
            "mascot_alert_feedback",
            ["alert_id", "event_type"],
        )

    # FK to mascot_alerts — Postgres only, SQLite test fixtures skip
    # (mirrors 030's pattern).
    if bind.dialect.name == "postgresql":
        existing_fks = {fk["name"] for fk in inspector.get_foreign_keys("mascot_alert_feedback")}
        if "fk_mascot_alert_feedback_alert" not in existing_fks:
            op.create_foreign_key(
                "fk_mascot_alert_feedback_alert",
                "mascot_alert_feedback", "mascot_alerts",
                ["alert_id"], ["id"],
                ondelete="CASCADE",
            )


def downgrade() -> None:
    """v58.5 — replaced bare ``except Exception: pass`` with an
    inspector-driven existence check (mirrors the ``upgrade()`` pattern
    a few lines above). The bare-except could silently swallow a real
    drop failure and leave the FK live while the migration chain
    advanced past it; the inspector check is explicit + reversible."""
    from sqlalchemy import inspect
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        inspector = inspect(bind)
        existing_fks = {
            fk["name"]
            for fk in inspector.get_foreign_keys("mascot_alert_feedback")
        }
        if "fk_mascot_alert_feedback_alert" in existing_fks:
            op.drop_constraint(
                "fk_mascot_alert_feedback_alert",
                "mascot_alert_feedback",
                type_="foreignkey",
            )
    op.drop_index("ix_mascot_alert_feedback_alert_event",
                  table_name="mascot_alert_feedback")
    op.drop_table("mascot_alert_feedback")
