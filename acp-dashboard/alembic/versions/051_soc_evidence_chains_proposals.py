"""AEGIS SOC persistence: evidence chains + meta-agent proposals (roadmap 0.3).

Revision ID: 051
Revises: 050
Create Date: 2026-10-21

Two tables mirroring the SOC agent's hash-chained JSONL artifacts so they
survive agent restarts, are queryable in the dashboard, carry HITL
decisions, and feed the self-evolving loop:

  soc_evidence_chains — one row per finalised EvidenceChain
                        (aegis/agents/shared/audit.py), idempotent on the
                        agent-side integrity_hash.
  soc_proposals       — one row per queued meta-agent proposal
                        (aegis/meta_agent/queue.py), with the HITL decision.

Idempotent inspect-and-guard pattern (matches 048, 049, 050).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "051"
down_revision: Union[str, None] = "050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    tables = set(insp.get_table_names())

    if "soc_evidence_chains" not in tables:
        op.create_table(
            "soc_evidence_chains",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("integrity_hash", sa.String(64), nullable=False),
            sa.Column("prev_hash", sa.String(64), nullable=True),
            sa.Column("agent_id", sa.String(128), nullable=True),
            sa.Column("agent_name", sa.String(255), nullable=True),
            sa.Column("bu", sa.String(64), nullable=True),
            sa.Column("alert_id", sa.String(128), nullable=True),
            sa.Column("investigated_by", sa.String(128), nullable=True),
            sa.Column("verdict", sa.String(32), nullable=True),
            sa.Column("confidence", sa.Float, nullable=True),
            sa.Column("specialists_json", sa.Text, nullable=True),
            sa.Column("action_types", sa.String(512), nullable=True),
            sa.Column("evidence_count", sa.Integer, nullable=True),
            sa.Column("governance_blocked", sa.Boolean, nullable=True),
            sa.Column("source", sa.String(32), nullable=True),
            sa.Column("chain_json", sa.Text, nullable=True),
            sa.Column("started_at", sa.DateTime, nullable=True),
            sa.Column("completed_at", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=True),
        )
        op.create_index("ix_soc_evidence_chains_integrity_hash", "soc_evidence_chains",
                        ["integrity_hash"], unique=True)
        for col in ("agent_id", "bu", "alert_id", "investigated_by", "verdict",
                    "governance_blocked", "source", "created_at"):
            op.create_index(f"ix_soc_evidence_chains_{col}", "soc_evidence_chains", [col])

    if "soc_proposals" not in tables:
        op.create_table(
            "soc_proposals",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("integrity_hash", sa.String(64), nullable=False),
            sa.Column("prev_hash", sa.String(64), nullable=True),
            sa.Column("agent_id", sa.String(128), nullable=True),
            sa.Column("agent_name", sa.String(255), nullable=True),
            sa.Column("bu", sa.String(64), nullable=True),
            sa.Column("proposal_id", sa.String(128), nullable=True),
            sa.Column("title", sa.String(512), nullable=True),
            sa.Column("target", sa.String(255), nullable=True),
            sa.Column("status", sa.String(32), nullable=True),
            sa.Column("validation_passed", sa.Boolean, nullable=True),
            sa.Column("proposal_json", sa.Text, nullable=True),
            sa.Column("validation_json", sa.Text, nullable=True),
            sa.Column("decided_by", sa.String(255), nullable=True),
            sa.Column("decided_at", sa.DateTime, nullable=True),
            sa.Column("rationale", sa.Text, nullable=True),
            sa.Column("source", sa.String(32), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=True),
        )
        op.create_index("ix_soc_proposals_integrity_hash", "soc_proposals",
                        ["integrity_hash"], unique=True)
        for col in ("agent_id", "bu", "proposal_id", "status", "source", "created_at"):
            op.create_index(f"ix_soc_proposals_{col}", "soc_proposals", [col])


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    tables = set(insp.get_table_names())
    if "soc_proposals" in tables:
        op.drop_table("soc_proposals")
    if "soc_evidence_chains" in tables:
        op.drop_table("soc_evidence_chains")
