"""EU AI Act Compliance Pack — Sprint 2 schema.

Revision ID: 044
Revises: 043
Create Date: 2026-04-30

Adds ``eu_ai_act_pack_exports`` — the audit trail of every pack zip the
platform has generated. Article 12 (record-keeping) requires ACP itself
to log this; an auditor will ask "show me every conformity pack you
exported for this agent" and we need to answer with row evidence.

Idempotent — same inspect()-and-guard pattern as 041, 042, 043.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "044"
down_revision: Union[str, None] = "043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "eu_ai_act_pack_exports" not in set(insp.get_table_names()):
        op.create_table(
            "eu_ai_act_pack_exports",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("agent_id", sa.String(128), nullable=False),
            sa.Column("filename", sa.String(256), nullable=False),
            sa.Column("file_size_bytes", sa.Integer, nullable=True),
            sa.Column("tier", sa.String(32), nullable=True),
            sa.Column("articles_included_json", sa.Text, nullable=True),
            sa.Column("scorecard_overall", sa.Float, nullable=True),
            sa.Column("audit_rows_included", sa.Integer, nullable=True),
            sa.Column("trace_rows_included", sa.Integer, nullable=True),
            sa.Column("incident_rows_included", sa.Integer, nullable=True),
            sa.Column("exported_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now()),
            sa.Column("exported_by", sa.String(128), nullable=True),
        )
        op.create_index(
            "ix_eu_ai_act_pack_exports_agent_id",
            "eu_ai_act_pack_exports",
            ["agent_id"],
        )
        op.create_index(
            "ix_eu_ai_act_pack_exports_exported_at",
            "eu_ai_act_pack_exports",
            ["exported_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "eu_ai_act_pack_exports" in set(insp.get_table_names()):
        op.drop_index("ix_eu_ai_act_pack_exports_exported_at",
                      table_name="eu_ai_act_pack_exports")
        op.drop_index("ix_eu_ai_act_pack_exports_agent_id",
                      table_name="eu_ai_act_pack_exports")
        op.drop_table("eu_ai_act_pack_exports")
