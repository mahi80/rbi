"""mascot_alerts.embedding_json — v58.5 semantic-memory column.

Revision ID: 034
Revises: 033
Create Date: 2026-04-26

Adds a nullable JSON-serialized embedding column to ``mascot_alerts``
so Q can answer "have we seen this before?" by recall over past alerts.

Why JSON (not pgvector) for now: the column is small (384 floats ≈ 3 KB
per row), the current volume is tens of alerts per day, and an in-Python
cosine over a 30-day buffer is sub-millisecond at this scale. Migrating
to pgvector is a v58.6+ task when the alert volume grows past ~10K rows.

Schema:
  * `embedding_json` — Text, nullable. Stores a JSON list of 384 floats
                       when populated by the embed-tick worker. NULL
                       until a worker tick reaches the row.
  * `embedding_model` — String(64), nullable. Records which model
                        produced the vector (e.g., "nomic-embed-text:v1.5",
                        "fallback-hash:v1") so we can re-embed on model
                        upgrade without surprise drift.

Idempotent: skips column add if already present (e.g., re-running the
migration in a recovery window).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "034"
down_revision: Union[str, None] = "033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("mascot_alerts")}
    if "embedding_json" not in cols:
        op.add_column(
            "mascot_alerts",
            sa.Column("embedding_json", sa.Text, nullable=True),
        )
    if "embedding_model" not in cols:
        op.add_column(
            "mascot_alerts",
            sa.Column("embedding_model", sa.String(64), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("mascot_alerts")}
    if "embedding_model" in cols:
        op.drop_column("mascot_alerts", "embedding_model")
    if "embedding_json" in cols:
        op.drop_column("mascot_alerts", "embedding_json")
