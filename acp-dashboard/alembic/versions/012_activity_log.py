"""Add activity_log table for comprehensive CISO-grade audit trail.

Revision ID: 012
Revises: 011
Create Date: 2026-04-13

Immutable append-only table tracking every dashboard action:
WHO (actor_email, actor_role, actor_ip) did WHAT (action, resource_type, resource_id)
WHEN (timestamp) with CONTEXT (details_json, severity, bu).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "012"
down_revision: Union[str, None] = "011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "activity_log",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("timestamp", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(128), server_default=""),
        sa.Column("actor_email", sa.String(255), server_default=""),
        sa.Column("actor_role", sa.String(32), server_default=""),
        sa.Column("actor_ip", sa.String(45), server_default=""),
        sa.Column("details_json", sa.Text, server_default="{}"),
        sa.Column("severity", sa.String(16), server_default="INFO"),
        sa.Column("bu", sa.String(64), server_default=""),
    )
    op.create_index("ix_activity_log_timestamp", "activity_log", ["timestamp"])
    op.create_index("ix_activity_log_action", "activity_log", ["action"])
    op.create_index("ix_activity_log_resource_type", "activity_log", ["resource_type"])
    op.create_index("ix_activity_log_actor_email", "activity_log", ["actor_email"])
    op.create_index("ix_activity_log_severity", "activity_log", ["severity"])


def downgrade() -> None:
    op.drop_table("activity_log")
