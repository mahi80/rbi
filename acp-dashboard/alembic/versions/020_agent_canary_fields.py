"""agents.canary_enabled + agents.last_canary_at — in-container APScheduler support.

Revision ID: 020
Revises: 019
Create Date: 2026-04-22

Replaces the host-side cron canary runner with an APScheduler job that lives
inside the acp-google container. The scheduler auto-discovers every registered
agent (per framework), rotates through one per tick on oldest last_canary_at
first, and writes canary_runs rows. These two columns are the state store for
that rotation + the per-agent opt-in.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "020"
down_revision: Union[str, None] = "019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("canary_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_agents_canary_enabled", "agents", ["canary_enabled"])
    op.add_column(
        "agents",
        sa.Column("last_canary_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agents", "last_canary_at")
    op.drop_index("ix_agents_canary_enabled", table_name="agents")
    op.drop_column("agents", "canary_enabled")
