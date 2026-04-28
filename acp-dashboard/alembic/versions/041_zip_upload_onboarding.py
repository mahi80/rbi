"""Zip-upload onboarding path (v60.1).

Revision ID: 041
Revises: 040
Create Date: 2026-04-28

Renumbered from 039 → 041 because PR #24 collided with our 038/039.
Chains off 040_sandbox_verify_pipeline (which itself chains off 039).

Adds the columns that let a developer onboard by uploading a zip instead
of pointing at a GitHub repo. Same pipeline downstream (apply_clone +
sandbox + customer pytest); the difference is no clone-from-remote and
no push-to-remote — instead, a downloadable patch bundle.

  * onboarding_requests.source_type             — "github" | "zip"
                                                   (default "github" so
                                                    existing rows stay valid)
  * onboarding_requests.uploaded_code_zip       — original upload bytes
  * onboarding_requests.uploaded_code_filename
  * onboarding_requests.patched_bundle_data     — generated patch bundle
                                                   bytes (zip of changed
                                                   files + .acp_patch.diff
                                                   + APPLY.md)
  * onboarding_requests.patched_bundle_filename
  * onboarding_requests.applied_confirmed_at    — set by the "I've applied
                                                   this" button on the
                                                   onboarding detail page

All columns nullable except source_type (defaulted at the schema level).
No data migration. Idempotent.

The new status value PATCH_READY reuses the existing String(32) status
column — no schema change for it.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "041"
down_revision: Union[str, None] = "040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    if "source_type" not in cols:
        op.add_column(
            "onboarding_requests",
            sa.Column("source_type", sa.String(16), nullable=True, server_default="github"),
        )
    if "uploaded_code_zip" not in cols:
        op.add_column("onboarding_requests", sa.Column("uploaded_code_zip", sa.LargeBinary, nullable=True))
    if "uploaded_code_filename" not in cols:
        op.add_column("onboarding_requests", sa.Column("uploaded_code_filename", sa.String(256), nullable=True))
    if "patched_bundle_data" not in cols:
        op.add_column("onboarding_requests", sa.Column("patched_bundle_data", sa.LargeBinary, nullable=True))
    if "patched_bundle_filename" not in cols:
        op.add_column("onboarding_requests", sa.Column("patched_bundle_filename", sa.String(256), nullable=True))
    if "applied_confirmed_at" not in cols:
        op.add_column("onboarding_requests", sa.Column("applied_confirmed_at", sa.DateTime, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("onboarding_requests")}
    for col in ("applied_confirmed_at", "patched_bundle_filename", "patched_bundle_data",
                "uploaded_code_filename", "uploaded_code_zip", "source_type"):
        if col in cols:
            op.drop_column("onboarding_requests", col)
