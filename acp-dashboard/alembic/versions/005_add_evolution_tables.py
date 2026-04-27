"""Add evolution_runs and evolution_variants tables.

Revision ID: 005
Revises: 004
Create Date: 2026-04-11

Tables: evolution_runs, evolution_variants
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evolution_runs",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), index=True, server_default=""),
        sa.Column("agent_name", sa.String(255), server_default=""),
        sa.Column("status", sa.String(32), server_default="pending"),
        sa.Column("trigger", sa.String(32), server_default="manual"),
        sa.Column("population_size", sa.Integer, server_default="10"),
        sa.Column("generations_target", sa.Integer, server_default="20"),
        sa.Column("generations_completed", sa.Integer, server_default="0"),
        sa.Column("variants_evaluated", sa.Integer, server_default="0"),
        sa.Column("safety_violations", sa.Integer, server_default="0"),
        sa.Column("best_fitness", sa.Float, server_default="0"),
        sa.Column("best_variant_id", sa.String(128), server_default=""),
        sa.Column("best_config_json", sa.Text, server_default="{}"),
        sa.Column("result_json", sa.Text, server_default="{}"),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime, nullable=True),
    )

    op.create_table(
        "evolution_variants",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("run_id", sa.String(128), nullable=False, index=True),
        sa.Column("variant_id", sa.String(64), server_default=""),
        sa.Column("generation", sa.Integer, server_default="0"),
        sa.Column("config_json", sa.Text, server_default="{}"),
        sa.Column("fitness", sa.Float, server_default="0"),
        sa.Column("is_safe", sa.Boolean, server_default=sa.text("true")),
        sa.Column("prompt_text", sa.Text, server_default=""),
        sa.Column("metadata_json", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("evolution_variants")
    op.drop_table("evolution_runs")
