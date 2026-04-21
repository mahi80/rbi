"""Add span_type, framework, duration_ms to audit_log.

Revision ID: 015
Revises: 014
Create Date: 2026-04-21

These columns are populated by the SDK reporter and the Copilot Studio
telemetry webhook. Enables:
  - Distinguishing tool_call / hitl_pause / llm_call rows in the Audit Log
    (the Q22 SLA control uses this to exclude HITL pauses from the error
    budget).
  - Filtering the dashboard by framework (crewai / langgraph / bedrock_agents
    / mcp / a2a / openai_agents / mlflow / copilot_studio).
  - Showing per-event duration alongside cost + tokens.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "015"
down_revision: Union[str, None] = "014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("audit_log", sa.Column("span_type", sa.String(32), server_default="tool_call"))
    op.add_column("audit_log", sa.Column("framework", sa.String(32), server_default=""))
    op.add_column("audit_log", sa.Column("duration_ms", sa.Integer, server_default="0"))
    op.create_index("ix_audit_log_span_type", "audit_log", ["span_type"])
    op.create_index("ix_audit_log_framework", "audit_log", ["framework"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_framework", table_name="audit_log")
    op.drop_index("ix_audit_log_span_type", table_name="audit_log")
    op.drop_column("audit_log", "duration_ms")
    op.drop_column("audit_log", "framework")
    op.drop_column("audit_log", "span_type")
