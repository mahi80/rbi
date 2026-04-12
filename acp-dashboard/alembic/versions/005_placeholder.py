"""Placeholder migration to fix chain gap (004 → 005 → 006).

Revision ID: 005
Revises: 004
Create Date: 2026-04-11

No schema changes — this migration was lost and is recreated to maintain
the Alembic revision chain integrity.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
