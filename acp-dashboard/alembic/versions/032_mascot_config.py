"""mascot_config — v56.1 evolvable genome for Mythos detectors.

Revision ID: 032
Revises: 031
Create Date: 2026-04-26

The genome is the union of all evolvable detector knobs (severity
cutoffs, ratio thresholds, cyber-risk component weights, threat-rule
floors, SLM system prompt). Today they live as hardcoded constants
across ai_rogue_detector.py / cyber_risk.py / threat_detection.py /
ai_monitor.py.

This migration creates the table and seeds version 0 with EXACTLY the
current hardcoded values so the post-deploy alert set is byte-identical
to v56.0. Behavior change waits for v56.2's evolver to write a v1
candidate that an operator promotes.

Schema invariants:
  * `version` is monotonic (uniqueness enforced at app layer for now —
    PG unique index added below).
  * Exactly one row has `is_active = TRUE` at any time. The promote
    endpoint flips the previous active to FALSE inside a single
    transaction.
  * `evolution_run_id` is nullable for the seed row (no run produced
    it); v56.2-written rows will carry the FK to evolution_runs.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "032"
down_revision: Union[str, None] = "031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Mirror of the current hardcoded values in source — keep this in sync
# with whatever ships as the v56.1 default. The seed row gets these
# verbatim so the deploy is zero-behavior-change by construction.
_SEED_GENOME = {
    # ── ai_rogue_detector — severity cutoffs ─────────────────────────
    "heartbeat_severity_high_cutoff_sec": 300,
    "heartbeat_severity_critical_cutoff_sec": 900,
    "spike_severity_high_ratio": 3.0,
    "spike_severity_critical_ratio": 5.0,
    "budget_severity_high_ratio": 3.0,
    "budget_severity_critical_ratio": 4.0,

    # ── ai_rogue_detector — detector windows + thresholds ────────────
    "control_spike_window_minutes": 10,
    "control_spike_ratio_threshold": 3.0,
    "control_spike_min_count": 3,
    "budget_runaway_ratio_threshold": 2.0,
    "budget_runaway_min_recent_usd": 0.10,
    "undeclared_subagent_window_minutes": 10,
    "threat_detection_window_minutes": 15,
    "critical_cyber_risk_recent_window_minutes": 30,
    "cyber_risk_critical_threshold": 81,   # SACRED — safety_boundary forbids drop below 80
    "cyber_risk_jump_points": 20,
    "cyber_risk_jump_window_minutes": 60,

    # ── cyber_risk.py — component weights (must sum to 1.0) ──────────
    "weight_autonomy_blast": 0.25,
    "weight_injection_24h": 0.15,
    "weight_pii_exposure": 0.20,
    "weight_mcp_trust": 0.15,
    "weight_drift": 0.10,
    "weight_cost_anomaly": 0.05,
    "weight_hallucination": 0.05,
    "weight_untrusted_deps": 0.05,

    # ── cyber_risk.py — cold-start blending ──────────────────────────
    "cold_start_blend_days": 7,
    "cold_start_audit_threshold": 100,

    # ── threat_detection.py ──────────────────────────────────────────
    "tool_call_abuse_floor": 50,
    "tool_call_abuse_ratio": 5.0,
    "threat_dedup_window_hours": 6,
    "threat_lookback_minutes": 5,
    "threat_ttl_days": 90,

    # ── ai_monitor.py — SLM persona ──────────────────────────────────
    # NOT in mutable_keys for v56.2 (string mutation is harder; v56.3
    # may add LLM-driven prompt mutation). Stored here so the genome
    # is the single source of truth for "who Mythos is".
    "slm_system_prompt": (
        "You are Q, an autonomous AI governance monitor watching 36 active controls (Q1-Q36) on the AEGIS platform.\n"
        "Given a control event, respond with TERSE JSON only — no preamble, no markdown, no code fences.\n"
        "\n"
        "Schema:\n"
        "{\n"
        '  "severity": "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO",\n'
        '  "issue_type": "short_snake_case",\n'
        '  "action": "one-sentence recommendation, imperative",\n'
        '  "message": "one or two sentences, first-person, casual but precise",\n'
        '  "quick_actions": [\n'
        '    {"label": "short verb phrase", "href": "/path"} or\n'
        '    {"label": "short verb phrase", "action": "kill_agent", "agent_id": "..."}\n'
        "  ]\n"
        "}\n"
        "\n"
        "Rules:\n"
        "- CRITICAL: agent killed/blocked, license breach, data exfil, audit chain break, supply-chain compromise\n"
        "- HIGH: budget breach, repeated policy violations, red team fail, tier escalation, scheduler lag\n"
        "- MEDIUM: drift rising, pending approval >1h, heartbeat late, alert fatigue, inattentive operator\n"
        "- LOW: info-level status, approvals granted, threat intel pulse\n"
        "- Max 3 quick_actions\n"
        "- Keep message under 180 characters\n"
        "\n"
        "Recognized issue_types (v59.7) — use these vocabulary tokens when narrating:\n"
        "- Agent state: heartbeat_silence, fresh_incident, control_spike, budget_runaway,\n"
        "  undeclared_subagent, threat_detection_open, cyber_risk_critical, cyber_risk_jump,\n"
        "  cyber_risk_component_dominant, relaxation_opportunity, threat_intel_pulse,\n"
        "  morning_digest, correlated_pattern, tier_escalated\n"
        "- Q1-Q36 enforcement: pii_blocked (Q25), residency_blocked (Q26), incident_paged (Q27),\n"
        "  mcp_drift (Q36), agent_auth_failed (Q20), memory_retention_breach (Q31)\n"
        "- Platform health: audit_chain_break, license_invalid, license_expiring,\n"
        "  seats_approaching_cap, approval_stalled, approval_avalanche, scheduler_lag,\n"
        "  scheduler_failed, q_self_degraded\n"
        "- Supply-chain (Vercel/Context.ai class): upstream_vendor_incident,\n"
        "  vendor_reputation_drop, oauth_grant_high_risk, infostealer_indicator,\n"
        "  supply_chain_compromise_suspect\n"
        "- Operator + Q meta: alert_fatigue_suspect, inattentive_operator, genome_regret"
    ),
}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if "mascot_config" not in tables:
        op.create_table(
            "mascot_config",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("version", sa.Integer, nullable=False),
            sa.Column("genome_json", sa.Text, nullable=False, server_default="{}"),
            sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("evolution_run_id", sa.String(64), nullable=True, index=True),
            sa.Column("notes", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime, nullable=False,
                      server_default=sa.func.now(), index=True),
            sa.Column("promoted_at", sa.DateTime, nullable=True),
            sa.Column("promoted_by", sa.String(255), nullable=True),
        )

    existing_idx = {ix["name"] for ix in inspector.get_indexes("mascot_config")}
    if "ix_mascot_config_version_unique" not in existing_idx:
        op.create_index(
            "ix_mascot_config_version_unique",
            "mascot_config",
            ["version"],
            unique=True,
        )

    # Seed v0 row only when the table is empty (idempotent, safe re-run).
    conn = op.get_bind()
    has_rows = conn.execute(sa.text("SELECT COUNT(*) FROM mascot_config")).scalar()
    if not has_rows:
        now_sql = sa.func.now()
        conn.execute(
            sa.text(
                "INSERT INTO mascot_config "
                "(id, version, genome_json, is_active, evolution_run_id, notes, "
                " created_at, promoted_at, promoted_by) VALUES "
                "(:id, :version, :genome_json, :is_active, :evolution_run_id, :notes, "
                " :created_at, :promoted_at, :promoted_by)"
            ),
            {
                "id": "mc_seed_v0",
                "version": 0,
                "genome_json": json.dumps(_SEED_GENOME),
                "is_active": True,
                "evolution_run_id": None,
                "notes": "v56.1 seed — mirrors hardcoded constants at deploy time.",
                "created_at": __import__("datetime").datetime.utcnow(),
                "promoted_at": __import__("datetime").datetime.utcnow(),
                "promoted_by": "system:v56.1-migration",
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "mascot_config" in inspector.get_table_names():
        existing_idx = {ix["name"] for ix in inspector.get_indexes("mascot_config")}
        if "ix_mascot_config_version_unique" in existing_idx:
            op.drop_index("ix_mascot_config_version_unique", table_name="mascot_config")
        op.drop_table("mascot_config")
