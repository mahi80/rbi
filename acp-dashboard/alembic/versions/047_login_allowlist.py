"""login_allowlist — DB-managed login allowlist (UI-editable).

Revision ID: 047
Revises: 046
Create Date: 2026-05-01

Adds the ``login_allowlist`` table so admins can manage who is permitted
to complete OAuth login from the dashboard UI instead of editing the
``ALLOWED_EMAILS`` env var on the prod VM.

Each row is one allowlist *entry*:
  * Exact email — ``alice@bank.com``
  * Domain suffix — ``@bank.com`` (entry starts with ``@``)

``_email_allowed()`` matches the union of (DB enabled rows) ∪ (env-var
ALLOWED_EMAILS). When BOTH are empty the dashboard falls back to **open
SSO** (any Google/Microsoft account can sign in). This preserves the
day-zero deploy path (operator hasn't configured anything yet) AND lets
ops keep a bootstrap admin in env vars while the team manages the rest
in the UI.

``enabled`` defaults true so newly-inserted rows take effect immediately.
A disabled row is treated as absent — same non-destructive pattern as
``user_role_mapping.enabled`` (alembic 046).

Idempotent — same inspect()-and-guard pattern as 041..046.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "047"
down_revision: Union[str, None] = "046"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "login_allowlist" not in set(insp.get_table_names()):
        op.create_table(
            "login_allowlist",
            sa.Column("entry", sa.String(255), primary_key=True),
            sa.Column("description", sa.String(512), nullable=True),
            sa.Column(
                "enabled",
                sa.Boolean,
                nullable=False,
                server_default=sa.text("true"),
            ),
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
            "ix_login_allowlist_enabled",
            "login_allowlist",
            ["enabled"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "login_allowlist" in set(insp.get_table_names()):
        indexes = {ix["name"] for ix in insp.get_indexes("login_allowlist")}
        if "ix_login_allowlist_enabled" in indexes:
            op.drop_index("ix_login_allowlist_enabled", table_name="login_allowlist")
        op.drop_table("login_allowlist")
