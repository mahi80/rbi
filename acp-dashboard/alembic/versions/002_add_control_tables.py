"""Add control_status, compliance_scores, drift_snapshots, memories tables.

Revision ID: 002
Revises: 001
Create Date: 2026-04-07

Tables: control_status, compliance_scores, drift_snapshots, memories
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "control_status",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=False, index=True),
        sa.Column("control_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), server_default="active"),
        sa.Column("details_json", sa.Text, server_default="{}"),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "compliance_scores",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=False, index=True),
        sa.Column("framework", sa.String(64), nullable=False),
        sa.Column("score", sa.Float, server_default="0"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )

    op.create_table(
        "drift_snapshots",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=False, index=True),
        sa.Column("accuracy", sa.Float, server_default="0"),
        sa.Column("override_rate", sa.Float, server_default="0"),
        sa.Column("needs_retraining", sa.Boolean, server_default=sa.text("false")),
        sa.Column("alerts_json", sa.Text, server_default="[]"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )


    op.create_table(
        "memories",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("bu", sa.String(64), nullable=False, index=True),
        sa.Column("user_id", sa.String(128), index=True, server_default="system"),
        sa.Column("agent_name", sa.String(255), server_default=""),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("metadata_json", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )


def downgrade() -> None:
    op.drop_table("memories")
    op.drop_table("drift_snapshots")
    op.drop_table("compliance_scores")
    op.drop_table("control_status")
