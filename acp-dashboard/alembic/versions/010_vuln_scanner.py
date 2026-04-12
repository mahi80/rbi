"""Add AEGIS vulnerability scanner fields to onboarding_requests.

Revision ID: 010
Revises: 009
Create Date: 2026-04-12

Stores vulnerability scan results (findings, summary, PDF path) alongside
the existing ACP governance scan report.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "010"
down_revision: Union[str, None] = "009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("onboarding_requests", sa.Column("vuln_report_json", sa.Text, server_default="[]"))
    op.add_column("onboarding_requests", sa.Column("vuln_summary_json", sa.Text, server_default="{}"))
    op.add_column("onboarding_requests", sa.Column("vuln_pdf_path", sa.Text, server_default=""))
    op.add_column("onboarding_requests", sa.Column("vuln_scan_status", sa.String(32), server_default=""))


def downgrade() -> None:
    op.drop_column("onboarding_requests", "vuln_scan_status")
    op.drop_column("onboarding_requests", "vuln_pdf_path")
    op.drop_column("onboarding_requests", "vuln_summary_json")
    op.drop_column("onboarding_requests", "vuln_report_json")
