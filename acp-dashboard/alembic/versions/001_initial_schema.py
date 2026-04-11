"""Initial schema — all 10 ACP Dashboard tables.

Revision ID: 001
Revises: None
Create Date: 2026-04-07

Tables: agents, approvals, audit_log, reviews, sessions,
        evaluations, global_policies, content_violations,
        notification_config, processes
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False, index=True),
        sa.Column("bu", sa.String(64), index=True),
        sa.Column("framework", sa.String(64)),
        sa.Column("endpoint", sa.String(512)),
        sa.Column("max_iterations", sa.Integer, default=15),
        sa.Column("cost_budget", sa.Float, default=1.0),
        sa.Column("token_budget", sa.Integer, default=50000),
        sa.Column("autonomy_tier", sa.String(16), default="TIER_2"),
        sa.Column("require_approval", sa.Boolean, default=True),
        sa.Column("webhook_url", sa.String(512), default=""),
        sa.Column("approval_timeout_hrs", sa.Integer, default=24),
        sa.Column("policies_json", sa.Text, default="[]"),
        sa.Column("is_workflow", sa.Boolean, default=False),
        sa.Column("sub_agents_json", sa.Text, default="[]"),
        sa.Column("status", sa.String(16), default="idle"),
        sa.Column("iterations", sa.Integer, default=0),
        sa.Column("cost_usd", sa.Float, default=0),
        sa.Column("token_count", sa.Integer, default=0),
        sa.Column("tool_calls", sa.Integer, default=0),
        sa.Column("override_rate", sa.Float, default=0),
        sa.Column("accuracy", sa.Float, default=0),
        sa.Column("pending_approvals", sa.Integer, default=0),
        sa.Column("last_heartbeat", sa.Float, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "approvals",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), index=True),
        sa.Column("agent_name", sa.String(255)),
        sa.Column("sub_agent_name", sa.String(255), default=""),
        sa.Column("bu", sa.String(64), index=True),
        sa.Column("action", sa.String(255)),
        sa.Column("args_json", sa.Text, default="{}"),
        sa.Column("tier", sa.String(16)),
        sa.Column("status", sa.String(16), default="pending", index=True),
        sa.Column("decided_by", sa.String(255), default=""),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.Column("reject_reason", sa.Text, default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), index=True),
        sa.Column("tool_name", sa.String(255)),
        sa.Column("bu", sa.String(64), index=True),
        sa.Column("user_role", sa.String(32)),
        sa.Column("allowed", sa.Boolean),
        sa.Column("reason", sa.Text, default=""),
        sa.Column("cost_usd", sa.Float, default=0),
        sa.Column("tokens", sa.Integer, default=0),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), index=True),
    )

    op.create_table(
        "reviews",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), index=True),
        sa.Column("agent_name", sa.String(255)),
        sa.Column("bu", sa.String(64), index=True),
        sa.Column("input_text", sa.Text),
        sa.Column("output_text", sa.Text),
        sa.Column("reasoning", sa.Text),
        sa.Column("confidence", sa.Float, default=0),
        sa.Column("feedback", sa.String(16), nullable=True),
        sa.Column("rating", sa.Integer, nullable=True),
        sa.Column("override_reason", sa.Text, default=""),
        sa.Column("reviewer", sa.String(255), default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(64), index=True),
        sa.Column("agent_name", sa.String(255)),
        sa.Column("bu", sa.String(64), index=True),
        sa.Column("status", sa.String(16), default="active"),
        sa.Column("iterations", sa.Integer, default=0),
        sa.Column("cost_usd", sa.Float, default=0),
        sa.Column("tokens_used", sa.Integer, default=0),
        sa.Column("tool_calls", sa.Integer, default=0),
        sa.Column("decisions_count", sa.Integer, default=0),
        sa.Column("override_rate", sa.Float, default=0),
        sa.Column("duration_sec", sa.Float, default=0),
        sa.Column("events_json", sa.Text, default="[]"),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime, nullable=True),
    )

    op.create_table(
        "evaluations",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("session_id", sa.String(128), nullable=True, index=True),
        sa.Column("agent_id", sa.String(128), nullable=True, index=True),
        sa.Column("agent_name", sa.String(255), default=""),
        sa.Column("evaluator_type", sa.String(32), default="llm_judge"),
        sa.Column("evaluator_name", sa.String(128), default=""),
        sa.Column("input_text", sa.Text, default=""),
        sa.Column("output_text", sa.Text, default=""),
        sa.Column("score", sa.Float, default=0.0),
        sa.Column("passed", sa.Boolean, default=True),
        sa.Column("rationale", sa.Text, default=""),
        sa.Column("metadata_json", sa.Text, default="{}"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "global_policies",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255)),
        sa.Column("description", sa.Text, default=""),
        sa.Column("pattern_type", sa.String(32), default="regex"),
        sa.Column("pattern", sa.Text),
        sa.Column("severity", sa.String(16), default="warning"),
        sa.Column("applies_to", sa.String(255), default="*"),
        sa.Column("enabled", sa.Boolean, default=True),
        sa.Column("is_default", sa.Boolean, default=False),
        sa.Column("category", sa.String(64), default="custom"),
        sa.Column("created_by", sa.String(255), default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "content_violations",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=True, index=True),
        sa.Column("agent_name", sa.String(255), default=""),
        sa.Column("session_id", sa.String(128), nullable=True),
        sa.Column("tool_name", sa.String(255), default=""),
        sa.Column("violation_type", sa.String(64), default=""),
        sa.Column("pattern_matched", sa.String(255), default=""),
        sa.Column("severity", sa.String(16), default="warning"),
        sa.Column("content_snippet", sa.Text, default=""),
        sa.Column("direction", sa.String(16), default="output"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "notification_config",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("slack_webhook_url", sa.String(512), default=""),
        sa.Column("teams_webhook_url", sa.String(512), default=""),
        sa.Column("telegram_bot_token", sa.String(255), default=""),
        sa.Column("telegram_chat_id", sa.String(64), default=""),
        sa.Column("smtp_host", sa.String(255), default=""),
        sa.Column("smtp_port", sa.Integer, default=587),
        sa.Column("smtp_user", sa.String(255), default=""),
        sa.Column("smtp_pass", sa.String(255), default=""),
        sa.Column("admin_email", sa.String(255), default=""),
        sa.Column("admin_phone", sa.String(32), default=""),
        sa.Column("cc_emails", sa.Text, default=""),
        sa.Column("business_hours_start", sa.Integer, default=9),
        sa.Column("business_hours_end", sa.Integer, default=18),
        sa.Column("business_hours_only", sa.Boolean, default=False),
        sa.Column("flag_off_hours", sa.Boolean, default=True),
        sa.Column("critical_channels", sa.String(255), default="dashboard,slack,email"),
        sa.Column("warning_channels", sa.String(255), default="dashboard,slack"),
    )

    op.create_table(
        "processes",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("agent_id", sa.String(128), index=True),
        sa.Column("agent_name", sa.String(255), default=""),
        sa.Column("bu", sa.String(128), index=True, default=""),
        sa.Column("status", sa.String(32), default="active"),
        sa.Column("tier", sa.String(16), default="TIER_2"),
        sa.Column("decisions_today", sa.Integer, default=0),
        sa.Column("pending_approvals", sa.Integer, default=0),
        sa.Column("override_rate", sa.Float, default=0.0),
        sa.Column("cost_today", sa.Float, default=0.0),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("processes")
    op.drop_table("notification_config")
    op.drop_table("content_violations")
    op.drop_table("global_policies")
    op.drop_table("evaluations")
    op.drop_table("sessions")
    op.drop_table("reviews")
    op.drop_table("audit_log")
    op.drop_table("approvals")
    op.drop_table("agents")
