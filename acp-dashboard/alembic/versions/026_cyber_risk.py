"""cyber_risk — per-agent 0-100 score + 90-day history.

Revision ID: 026
Revises: 025
Create Date: 2026-04-25

Phase 1 of the Cyber Risk dashboard section. Adds three columns to the
existing `agents` table (score, last-update timestamp, last component
breakdown JSON for fast read) and a new `cyber_risk_history` table that
captures one row per recompute so the UI can plot a 30-point trend.

The score is intentionally separate from `agents.risk_tier` (added in v46
Rec 24) — that column drives audit cadence (annual / semi-annual / etc.)
and uses a different vocabulary (LOW/MEDIUM/HIGH/CRITICAL). The cyber
risk score is a real-time 0-100 number derived from runtime signals and
must not be conflated.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "026"
down_revision: Union[str, None] = "025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("cyber_risk_score", sa.Integer(), nullable=True),
    )
    op.add_column(
        "agents",
        sa.Column("cyber_risk_score_updated_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "agents",
        sa.Column("cyber_risk_components_json", sa.Text(), nullable=True),
    )

    op.create_table(
        "cyber_risk_history",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), nullable=False, index=True),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("components_json", sa.Text(), nullable=False, default="{}"),
        sa.Column("computed_at", sa.DateTime(), nullable=False, index=True),
    )
    op.create_index(
        "ix_cyber_risk_history_agent_time",
        "cyber_risk_history",
        ["agent_id", "computed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_cyber_risk_history_agent_time", table_name="cyber_risk_history")
    op.drop_table("cyber_risk_history")
    op.drop_column("agents", "cyber_risk_components_json")
    op.drop_column("agents", "cyber_risk_score_updated_at")
    op.drop_column("agents", "cyber_risk_score")
