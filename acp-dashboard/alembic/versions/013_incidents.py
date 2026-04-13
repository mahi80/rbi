"""Add incidents table for P1-P4 severity tracking with SLA timers.

Revision ID: 013
Revises: 012
Create Date: 2026-04-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("incident_type", sa.String(64), nullable=True),
        sa.Column("severity", sa.String(4), nullable=True),
        sa.Column("agent_id", sa.String(128), nullable=True),
        sa.Column("agent_name", sa.String(255), server_default=""),
        sa.Column("bu", sa.String(64), server_default=""),
        sa.Column("title", sa.String(512), server_default=""),
        sa.Column("details", sa.Text, server_default=""),
        sa.Column("status", sa.String(32), server_default="OPEN"),
        sa.Column("assigned_to", sa.String(255), server_default=""),
        sa.Column("sla_target_minutes", sa.Integer, server_default="1440"),
        sa.Column("created_at", sa.DateTime, nullable=True, server_default=sa.func.now()),
        sa.Column("acknowledged_at", sa.DateTime, nullable=True),
        sa.Column("resolved_at", sa.DateTime, nullable=True),
        sa.Column("resolution_notes", sa.Text, server_default=""),
    )
    op.create_index("ix_incidents_severity", "incidents", ["severity"])
    op.create_index("ix_incidents_status", "incidents", ["status"])
    op.create_index("ix_incidents_agent_id", "incidents", ["agent_id"])
    op.create_index("ix_incidents_bu", "incidents", ["bu"])
    op.create_index("ix_incidents_created_at", "incidents", ["created_at"])


def downgrade() -> None:
    op.drop_table("incidents")
