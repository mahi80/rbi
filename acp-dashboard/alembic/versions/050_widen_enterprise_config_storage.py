"""widen notification_config.slack_webhook_url to TEXT.

Revision ID: 050
Revises: 049
Create Date: 2026-05-01

The `id="enterprise_config"` row of `notification_config` reuses the
`slack_webhook_url` column to store the entire enterprise config JSON
(business units + processes + frameworks). The column was created as
`String(512)` in 001_initial_schema, which silently truncated once the
default 4-BU config grew past 512 chars. POSTs to /api/enterprise/config
were being rejected by Postgres (StringDataRightTruncation), but the
handler's broad except returned `{"error": ...}` with status 200, so the
FE showed a fake "Configuration saved" toast and the BU active toggles
never persisted.

Widening to TEXT removes the limit. Existing rows (actual Slack webhook
URLs in other rows, ~80 chars) are preserved by ALTER COLUMN TYPE.

Idempotent inspect-and-guard pattern (matches 044, 048, 049).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "050"
down_revision: Union[str, None] = "049"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "notification_config" not in set(insp.get_table_names()):
        return

    cols = {c["name"]: c for c in insp.get_columns("notification_config")}
    col = cols.get("slack_webhook_url")
    if col is None:
        return

    if "TEXT" in str(col["type"]).upper():
        return

    op.alter_column(
        "notification_config",
        "slack_webhook_url",
        existing_type=sa.String(length=512),
        type_=sa.Text(),
        existing_nullable=True,
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if "notification_config" not in set(insp.get_table_names()):
        return

    cols = {c["name"]: c for c in insp.get_columns("notification_config")}
    if "slack_webhook_url" not in cols:
        return

    op.alter_column(
        "notification_config",
        "slack_webhook_url",
        existing_type=sa.Text(),
        type_=sa.String(length=512),
        existing_nullable=True,
    )
