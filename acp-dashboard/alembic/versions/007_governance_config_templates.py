"""Add governance_config_json, agent_code, linked_template_id to agents + governance_templates table.

Revision ID: 007
Revises: 006
Create Date: 2026-04-12

Adds per-agent governance configuration (36 active controls, Q1-Q36), unique agent codes,
template linkage, and the governance_templates repository table.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── New columns on agents table ──
    op.add_column("agents", sa.Column("governance_config_json", sa.Text, server_default="{}"))
    op.add_column("agents", sa.Column("agent_code", sa.String(32), nullable=True))
    op.add_column("agents", sa.Column("linked_template_id", sa.String(32), nullable=True))

    # ── Indexes on agents ──
    op.create_unique_constraint("uq_agents_agent_code", "agents", ["agent_code"])
    op.create_index("ix_agents_agent_code", "agents", ["agent_code"])
    op.create_index("ix_agents_linked_template_id", "agents", ["linked_template_id"])

    # ── Governance Templates table ──
    op.create_table(
        "governance_templates",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, server_default=""),
        sa.Column("category", sa.String(64), server_default="custom"),
        sa.Column("config_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("is_builtin", sa.Boolean, server_default="false"),
        sa.Column("created_by", sa.String(255), server_default=""),
        sa.Column("created_at", sa.DateTime, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime, server_default=sa.text("NOW()")),
    )
    op.create_index("ix_governance_templates_category", "governance_templates", ["category"])
    op.create_index("ix_governance_templates_is_builtin", "governance_templates", ["is_builtin"])


def downgrade() -> None:
    op.drop_index("ix_governance_templates_is_builtin")
    op.drop_index("ix_governance_templates_category")
    op.drop_table("governance_templates")
    op.drop_index("ix_agents_linked_template_id", "agents")
    op.drop_index("ix_agents_agent_code", "agents")
    op.drop_constraint("uq_agents_agent_code", "agents", type_="unique")
    op.drop_column("agents", "linked_template_id")
    op.drop_column("agents", "agent_code")
    op.drop_column("agents", "governance_config_json")
