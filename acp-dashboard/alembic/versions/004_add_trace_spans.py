"""Add trace_spans table for deep execution traces + LLM prompt/response logging.

Revision ID: 004
Revises: 003
Create Date: 2026-04-11

Tables: trace_spans
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trace_spans",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("trace_id", sa.String(128), nullable=False, index=True),
        sa.Column("parent_id", sa.String(128), nullable=True),
        sa.Column("agent_id", sa.String(128), index=True, server_default=""),
        sa.Column("agent_name", sa.String(255), server_default=""),
        sa.Column("session_id", sa.String(128), index=True, server_default=""),
        sa.Column("bu", sa.String(64), index=True, server_default=""),
        sa.Column("process_name", sa.String(128), server_default=""),
        sa.Column("name", sa.String(255), server_default=""),
        sa.Column("span_type", sa.String(32), server_default=""),
        # LLM-specific
        sa.Column("llm_model", sa.String(128), server_default=""),
        sa.Column("llm_prompt", sa.Text, server_default=""),
        sa.Column("llm_response", sa.Text, server_default=""),
        sa.Column("prompt_tokens", sa.Integer, server_default="0"),
        sa.Column("completion_tokens", sa.Integer, server_default="0"),
        sa.Column("total_tokens", sa.Integer, server_default="0"),
        # General I/O
        sa.Column("input_json", sa.Text, server_default="{}"),
        sa.Column("output_json", sa.Text, server_default="{}"),
        sa.Column("status", sa.String(16), server_default="completed"),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("cost_usd", sa.Float, server_default="0"),
        sa.Column("duration_ms", sa.Float, server_default="0"),
        sa.Column("metadata_json", sa.Text, server_default="{}"),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now(), index=True),
        sa.Column("ended_at", sa.DateTime, nullable=True),
    )


def downgrade() -> None:
    op.drop_table("trace_spans")
