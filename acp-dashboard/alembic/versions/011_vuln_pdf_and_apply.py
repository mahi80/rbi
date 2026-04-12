"""Add vuln_pdf_data binary storage and applied_branch for git apply workflow.

Revision ID: 011
Revises: 010
Create Date: 2026-04-12

- vuln_pdf_data: stores AEGIS vulnerability PDF in PostgreSQL for persistence
- applied_branch: branch name where governed code was pushed after acp_apply
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("onboarding_requests", sa.Column("vuln_pdf_data", sa.LargeBinary, nullable=True))
    op.add_column("onboarding_requests", sa.Column("applied_branch", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("onboarding_requests", "applied_branch")
    op.drop_column("onboarding_requests", "vuln_pdf_data")
