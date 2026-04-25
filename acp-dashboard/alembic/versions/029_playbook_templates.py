"""playbook_templates — Phase 4 of Cyber Risk dashboard section.

Revision ID: 029
Revises: 028
Create Date: 2026-04-25

Pre-wired AI-IR runbooks (agent compromise, MCP server compromise,
prompt-injection-driven leak, model poisoning). The library lives in
this table and is seeded from acp-dashboard/seed/cyber_playbooks.json
on first scheduler tick. Existing incidents table gets an FK column.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "029"
down_revision: Union[str, None] = "028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # v55.2 — idempotent guards. Inspector check before each DDL so
    # re-running on a populated DB is a no-op.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = inspector.get_table_names()

    if "playbook_templates" not in table_names:
        op.create_table(
            "playbook_templates",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("slug", sa.String(64), unique=True, nullable=False, index=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("atlas_technique", sa.String(32), default=""),
            sa.Column("severity_default", sa.String(8), default="P3"),
            sa.Column("description", sa.Text, default=""),
            sa.Column("steps_json", sa.Text, default="[]"),
            sa.Column("auto_actions_json", sa.Text, default="[]"),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "incidents" in table_names:
        existing_cols = {c["name"] for c in inspector.get_columns("incidents")}
        if "playbook_template_id" not in existing_cols:
            op.add_column(
                "incidents",
                sa.Column("playbook_template_id", sa.String(64), nullable=True),
            )
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("incidents")}
        if "ix_incidents_playbook_template_id" not in existing_indexes:
            op.create_index(
                "ix_incidents_playbook_template_id",
                "incidents",
                ["playbook_template_id"],
            )


def downgrade() -> None:
    op.drop_index("ix_incidents_playbook_template_id", table_name="incidents")
    op.drop_column("incidents", "playbook_template_id")
    op.drop_table("playbook_templates")
