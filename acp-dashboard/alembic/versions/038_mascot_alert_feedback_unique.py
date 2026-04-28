"""mascot_alert_feedback — UNIQUE(alert_id, event_type).

Revision ID: 038
Revises: 037
Create Date: 2026-04-28

Closes a race in `mascot_feedback.record_feedback()`: the previous
check-then-insert sequence let two concurrent operator clicks (double-tap
on the Watch tab, or a frontend retry) both pass the existence check and
land two feedback rows for the same (alert_id, event_type), inflating the
RewardModel signal count.

This migration:
  * de-duplicates any existing rows, keeping the oldest (lowest id)
  * adds a UNIQUE constraint on (alert_id, event_type)

`mascot_feedback.record_feedback()` is then rewritten to use Postgres
`INSERT ... ON CONFLICT DO NOTHING`. The SQLite path keeps its current
check-then-insert (test fixtures use SQLite; concurrent inserts there are
not a real-world hazard).

Idempotent: skips both dedup and constraint creation if the constraint is
already present.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "038"
down_revision: Union[str, None] = "037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CONSTRAINT_NAME = "uq_mascot_alert_feedback_alert_event"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "mascot_alert_feedback" not in inspector.get_table_names():
        # 031 hasn't run on this DB — nothing to do; whoever runs 031
        # later will see a fresh table without dupes anyway.
        return

    existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("mascot_alert_feedback")}
    if _CONSTRAINT_NAME in existing_uqs:
        return

    if bind.dialect.name == "postgresql":
        # Keep the oldest row per (alert_id, event_type). Lower id =
        # earlier row (record_feedback assigns `maf_<uuid4hex16>`, but
        # within a single dup race the earlier insert lands first and
        # session.flush guarantees its id sorts before the loser's).
        bind.execute(sa.text(
            "DELETE FROM mascot_alert_feedback a "
            "USING mascot_alert_feedback b "
            "WHERE a.id > b.id "
            "  AND a.alert_id = b.alert_id "
            "  AND a.event_type = b.event_type"
        ))
        op.create_unique_constraint(
            _CONSTRAINT_NAME,
            "mascot_alert_feedback",
            ["alert_id", "event_type"],
        )
    else:
        # SQLite: dedup via correlated subquery, then add the constraint
        # via batch_alter_table (SQLite doesn't support ADD CONSTRAINT).
        bind.execute(sa.text(
            "DELETE FROM mascot_alert_feedback "
            "WHERE id NOT IN ("
            "  SELECT MIN(id) FROM mascot_alert_feedback "
            "  GROUP BY alert_id, event_type"
            ")"
        ))
        with op.batch_alter_table("mascot_alert_feedback") as batch:
            batch.create_unique_constraint(
                _CONSTRAINT_NAME,
                ["alert_id", "event_type"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "mascot_alert_feedback" not in inspector.get_table_names():
        return
    existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("mascot_alert_feedback")}
    if _CONSTRAINT_NAME not in existing_uqs:
        return
    if bind.dialect.name == "postgresql":
        op.drop_constraint(
            _CONSTRAINT_NAME, "mascot_alert_feedback", type_="unique",
        )
    else:
        with op.batch_alter_table("mascot_alert_feedback") as batch:
            batch.drop_constraint(_CONSTRAINT_NAME, type_="unique")
