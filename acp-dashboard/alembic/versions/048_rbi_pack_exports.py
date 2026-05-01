"""RBI FREE-AI Compliance Pack — export audit trail.

Revision ID: 048
Revises: 047
Create Date: 2026-05-01

Adds ``rbi_pack_exports`` — the audit trail of every quarterly RBI
FREE-AI conformance pack the platform has generated. RBI Rec 24
(AI audit framework) requires ACP itself to log evidence-pack
generation; an auditor / RBI inspector will ask "show me every
quarterly pack you exported" and we need to answer with row evidence.

Mirrors ``eu_ai_act_pack_exports`` (alembic 044). RBI packs are
**org-wide** (not per-agent), so this table has no `agent_id` column.

Idempotent — same inspect()-and-guard pattern as 044.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "048"
down_revision: Union[str, None] = "047"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "rbi_pack_exports" not in set(insp.get_table_names()):
        op.create_table(
            "rbi_pack_exports",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("quarter", sa.String(16), nullable=False),  # e.g. "2026Q1"
            sa.Column("filename", sa.String(256), nullable=False),
            sa.Column("file_size_bytes", sa.Integer, nullable=True),
            sa.Column("recs_included_json", sa.Text, nullable=True),
            sa.Column("agents_included", sa.Integer, nullable=True),
            sa.Column("incidents_included", sa.Integer, nullable=True),
            sa.Column("audit_rows_included", sa.Integer, nullable=True),
            sa.Column("conformance_score", sa.Float, nullable=True),
            sa.Column("exported_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now()),
            sa.Column("exported_by", sa.String(128), nullable=True),
        )
        op.create_index(
            "ix_rbi_pack_exports_quarter",
            "rbi_pack_exports",
            ["quarter"],
        )
        op.create_index(
            "ix_rbi_pack_exports_exported_at",
            "rbi_pack_exports",
            ["exported_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "rbi_pack_exports" in set(insp.get_table_names()):
        op.drop_index("ix_rbi_pack_exports_exported_at",
                      table_name="rbi_pack_exports")
        op.drop_index("ix_rbi_pack_exports_quarter",
                      table_name="rbi_pack_exports")
        op.drop_table("rbi_pack_exports")
