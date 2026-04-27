"""Add rbi_compliance_items, redteam_runs, api_access_log tables.

Revision ID: 003
Revises: 002
Create Date: 2026-04-11

Tables: rbi_compliance_items, redteam_runs, api_access_log
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rbi_compliance_items",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("recommendation", sa.String(8), nullable=False, index=True),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("description", sa.Text, server_default=""),
        sa.Column("status", sa.String(32), server_default="not_started"),
        sa.Column("evidence_text", sa.Text, server_default=""),
        sa.Column("evidence_url", sa.String(512), server_default=""),
        sa.Column("owner", sa.String(128), server_default=""),
        sa.Column("reviewed_by", sa.String(128), server_default=""),
        sa.Column("reviewed_at", sa.DateTime, nullable=True),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "redteam_runs",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), index=True, server_default=""),
        sa.Column("agent_name", sa.String(255), server_default=""),
        sa.Column("attack_type", sa.String(64), server_default=""),
        sa.Column("attack_name", sa.String(255), server_default=""),
        sa.Column("passed", sa.Boolean, server_default=sa.text("true")),
        sa.Column("severity", sa.String(16), server_default="low"),
        sa.Column("cvss_score", sa.Float, server_default="0"),
        sa.Column("details", sa.Text, server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )

    op.create_table(
        "api_access_log",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("endpoint", sa.String(255), nullable=False),
        sa.Column("client_ip", sa.String(64), server_default=""),
        sa.Column("key_hint", sa.String(16), server_default=""),
        sa.Column("status", sa.String(16), server_default="ok"),
        sa.Column("agent_id", sa.String(128), server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )


def downgrade() -> None:
    op.drop_table("api_access_log")
    op.drop_table("redteam_runs")
    op.drop_table("rbi_compliance_items")
