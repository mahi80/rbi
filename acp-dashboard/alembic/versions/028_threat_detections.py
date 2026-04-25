"""threat_detections — Phase 3 of Cyber Risk dashboard section.

Revision ID: 028
Revises: 027
Create Date: 2026-04-25

Stores rule-engine detections (ATLAS-mapped). Populated by
threat_detection.py running on a 60s APScheduler tick. The UI on
/cyber-risk/threat-detections renders this with a 'Promote to incident'
button that writes into the existing incidents table.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "028"
down_revision: Union[str, None] = "027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # v55.2 — guards added so re-running the migration on a populated DB
    # is a no-op rather than an error. Pattern matches 025_acp_reader_user.py.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "threat_detections" not in inspector.get_table_names():
        op.create_table(
            "threat_detections",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("rule_id", sa.String(64), nullable=False, index=True),
            sa.Column("agent_id", sa.String(64), nullable=False, index=True),
            sa.Column("agent_name", sa.String(255), default=""),
            sa.Column("severity", sa.String(8), default="P3", index=True),
            sa.Column("atlas_technique", sa.String(32), default="", index=True),
            sa.Column("title", sa.String(512), default=""),
            sa.Column("evidence_json", sa.Text, default="{}"),
            sa.Column("status", sa.String(16), default="open", index=True),  # open | triaged | dismissed | promoted
            sa.Column("incident_id", sa.String(64), nullable=True, index=True),
            sa.Column("created_at", sa.DateTime, nullable=False, index=True),
            sa.Column("updated_at", sa.DateTime, nullable=False),
            sa.Column("dedup_signature", sa.String(128), nullable=True, index=True),
        )
    existing_indexes = {ix["name"] for ix in inspector.get_indexes("threat_detections")}
    if "ix_threat_detections_agent_status" not in existing_indexes:
        op.create_index(
            "ix_threat_detections_agent_status",
            "threat_detections",
            ["agent_id", "status"],
        )


def downgrade() -> None:
    op.drop_index("ix_threat_detections_agent_status", table_name="threat_detections")
    op.drop_table("threat_detections")
