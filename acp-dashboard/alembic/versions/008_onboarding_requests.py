"""Add onboarding_requests table for self-service agent registration with 2-level approval.

Revision ID: 008
Revises: 007
Create Date: 2026-04-12

Developer submits → BU Head approves → CIO approves → Agent registered.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "onboarding_requests",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("status", sa.String(32), server_default="DRAFT", index=True),
        sa.Column("submitted_by", sa.String(255), index=True),
        sa.Column("submitted_at", sa.DateTime, nullable=True),
        sa.Column("bu_name", sa.String(128), index=True),
        sa.Column("process_name", sa.String(128)),
        sa.Column("subprocess_name", sa.String(128)),
        sa.Column("agent_code", sa.String(32)),
        sa.Column("agent_name", sa.String(255)),
        sa.Column("agent_description", sa.Text, server_default=""),
        sa.Column("framework", sa.String(64)),
        sa.Column("repo_url", sa.String(512), server_default=""),
        sa.Column("endpoint", sa.String(512), server_default=""),
        sa.Column("risk_level", sa.String(16), server_default="MEDIUM"),
        sa.Column("risk_justification", sa.Text, server_default=""),
        sa.Column("template_id", sa.String(32), nullable=True),
        sa.Column("governance_config_json", sa.Text, server_default="{}"),
        sa.Column("sub_agents_json", sa.Text, server_default="[]"),
        sa.Column("scan_report_json", sa.Text, server_default="{}"),
        sa.Column("setup_instructions", sa.Text, server_default=""),
        sa.Column("bu_reviewer", sa.String(255), nullable=True),
        sa.Column("bu_review_at", sa.DateTime, nullable=True),
        sa.Column("bu_comments", sa.Text, server_default=""),
        sa.Column("cio_reviewer", sa.String(255), nullable=True),
        sa.Column("cio_review_at", sa.DateTime, nullable=True),
        sa.Column("cio_comments", sa.Text, server_default=""),
        sa.Column("agent_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime, server_default=sa.text("NOW()")),
    )


def downgrade() -> None:
    op.drop_table("onboarding_requests")
