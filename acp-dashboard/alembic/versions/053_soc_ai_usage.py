"""AEGIS SOC persistence: AI services the network sensor saw in use (RBI FREE-AI Rec 23).

Revision ID: 053
Revises: 052
Create Date: 2026-10-22

One table mirroring AEGIS's discovered-AI-usage register (aegis/agents/ndr/ai_usage.py):
one row per (internal host, AI endpoint) found by TLS server name, with the service, the
register status (registered / approved / unapproved / unregistered), the system it belongs
to, first / last seen, connections and bytes uploaded. Upserted on (host, endpoint). The
/ai-registry page shows the unregistered and unapproved rows beside the onboarded register.

Idempotent inspect-and-guard pattern (matches 048–052).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "053"
down_revision: Union[str, None] = "052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    tables = set(insp.get_table_names())

    if "soc_ai_usage" not in tables:
        op.create_table(
            "soc_ai_usage",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("host", sa.String(128), nullable=False),
            sa.Column("endpoint", sa.String(255), nullable=False),
            sa.Column("provider", sa.String(64), nullable=True),
            sa.Column("service", sa.String(128), nullable=True),
            sa.Column("kind", sa.String(16), nullable=True),
            sa.Column("status", sa.String(16), nullable=True),
            sa.Column("system", sa.String(255), nullable=True),
            sa.Column("first_seen", sa.DateTime, nullable=True),
            sa.Column("last_seen", sa.DateTime, nullable=True),
            sa.Column("connections", sa.Integer, nullable=True),
            sa.Column("bytes_out", sa.BigInteger, nullable=True),
            sa.Column("agent_id", sa.String(128), nullable=True),
            sa.Column("agent_name", sa.String(255), nullable=True),
            sa.Column("source", sa.String(32), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=True),
            sa.Column("updated_at", sa.DateTime, nullable=True),
            sa.UniqueConstraint("host", "endpoint", name="uq_soc_ai_usage_host_endpoint"),
        )
        for col in ("host", "endpoint", "provider", "status", "last_seen", "agent_id", "source", "created_at"):
            op.create_index(f"ix_soc_ai_usage_{col}", "soc_ai_usage", [col])


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "soc_ai_usage" in set(insp.get_table_names()):
        op.drop_table("soc_ai_usage")
