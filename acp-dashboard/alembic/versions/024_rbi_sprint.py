"""RBI FREE-AI gap-fill sprint — board-approved AI policy, incident recurrence, agent risk tier, BCP drills.

Revision ID: 024
Revises: 023
Create Date: 2026-04-23

One migration covers all v46 additions so the deploy ships with a single
alembic step. Touches:

  - ``ai_policy`` (new) — RBI FREE-AI Rec 14: board-approved AI Policy.
  - ``incident_log`` → add ``recurrence_of`` + ``remediation_notes``
    (Rec 8 graded-liability / recurrence tracking).
  - ``agents`` → add ``risk_tier`` column (Rec 24 tiered-audit driver).
  - ``bcp_drills`` (new) — Rec 21: AI-specific BCP drill records.
  - ``grievances`` (new) — Rec 18: consumer-facing grievance lodging
    with right-to-explanation payload linkage.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "024"
down_revision: Union[str, None] = "023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Rec 14: board-approved AI policy ──────────────────────────
    op.create_table(
        "ai_policy",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("version", sa.String(32), default="v1.0.0"),
        sa.Column("bu", sa.String(128), default="", index=True),
        sa.Column("status", sa.String(32), default="draft", index=True),  # draft|board_approved|superseded
        sa.Column("body_md", sa.Text, default=""),
        sa.Column("scope_json", sa.Text, default="{}"),
        sa.Column("risk_appetite_json", sa.Text, default="{}"),
        sa.Column("operational_safeguards_json", sa.Text, default="{}"),
        sa.Column("consumer_protection_json", sa.Text, default="{}"),
        sa.Column("liability_framework_json", sa.Text, default="{}"),
        sa.Column("approved_by", sa.String(255), default=""),
        sa.Column("approved_role", sa.String(64), default=""),  # board_chair | audit_committee | ceo_delegated
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("board_minutes_ref", sa.String(255), default=""),
        sa.Column("next_review_at", sa.DateTime(), nullable=True),
        sa.Column("pdf_sha256", sa.String(128), default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_policy_next_review", "ai_policy", ["next_review_at"])

    # ── Rec 8: incident recurrence + remediation ──────────────────
    # incident_log is the canonical incident table (matches IncidentModel).
    op.add_column(
        "incidents",
        sa.Column("recurrence_of", sa.String(64), nullable=True, index=True),
    )
    op.add_column(
        "incidents",
        sa.Column("remediation_notes", sa.Text, nullable=True, server_default=""),
    )
    op.add_column(
        "incidents",
        sa.Column("remediation_status", sa.String(32), server_default="none"),
        # none | acknowledged | remediation_in_progress | remediated | recurrence
    )

    # ── Rec 24: agent risk tier ──────────────────────────────────
    # Drives tiered audit cadence (LOW: annual / MEDIUM: semi-annual /
    # HIGH: quarterly / CRITICAL: monthly + third-party audit required).
    op.add_column(
        "agents",
        sa.Column("risk_tier", sa.String(16), server_default="MEDIUM", nullable=False),
    )
    op.add_column(
        "agents",
        sa.Column("risk_tier_rationale", sa.Text, server_default=""),
    )
    op.create_index("ix_agents_risk_tier", "agents", ["risk_tier"])

    # ── Rec 21: AI BCP drills ────────────────────────────────────
    op.create_table(
        "bcp_drills",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("agent_id", sa.String(128), nullable=False, index=True),
        sa.Column("drill_type", sa.String(32), default="model_failure"),  # model_failure | dep_outage | drift
        sa.Column("triggered_by", sa.String(255), default=""),
        sa.Column("trigger", sa.String(32), default="manual"),  # manual | scheduled | incident
        sa.Column("outcome", sa.String(32), default="pending"),  # pending | passed | failed
        sa.Column("fallback_path_verified", sa.Boolean, default=False),
        sa.Column("duration_ms", sa.Integer, default=0),
        sa.Column("details_json", sa.Text, default="{}"),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_bcp_drills_started_at", "bcp_drills", ["started_at"])

    # ── Rec 18: grievances ───────────────────────────────────────
    op.create_table(
        "grievances",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("complainant_name", sa.String(255), default=""),
        sa.Column("complainant_email", sa.String(255), default=""),
        sa.Column("agent_id", sa.String(128), nullable=True, index=True),
        sa.Column("decision_id", sa.String(128), nullable=True, index=True),
        sa.Column("category", sa.String(64), default="explanation"),  # explanation | unfair_decision | data_correction | opt_out | other
        sa.Column("body", sa.Text, default=""),
        sa.Column("status", sa.String(32), default="open", index=True),  # open | under_review | resolved | closed
        sa.Column("resolution_notes", sa.Text, default=""),
        sa.Column("explanation_pdf_sha256", sa.String(128), default=""),
        sa.Column("assigned_to", sa.String(255), default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_grievances_created_at", "grievances", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_grievances_created_at", table_name="grievances")
    op.drop_table("grievances")

    op.drop_index("ix_bcp_drills_started_at", table_name="bcp_drills")
    op.drop_table("bcp_drills")

    op.drop_index("ix_agents_risk_tier", table_name="agents")
    op.drop_column("agents", "risk_tier_rationale")
    op.drop_column("agents", "risk_tier")

    op.drop_column("incidents", "remediation_status")
    op.drop_column("incidents", "remediation_notes")
    op.drop_column("incidents", "recurrence_of")

    op.drop_index("ix_ai_policy_next_review", table_name="ai_policy")
    op.drop_table("ai_policy")
