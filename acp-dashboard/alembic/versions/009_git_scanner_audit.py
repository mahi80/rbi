"""Add git provider, scanner, budget, criticality fields + onboarding_audit_trail table.

Revision ID: 009
Revises: 008
Create Date: 2026-04-12

Wires scanner + apply into onboarding, adds workflow budget management,
criticality levels, and immutable compliance audit trail.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── New columns on onboarding_requests ──
    # Git provider
    op.add_column("onboarding_requests", sa.Column("git_provider", sa.String(32), server_default=""))
    op.add_column("onboarding_requests", sa.Column("git_branch", sa.String(128), server_default="main"))
    op.add_column("onboarding_requests", sa.Column("git_token_encrypted", sa.Text, server_default=""))
    # Scanner status
    op.add_column("onboarding_requests", sa.Column("scan_status", sa.String(32), server_default=""))
    op.add_column("onboarding_requests", sa.Column("scan_error", sa.Text, server_default=""))
    # Budget & criticality
    op.add_column("onboarding_requests", sa.Column("criticality", sa.String(16), server_default="STANDARD"))
    op.add_column("onboarding_requests", sa.Column("workflow_budget_usd", sa.Float, server_default="50.0"))
    op.add_column("onboarding_requests", sa.Column("per_million_tokens_usd", sa.Float, server_default="3.0"))
    op.add_column("onboarding_requests", sa.Column("budget_extendable", sa.Boolean, server_default="true"))
    op.add_column("onboarding_requests", sa.Column("budget_extension_limit_usd", sa.Float, server_default="200.0"))

    # ── Onboarding audit trail table (immutable) ──
    op.create_table(
        "onboarding_audit_trail",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("request_id", sa.String(32), nullable=False, index=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("actor_email", sa.String(255)),
        sa.Column("actor_role", sa.String(32)),
        sa.Column("actor_provider", sa.String(32)),
        sa.Column("timestamp", sa.DateTime, server_default=sa.text("NOW()"), nullable=False),
        sa.Column("details_json", sa.Text, server_default="{}"),
        sa.Column("comments", sa.Text, server_default=""),
        sa.Column("ip_address", sa.String(45), server_default=""),
        sa.Column("metadata_json", sa.Text, server_default="{}"),
    )
    op.create_index("ix_onb_audit_request_id", "onboarding_audit_trail", ["request_id"])
    op.create_index("ix_onb_audit_action", "onboarding_audit_trail", ["action"])
    op.create_index("ix_onb_audit_timestamp", "onboarding_audit_trail", ["timestamp"])


def downgrade() -> None:
    op.drop_index("ix_onb_audit_timestamp")
    op.drop_index("ix_onb_audit_action")
    op.drop_index("ix_onb_audit_request_id")
    op.drop_table("onboarding_audit_trail")
    op.drop_column("onboarding_requests", "budget_extension_limit_usd")
    op.drop_column("onboarding_requests", "budget_extendable")
    op.drop_column("onboarding_requests", "per_million_tokens_usd")
    op.drop_column("onboarding_requests", "workflow_budget_usd")
    op.drop_column("onboarding_requests", "criticality")
    op.drop_column("onboarding_requests", "scan_error")
    op.drop_column("onboarding_requests", "scan_status")
    op.drop_column("onboarding_requests", "git_token_encrypted")
    op.drop_column("onboarding_requests", "git_branch")
    op.drop_column("onboarding_requests", "git_provider")
