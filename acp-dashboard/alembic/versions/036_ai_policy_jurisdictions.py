"""ai_policy.jurisdictions_json — multi-jurisdiction tagging.

Revision ID: 036
Revises: 035
Create Date: 2026-04-27

The AI policy artifact was India/RBI-tilted by default — the model's
docstring named "RBI FREE-AI Rec 14", the PDF cover page only cited RBI,
and Q's onboarding-advisor BLOCK message specifically said "RBI FREE-AI".
For multi-jurisdiction REs (e.g. an Indian bank with a UK branch, or an
EU subsidiary subject to the EU AI Act on top of RBI), the policy needs
to declare which regulator(s) it's aligned to.

`jurisdictions_json` is a JSON-encoded array of regulator codes:
    ["rbi_free_ai"]                → India-only (the previous default)
    ["eu_ai_act"]                  → EU AI Act
    ["uk_ai"]                      → UK AI Principles
    ["nist_ai_rmf"]                → US (NIST AI RMF)
    ["rbi_free_ai", "eu_ai_act"]   → Indian RE with an EU presence

Existing rows are backfilled with `["rbi_free_ai"]` so the prior
implicit default is preserved without behaviour change.

Idempotent: skips column add if already present.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "036"
down_revision: Union[str, None] = "035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("ai_policy")}
    if "jurisdictions_json" not in cols:
        op.add_column(
            "ai_policy",
            sa.Column("jurisdictions_json", sa.Text, nullable=True),
        )
    # Backfill existing rows with the prior implicit default. Safe to
    # re-run because the WHERE clause skips already-set rows.
    bind.execute(sa.text(
        "UPDATE ai_policy SET jurisdictions_json = '[\"rbi_free_ai\"]' "
        "WHERE jurisdictions_json IS NULL OR jurisdictions_json = ''"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("ai_policy")}
    if "jurisdictions_json" in cols:
        op.drop_column("ai_policy", "jurisdictions_json")
