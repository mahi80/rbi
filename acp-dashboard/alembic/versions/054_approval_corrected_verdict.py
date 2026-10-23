"""add corrected_verdict to approvals — the analyst-correction label for the retrain loop

A rejected HITL action can now carry the verdict the analyst says it should have been.
That corrected verdict flows to the dataset feed (``/api/soc/dataset``) and becomes a
``human_corrected`` training label, so the loop learns the right answer on a reject
instead of only dropping the row.

Revision ID: 054
Revises: 053
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "054"
down_revision: Union[str, None] = "053"
branch_labels = None
depends_on = None


def _has_column(bind, table: str, col: str) -> bool:
    return any(c["name"] == col for c in sa.inspect(bind).get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind, "approvals", "corrected_verdict"):
        op.add_column("approvals", sa.Column("corrected_verdict", sa.Text(), nullable=True, server_default=""))


def downgrade() -> None:
    bind = op.get_bind()
    if _has_column(bind, "approvals", "corrected_verdict"):
        op.drop_column("approvals", "corrected_verdict")
