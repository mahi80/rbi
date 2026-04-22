"""agents.agent_code — partial UNIQUE index to prevent duplicate registrations.

Revision ID: 018
Revises: 017
Create Date: 2026-04-22

Why: onboarding + heartbeat can both create agent rows keyed on agent_code.
If two flows race, or if an operator re-submits onboarding after deleting
the agent row, duplicates with the same agent_code can appear — at which
point every downstream query that filters by agent_code becomes
ambiguous and identity-match fallbacks (see sandbox_runner.py:637 v14
gotcha) surface audit data from both rows.

Approach: partial UNIQUE index on ``agents.agent_code`` limited to rows
where agent_code is populated. NULL and empty stay allowed so existing
legacy rows with no code don't block the migration.

If existing duplicates exist at migration time, the CREATE INDEX will
raise — the operator then dedupes (keeping the newest row) and re-runs.
That is intended: silently dropping the older row would lose audit
lineage.
"""
from typing import Sequence, Union

from alembic import op


revision: str = "018"
down_revision: Union[str, None] = "017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_agents_agent_code_nonempty "
        "ON agents (agent_code) "
        "WHERE agent_code IS NOT NULL AND agent_code <> ''"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ux_agents_agent_code_nonempty")
