"""Add query_text, response_summary, args_json to audit_log.

Revision ID: 006
Revises: 005
Create Date: 2026-04-11

Adds actual query/args/response to audit trail for RBI Rec 24 compliance.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("audit_log", sa.Column("query_text", sa.Text, server_default=""))
    op.add_column("audit_log", sa.Column("response_summary", sa.Text, server_default=""))
    op.add_column("audit_log", sa.Column("args_json", sa.Text, server_default="{}"))


def downgrade() -> None:
    op.drop_column("audit_log", "args_json")
    op.drop_column("audit_log", "response_summary")
    op.drop_column("audit_log", "query_text")
