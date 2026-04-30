"""EU AI Act Compliance Pack — Sprint 1 schema.

Revision ID: 043
Revises: 042
Create Date: 2026-04-30

Adds the columns + table needed for the EU AI Act risk classification
wizard and per-agent compliance scorecard. Sprint 2 will add pack-export
tracking; Sprint 3 will add Q chat grounding metadata.

Schema additions:

  * agents.eu_ai_act_risk_tier            — String(32), index, NULL = unclassified
  * agents.eu_ai_act_classification_json  — Text, the wizard answers + rationale

  * eu_ai_act_assessments                 — historical scorecard snapshots,
                                            one row per re-assessment

Idempotent — same inspect()-and-guard pattern as 041 and 042. Safe to run
on prod (where no tables exist yet for this feature, so guards no-op as
add) and on fresh DBs.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "043"
down_revision: Union[str, None] = "042"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    # ── agents — risk tier + classification snapshot ──────────────────
    agent_cols = {c["name"] for c in insp.get_columns("agents")}
    if "eu_ai_act_risk_tier" not in agent_cols:
        op.add_column(
            "agents",
            sa.Column("eu_ai_act_risk_tier", sa.String(32), nullable=True),
        )
        op.create_index(
            "ix_agents_eu_ai_act_risk_tier",
            "agents",
            ["eu_ai_act_risk_tier"],
        )
    if "eu_ai_act_classification_json" not in agent_cols:
        op.add_column(
            "agents",
            sa.Column("eu_ai_act_classification_json", sa.Text, nullable=True),
        )

    # ── eu_ai_act_assessments — historical scorecard snapshots ────────
    if "eu_ai_act_assessments" not in set(insp.get_table_names()):
        op.create_table(
            "eu_ai_act_assessments",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("agent_id", sa.String(128), nullable=False),
            sa.Column("tier", sa.String(32), nullable=False),
            sa.Column("overall_score", sa.Float, nullable=True),
            sa.Column("fully_satisfied_count", sa.Integer, nullable=True),
            sa.Column("applicable_count", sa.Integer, nullable=True),
            sa.Column("articles_json", sa.Text, nullable=True),
            sa.Column("gaps_json", sa.Text, nullable=True),
            sa.Column("assessed_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now()),
            sa.Column("assessed_by", sa.String(128), nullable=True),
        )
        op.create_index(
            "ix_eu_ai_act_assessments_agent_id",
            "eu_ai_act_assessments",
            ["agent_id"],
        )
        op.create_index(
            "ix_eu_ai_act_assessments_tier",
            "eu_ai_act_assessments",
            ["tier"],
        )
        op.create_index(
            "ix_eu_ai_act_assessments_assessed_at",
            "eu_ai_act_assessments",
            ["assessed_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "eu_ai_act_assessments" in set(insp.get_table_names()):
        op.drop_index("ix_eu_ai_act_assessments_assessed_at",
                      table_name="eu_ai_act_assessments")
        op.drop_index("ix_eu_ai_act_assessments_tier",
                      table_name="eu_ai_act_assessments")
        op.drop_index("ix_eu_ai_act_assessments_agent_id",
                      table_name="eu_ai_act_assessments")
        op.drop_table("eu_ai_act_assessments")

    agent_cols = {c["name"] for c in insp.get_columns("agents")}
    if "eu_ai_act_classification_json" in agent_cols:
        op.drop_column("agents", "eu_ai_act_classification_json")
    if "eu_ai_act_risk_tier" in agent_cols:
        # Index is auto-dropped with the column on Postgres, but be explicit
        # for safety on other dialects.
        try:
            op.drop_index("ix_agents_eu_ai_act_risk_tier", table_name="agents")
        except Exception:
            pass
        op.drop_column("agents", "eu_ai_act_risk_tier")
