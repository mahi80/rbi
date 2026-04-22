"""canary_runs — framework conformance canary history.

Revision ID: 019
Revises: 018
Create Date: 2026-04-22

One row per orchestrator invocation. Phase 2G ships LangGraph against the
loan agent; Phase 3N will add 7 more framework canaries against dedicated
container agents — schema is generic so those add nothing new here.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "019"
down_revision: Union[str, None] = "018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "canary_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("framework", sa.String(32), nullable=False),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("expected_events_json", sa.Text, server_default="{}"),
        sa.Column("observed_events_json", sa.Text, server_default="{}"),
        sa.Column("expected_controls_json", sa.Text, server_default="[]"),
        sa.Column("observed_controls_json", sa.Text, server_default="[]"),
        sa.Column("error_text", sa.Text, server_default=""),
    )
    op.create_index("ix_canary_runs_framework", "canary_runs", ["framework"])
    op.create_index("ix_canary_runs_agent_id", "canary_runs", ["agent_id"])
    op.create_index("ix_canary_runs_started_at", "canary_runs", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_canary_runs_started_at", table_name="canary_runs")
    op.drop_index("ix_canary_runs_agent_id", table_name="canary_runs")
    op.drop_index("ix_canary_runs_framework", table_name="canary_runs")
    op.drop_table("canary_runs")
