"""AEGIS SOC persistence: enforcement receipts (roadmap 1.5 shadow comparison).

Revision ID: 052
Revises: 051
Create Date: 2026-10-21

One table mirroring the SOC agent's receipt log (aegis/agents/response/
receipts.py): every enforcement receipt the connector registry produced —
shadow "would have done", live, or log-only — upserted on receipt_id as it
moves through apply → renew → rollback / expired. The shadow-mode report
joins these with soc_evidence_chains and the approvals queue to decide which
action types are safe to flip live.

Idempotent inspect-and-guard pattern (matches 048–051).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "052"
down_revision: Union[str, None] = "051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    tables = set(insp.get_table_names())

    if "soc_action_receipts" not in tables:
        op.create_table(
            "soc_action_receipts",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("receipt_id", sa.String(64), nullable=False),
            sa.Column("agent_id", sa.String(128), nullable=True),
            sa.Column("agent_name", sa.String(255), nullable=True),
            sa.Column("bu", sa.String(64), nullable=True),
            sa.Column("connector", sa.String(64), nullable=True),
            sa.Column("action_type", sa.String(64), nullable=True),
            sa.Column("target", sa.String(512), nullable=True),
            sa.Column("idempotency_key", sa.String(64), nullable=True),
            sa.Column("status", sa.String(32), nullable=True),
            sa.Column("mode", sa.String(16), nullable=True),
            sa.Column("dry_run", sa.Boolean, nullable=True),
            sa.Column("alert_id", sa.String(128), nullable=True),
            sa.Column("approver", sa.String(255), nullable=True),
            sa.Column("applied_at", sa.DateTime, nullable=True),
            sa.Column("expires_at", sa.DateTime, nullable=True),
            sa.Column("rolled_back_at", sa.DateTime, nullable=True),
            sa.Column("renewals", sa.Integer, nullable=True),
            sa.Column("vendor_ref", sa.String(255), nullable=True),
            sa.Column("detail", sa.Text, nullable=True),
            sa.Column("error", sa.Text, nullable=True),
            sa.Column("events", sa.Integer, nullable=True),
            sa.Column("last_event", sa.String(32), nullable=True),
            sa.Column("source", sa.String(32), nullable=True),
            sa.Column("receipt_json", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=True),
            sa.Column("updated_at", sa.DateTime, nullable=True),
        )
        op.create_index("ix_soc_action_receipts_receipt_id", "soc_action_receipts",
                        ["receipt_id"], unique=True)
        for col in ("agent_id", "bu", "connector", "action_type", "status", "mode",
                    "alert_id", "applied_at", "source", "created_at"):
            op.create_index(f"ix_soc_action_receipts_{col}", "soc_action_receipts", [col])


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "soc_action_receipts" in set(insp.get_table_names()):
        op.drop_table("soc_action_receipts")
