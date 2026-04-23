"""mcp_server_trust — Q36 MCP Server Trust & Attestation.

Revision ID: 023
Revises: 022
Create Date: 2026-04-23

Per (agent_id, mcp_url) trust record. TLS fingerprint and tool manifest
hashes are pinned on first connection (TOFU); drift surfaces on the
/mcp-trust dashboard page for operator approval.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "023"
down_revision: Union[str, None] = "022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_server_trust",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=False, index=True),
        sa.Column("bu", sa.String(128), default="", index=True),
        sa.Column("mcp_url", sa.String(512), nullable=False),
        sa.Column("tls_fingerprint", sa.String(128), default=""),
        sa.Column("tool_manifest", sa.String(128), default=""),
        sa.Column("status", sa.String(16), default="pending", index=True),  # trusted | pending | drifted | blocked
        sa.Column("mode", sa.String(16), default="tofu"),  # strict | tofu | observe
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("approved_by", sa.String(255), default=""),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text, default=""),
    )
    op.create_index(
        "ux_mcp_server_trust_agent_url",
        "mcp_server_trust",
        ["agent_id", "mcp_url"],
        unique=True,
    )
    op.create_index("ix_mcp_server_trust_last_seen", "mcp_server_trust", ["last_seen_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_server_trust_last_seen", table_name="mcp_server_trust")
    op.drop_index("ux_mcp_server_trust_agent_url", table_name="mcp_server_trust")
    op.drop_table("mcp_server_trust")
