"""sandbox-verify-then-PR pipeline columns (v60).

Revision ID: 040
Revises: 039
Create Date: 2026-04-28

Renumbered from 038 → 040 because PR #24 (v59.6 → v60.0) merged to main
with its own 038/039 migrations while this work was open. Chained off
039_mascot_genome_persona_refresh now.

Additive schema changes for the sandbox-verify-then-PR onboarding flow:

  * onboarding_requests.pr_url           — PR opened against customer's repo
  * onboarding_requests.pipeline_run_id  — soft-link to sandbox_test_runs.id
                                            for the verification run
  * onboarding_requests.last_error       — surfaced on SANDBOX_FAILED /
                                            PR_CREATE_FAILED for the dashboard
  * sandbox_probe_results.probe_kind     — "acp" (default, for the 30-probe
                                            library) or "customer_pytest" for
                                            tests sourced from customer's
                                            pytest suite
  * sandbox_probe_results.control_id     — widened String(8) → String(32) so
                                            the "CUSTOMER_PYTEST" sentinel
                                            fits without truncation

All columns nullable. No data migration. Idempotent.

The new onboarding-request status values (SANDBOX_VERIFYING / SANDBOX_FAILED /
PR_OPEN / PR_CREATE_FAILED) reuse the existing String(32) status column —
no schema change needed for those.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "040"
down_revision: Union[str, None] = "039"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    onb_cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    if "pr_url" not in onb_cols:
        op.add_column("onboarding_requests", sa.Column("pr_url", sa.String(512), nullable=True))
    if "pipeline_run_id" not in onb_cols:
        op.add_column("onboarding_requests", sa.Column("pipeline_run_id", sa.String(64), nullable=True))
    if "last_error" not in onb_cols:
        op.add_column("onboarding_requests", sa.Column("last_error", sa.Text, nullable=True))

    probe_cols = {c["name"] for c in insp.get_columns("sandbox_probe_results")}
    if "probe_kind" not in probe_cols:
        op.add_column(
            "sandbox_probe_results",
            sa.Column("probe_kind", sa.String(32), nullable=True, server_default="acp"),
        )

    # Widen control_id from String(8) → String(32) so the CUSTOMER_PYTEST
    # sentinel fits. Postgres handles this without rewriting rows when the
    # new length >= old length. SQLite ignores varchar bounds at the engine
    # level — the alter is a no-op there but harmless.
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "sandbox_probe_results", "control_id",
            existing_type=sa.String(8),
            type_=sa.String(32),
            existing_nullable=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    probe_cols = {c["name"] for c in insp.get_columns("sandbox_probe_results")}
    if "probe_kind" in probe_cols:
        op.drop_column("sandbox_probe_results", "probe_kind")
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "sandbox_probe_results", "control_id",
            existing_type=sa.String(32),
            type_=sa.String(8),
            existing_nullable=True,
        )

    onb_cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    if "last_error" in onb_cols:
        op.drop_column("onboarding_requests", "last_error")
    if "pipeline_run_id" in onb_cols:
        op.drop_column("onboarding_requests", "pipeline_run_id")
    if "pr_url" in onb_cols:
        op.drop_column("onboarding_requests", "pr_url")
