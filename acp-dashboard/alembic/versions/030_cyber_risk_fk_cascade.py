"""Add ON DELETE CASCADE FK constraints on cyber-risk child tables.

Revision ID: 030
Revises: 029
Create Date: 2026-04-26

v55.2 — `cyber_risk_history.agent_id` and `threat_detections.agent_id`
were created (in 027 + 028) with index but no foreign-key constraint.
Deleting an agent left orphan rows in both tables. This migration adds
explicit FKs with ON DELETE CASCADE so the orphans clean up
automatically.

PostgreSQL only (production target). SQLite is skipped because the
test fixtures (`Base.metadata.create_all`) don't enforce FK constraints
by default — adding them via ALTER on SQLite also requires table
rebuild, which alembic doesn't do cleanly. The constraint is enforced
where it matters (prod) and absent where it can't help (in-memory tests).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "030"
down_revision: Union[str, None] = "029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return  # see module docstring

    inspector = sa.inspect(bind)
    table_names = inspector.get_table_names()

    if "cyber_risk_history" in table_names:
        existing = {fk["name"] for fk in inspector.get_foreign_keys("cyber_risk_history")}
        if "fk_cyber_risk_history_agent" not in existing:
            op.create_foreign_key(
                "fk_cyber_risk_history_agent",
                "cyber_risk_history", "agents",
                ["agent_id"], ["id"],
                ondelete="CASCADE",
            )

    if "threat_detections" in table_names:
        existing = {fk["name"] for fk in inspector.get_foreign_keys("threat_detections")}
        if "fk_threat_detections_agent" not in existing:
            op.create_foreign_key(
                "fk_threat_detections_agent",
                "threat_detections", "agents",
                ["agent_id"], ["id"],
                ondelete="CASCADE",
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return

    inspector = sa.inspect(bind)
    table_names = inspector.get_table_names()

    if "threat_detections" in table_names:
        existing = {fk["name"] for fk in inspector.get_foreign_keys("threat_detections")}
        if "fk_threat_detections_agent" in existing:
            op.drop_constraint(
                "fk_threat_detections_agent", "threat_detections", type_="foreignkey",
            )

    if "cyber_risk_history" in table_names:
        existing = {fk["name"] for fk in inspector.get_foreign_keys("cyber_risk_history")}
        if "fk_cyber_risk_history_agent" in existing:
            op.drop_constraint(
                "fk_cyber_risk_history_agent", "cyber_risk_history", type_="foreignkey",
            )
