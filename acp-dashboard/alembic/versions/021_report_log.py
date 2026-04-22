"""report_log — chain-of-custody ledger for generated reports.

Revision ID: 021
Revises: 020
Create Date: 2026-04-22

Every signed report (regulatory .docx + DPIA PDF) writes a row here. The
row carries the SHA-256 of the content BEFORE the signature footer was
embedded + the RSA-PSS signature itself, so a regulator can verify
tamper-freedom independently of what ACP server is currently running.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "021"
down_revision: Union[str, None] = "020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "report_log",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("report_type", sa.String(64), nullable=False, index=True),
        sa.Column("agent_ids_json", sa.Text, server_default="[]"),
        sa.Column("bu", sa.String(128), default=""),
        sa.Column("period", sa.String(64), default=""),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("generated_by", sa.String(255), default=""),
        sa.Column("sha256", sa.String(128), nullable=False, index=True),
        sa.Column("signature_b64", sa.Text, default=""),
        sa.Column("key_fingerprint", sa.String(32), default=""),
        sa.Column("algorithm", sa.String(64), default=""),
        sa.Column("signed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("report_log")
