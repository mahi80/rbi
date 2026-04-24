"""Create read-only `acp_reader` postgres role for AEGIS NLP-to-SQL assistant.

Revision ID: 025
Revises: 024
Create Date: 2026-04-24

The mascot's `POST /ai/ask` flow routes `sql_question` intents through a
read-only connection. We create a dedicated role with SELECT-only grants
and a 5-second statement timeout applied at the application layer.

Password comes from env var ACP_READER_PASSWORD at migration time. The
application composes `ACP_READER_DSN` from the DB host + this password.

Idempotent: skips role creation if it already exists. Safe to run twice.
"""
from __future__ import annotations

import os
from typing import Sequence, Union

from alembic import op


revision: str = "025"
down_revision: Union[str, None] = "024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    password = os.environ.get("ACP_READER_PASSWORD", "acp_reader_dev_only").replace("'", "''")
    conn = op.get_bind()

    # Skip cleanly when the target backend isn't postgres (e.g. pytest SQLite fixtures).
    dialect = conn.dialect.name if hasattr(conn, "dialect") else ""
    if dialect != "postgresql":
        return

    # 1. Create role (idempotent)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'acp_reader') THEN
                CREATE ROLE acp_reader LOGIN PASSWORD '{password}';
            ELSE
                ALTER ROLE acp_reader WITH LOGIN PASSWORD '{password}';
            END IF;
        END
        $$;
        """
    )

    # 2. Grant minimal privileges
    op.execute(
        """
        DO $$
        BEGIN
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO acp_reader', current_database());
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO acp_reader;")
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO acp_reader;")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO acp_reader;"
    )


def downgrade() -> None:
    conn = op.get_bind()
    dialect = conn.dialect.name if hasattr(conn, "dialect") else ""
    if dialect != "postgresql":
        return

    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM acp_reader;")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT ON TABLES FROM acp_reader;"
    )
    op.execute("REVOKE USAGE ON SCHEMA public FROM acp_reader;")
    op.execute("DROP ROLE IF EXISTS acp_reader;")
