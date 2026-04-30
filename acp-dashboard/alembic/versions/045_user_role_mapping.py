"""user_role_mapping — DB-driven RBAC for the dashboard.

Revision ID: 045
Revises: 044
Create Date: 2026-05-01

Adds the ``user_role_mapping`` table so role assignments can be managed
in the dashboard UI instead of being baked into env vars
(``ACP_ADMIN_EMAILS`` / ``ACP_CIO_EMAILS`` / ``ACP_BU_HEAD_EMAILS``).

The env-var lists are kept as a fallback for bootstrap (fresh deploys
where the DB is empty must still grant admin to the operator on day
zero). Resolution order in ``_get_user_role()``:

  1. ``user_role_mapping`` table by lower-cased email
  2. Env-var lists (admin → cio → bu_head)
  3. Default to ``developer`` for any other authenticated user

``bu_name`` is required for ``bu_head`` (so we can scope approvals to
that BU only); nullable otherwise. The two indexes support the
``GET /api/admin/users`` listing screen.

Idempotent — same inspect()-and-guard pattern as 041..044.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "045"
down_revision: Union[str, None] = "044"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "user_role_mapping" not in set(insp.get_table_names()):
        op.create_table(
            "user_role_mapping",
            sa.Column("email", sa.String(255), primary_key=True),
            sa.Column("role", sa.String(32), nullable=False),
            sa.Column("bu_name", sa.String(128), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column("created_by", sa.String(255), nullable=True),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                onupdate=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_index(
            "ix_user_role_mapping_role",
            "user_role_mapping",
            ["role"],
        )
        op.create_index(
            "ix_user_role_mapping_bu_name",
            "user_role_mapping",
            ["bu_name"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "user_role_mapping" in set(insp.get_table_names()):
        op.drop_index("ix_user_role_mapping_bu_name", table_name="user_role_mapping")
        op.drop_index("ix_user_role_mapping_role", table_name="user_role_mapping")
        op.drop_table("user_role_mapping")
