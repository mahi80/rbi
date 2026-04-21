"""sandbox_test_runs + sandbox_probe_results for the sandbox integration-test runner.

Revision ID: 016
Revises: 015
Create Date: 2026-04-21

Stores results of the sandbox-runner jobs that fire on CIO approval:
  - sandbox_test_runs: one row per job (clone → build → run → teardown)
  - sandbox_probe_results: one row per probe executed in that job
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "016"
down_revision: Union[str, None] = "015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sandbox_test_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), index=True),
        sa.Column("agent_code", sa.String(32), index=True),
        sa.Column("branch", sa.String(128), server_default=""),
        sa.Column("commit_sha", sa.String(64), server_default=""),
        sa.Column("image_tag", sa.String(128), server_default=""),
        sa.Column("status", sa.String(16), server_default="pending", index=True),  # pending/running/completed/failed
        sa.Column("trigger_reason", sa.String(64), server_default="cio_approve"),  # cio_approve/manual/sdk_upgrade
        sa.Column("total_probes", sa.Integer, server_default="0"),
        sa.Column("passed_probes", sa.Integer, server_default="0"),
        sa.Column("failed_probes", sa.Integer, server_default="0"),
        sa.Column("skipped_probes", sa.Integer, server_default="0"),
        sa.Column("error", sa.Text, server_default=""),
        sa.Column("log_excerpt", sa.Text, server_default=""),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime, nullable=True),
    )

    op.create_table(
        "sandbox_probe_results",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(64), index=True),
        sa.Column("control_id", sa.String(8), index=True),  # Q1, Q29, etc
        sa.Column("probe_name", sa.String(128)),
        sa.Column("status", sa.String(16), server_default="pending"),  # pending/running/pass/fail/skipped/timeout
        sa.Column("expected", sa.Text, server_default=""),
        sa.Column("observed", sa.Text, server_default=""),
        sa.Column("evidence_json", sa.Text, server_default="{}"),
        sa.Column("duration_ms", sa.Integer, server_default="0"),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime, nullable=True),
    )


def downgrade() -> None:
    op.drop_table("sandbox_probe_results")
    op.drop_table("sandbox_test_runs")
