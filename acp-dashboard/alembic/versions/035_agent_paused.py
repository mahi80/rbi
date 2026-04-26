"""agents.paused_at + paused_reason + paused_by — v59.5 auto-pause columns.

Revision ID: 035
Revises: 034
Create Date: 2026-04-27

When the v59.5 Threat-Impact Detector matches a CRITICAL advisory against
a running agent (and the operator has set ACP_THREAT_AUTO_PAUSE=1), Q
auto-pauses the agent. Pause state lives on AgentModel as three nullable
columns so the read path (heartbeat reject + dashboard banner) is cheap
(no join to a separate pauses table).

Schema:
  * `paused_at`     — DateTime, nullable. NULL = agent is active. A
                      timestamp = pause start time.
  * `paused_reason` — Text, nullable. Operator-readable explanation
                      (advisory ID + match reason). Surfaces in the UI
                      banner and in the 423 response body.
  * `paused_by`     — String(64), nullable. Actor identifier:
                      ``system:threat_impact`` for auto-pause; operator
                      email for manual pauses (future).

Idempotent: skips column add if already present.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "035"
down_revision: Union[str, None] = "034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("agents")}
    if "paused_at" not in cols:
        op.add_column("agents", sa.Column("paused_at", sa.DateTime, nullable=True))
    if "paused_reason" not in cols:
        op.add_column("agents", sa.Column("paused_reason", sa.Text, nullable=True))
    if "paused_by" not in cols:
        op.add_column("agents", sa.Column("paused_by", sa.String(64), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("agents")}
    if "paused_by" in cols:
        op.drop_column("agents", "paused_by")
    if "paused_reason" in cols:
        op.drop_column("agents", "paused_reason")
    if "paused_at" in cols:
        op.drop_column("agents", "paused_at")
