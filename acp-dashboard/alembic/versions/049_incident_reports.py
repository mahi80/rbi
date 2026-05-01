"""CERT-In incident-report audit trail (Day 2 of FM Sitharaman work stream).

Revision ID: 049
Revises: 048
Create Date: 2026-05-01

Adds ``incident_reports`` — one row per dispatch attempt to a regulator
endpoint (CERT-In is the primary target; the table is regulator-agnostic
so it can also log RBI / SEBI / IRDAI dispatches in future). Closes the
"act" half of the FM's "identify and act" framing — every material
incident's dispatch attempt is auditable.

Idempotent inspect-and-guard pattern (matches 044, 048).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "049"
down_revision: Union[str, None] = "048"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "incident_reports" not in set(insp.get_table_names()):
        op.create_table(
            "incident_reports",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("incident_id", sa.String(64), nullable=False),
            # Where we tried to send. We hash the URL (sha256 truncated)
            # not the raw URL itself — webhook URLs may carry secret tokens
            # in path/query and we don't want them in an unindexed audit
            # column. Operator looks at the env var if they need the raw URL.
            sa.Column("regulator", sa.String(32), nullable=False),  # cert_in / rbi / sebi / irdai
            sa.Column("webhook_hash", sa.String(64), nullable=True),
            sa.Column("status", sa.String(16), nullable=False),
            # success | failed | skipped_no_webhook | skipped_below_threshold
            sa.Column("http_status", sa.Integer, nullable=True),
            sa.Column("response_excerpt", sa.Text, nullable=True),
            sa.Column("payload_json", sa.Text, nullable=True),
            sa.Column("error_excerpt", sa.Text, nullable=True),
            sa.Column("dispatched_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now()),
            sa.Column("dispatched_by", sa.String(128), nullable=True),
        )
        op.create_index(
            "ix_incident_reports_incident_id",
            "incident_reports",
            ["incident_id"],
        )
        op.create_index(
            "ix_incident_reports_regulator",
            "incident_reports",
            ["regulator"],
        )
        op.create_index(
            "ix_incident_reports_dispatched_at",
            "incident_reports",
            ["dispatched_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "incident_reports" in set(insp.get_table_names()):
        op.drop_index("ix_incident_reports_dispatched_at",
                      table_name="incident_reports")
        op.drop_index("ix_incident_reports_regulator",
                      table_name="incident_reports")
        op.drop_index("ix_incident_reports_incident_id",
                      table_name="incident_reports")
        op.drop_table("incident_reports")
