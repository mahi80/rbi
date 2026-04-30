"""user_role_mapping.enabled — non-destructive disable for role grants.

Revision ID: 046
Revises: 045
Create Date: 2026-05-01

Adds the ``enabled`` boolean to ``user_role_mapping``. When ``False``,
``_lookup_user_role_mapping()`` treats the row as absent — the user falls
through to env-var fallback or the ``developer`` default. The DB row is
preserved so an admin can re-enable with one click instead of recreating.

Defaults to ``true`` so existing rows keep their grant.

Idempotent — same inspect()-and-guard pattern as 041..045.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "046"
down_revision: Union[str, None] = "045"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "user_role_mapping" not in set(insp.get_table_names()):
        # 045 didn't run yet — defer; this migration will become a no-op
        # for that codepath (045 will run first on next alembic upgrade).
        return

    cols = {c["name"] for c in insp.get_columns("user_role_mapping")}
    if "enabled" not in cols:
        op.add_column(
            "user_role_mapping",
            sa.Column(
                "enabled",
                sa.Boolean,
                nullable=False,
                server_default=sa.text("true"),
            ),
        )

    indexes = {ix["name"] for ix in insp.get_indexes("user_role_mapping")}
    if "ix_user_role_mapping_enabled" not in indexes:
        op.create_index(
            "ix_user_role_mapping_enabled",
            "user_role_mapping",
            ["enabled"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "user_role_mapping" not in set(insp.get_table_names()):
        return

    indexes = {ix["name"] for ix in insp.get_indexes("user_role_mapping")}
    if "ix_user_role_mapping_enabled" in indexes:
        op.drop_index("ix_user_role_mapping_enabled", table_name="user_role_mapping")

    cols = {c["name"] for c in insp.get_columns("user_role_mapping")}
    if "enabled" in cols:
        op.drop_column("user_role_mapping", "enabled")
