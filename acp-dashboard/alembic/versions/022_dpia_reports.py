"""dpia_reports — GDPR Article 35 Data Protection Impact Assessments.

Revision ID: 022
Revises: 021
Create Date: 2026-04-22

Replaces the DPIA frontend stub with a persisted, exportable, signed artifact.
Rows represent the output of the 5-step wizard in frontend/src/pages/DPIA.tsx
plus a pdf_sha256 that ties the row to a signed export (via report_log).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dpia_reports",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(64), nullable=True, index=True),
        sa.Column("bu", sa.String(128), default=""),
        sa.Column("system_name", sa.String(255), default=""),
        sa.Column("status", sa.String(32), default="draft", index=True),  # draft | final
        sa.Column("form_json", sa.Text, server_default="{}"),  # full wizard state
        sa.Column("dpo_decision", sa.String(32), default=""),  # approved | conditional | rejected
        sa.Column("dpo_name", sa.String(255), default=""),
        sa.Column("risk_score", sa.String(32), default=""),
        sa.Column("pdf_sha256", sa.String(128), default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_dpia_reports_created_at", "dpia_reports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_dpia_reports_created_at", table_name="dpia_reports")
    op.drop_table("dpia_reports")
