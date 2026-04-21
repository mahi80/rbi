"""sandbox isolation — is_test_agent on agents + sandbox_run_id on audit_log.

Revision ID: 017
Revises: 016
Create Date: 2026-04-22

Establishes strict separation between production governance data and
sandbox/simulation data:

  - agents.is_test_agent — boolean flag. Production views (/api/agents,
    /api/controls, /api/audit) exclude rows where is_test_agent=true by
    default. Simulation page opts in via ?include_test=true.
  - audit_log.sandbox_run_id — nullable FK-ish reference to sandbox_test_runs.id.
    Rows written as a side-effect of a sandbox run (DinD probes against a real
    agent) are tagged so the Audit page can filter them out.

Data migration: the two currently-existing sandbox rows (sandbox-smoke and
sandbox-fulllib, identified by name prefix 'sandbox-' or agent_code 'SMK-')
are flagged automatically so the filter is immediately effective.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "017"
down_revision: Union[str, None] = "016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column(
            "is_test_agent",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index("ix_agents_is_test_agent", "agents", ["is_test_agent"])

    op.add_column(
        "audit_log",
        sa.Column("sandbox_run_id", sa.String(64), nullable=True),
    )
    op.create_index(
        "ix_audit_log_sandbox_run_id",
        "audit_log",
        ["sandbox_run_id"],
    )

    # Flag the two well-known sandbox agents so the filter is immediately
    # effective against the current DB state. Safe if they don't exist (no-op).
    op.execute(
        "UPDATE agents SET is_test_agent = true "
        "WHERE name LIKE 'sandbox-%' OR agent_code LIKE 'SMK-%'"
    )


def downgrade() -> None:
    op.drop_index("ix_audit_log_sandbox_run_id", table_name="audit_log")
    op.drop_column("audit_log", "sandbox_run_id")

    op.drop_index("ix_agents_is_test_agent", table_name="agents")
    op.drop_column("agents", "is_test_agent")
