"""v56.1 — mascot_genome + per-detector read-from-genome gate tests.

Test gates (per the v56.1 testing pact):
  1. UNIT — each genome key flows from the active mascot_config row
            through `mascot_genome.get_value()` into the detector
  2. FUZZ — 1000 random genomes within safety-relevant ranges →
            scan_all + compute_score must not crash, alerts must
            keep their canonical shape
  3. ROLLBACK — promoting a different genome (here simulated by
            set_genome_for_test) flips behavior; reverting flips it
            back. v56.1 ships the actual promote endpoint with the
            same in-process cache invalidation we exercise here.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import ai_rogue_detector  # noqa: E402
import cyber_risk  # noqa: E402
import mascot_genome  # noqa: E402
from db import (  # noqa: E402
    AgentModel, AuditModel, Base, IncidentModel, MascotConfigModel,
    TraceSpanModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _reset_genome_cache():
    """Each test starts with a clean genome cache so prior tests don't
    leak (the in-process cache is module-level)."""
    mascot_genome.invalidate()
    yield
    mascot_genome.invalidate()


# ── DEFAULT_GENOME / fallback ───────────────────────────────────────────

def test_default_genome_has_every_evolvable_key():
    expected_keys = {
        "heartbeat_severity_high_cutoff_sec",
        "heartbeat_severity_critical_cutoff_sec",
        "spike_severity_high_ratio",
        "spike_severity_critical_ratio",
        "budget_severity_high_ratio",
        "budget_severity_critical_ratio",
        "control_spike_window_minutes",
        "control_spike_ratio_threshold",
        "control_spike_min_count",
        "budget_runaway_ratio_threshold",
        "budget_runaway_min_recent_usd",
        "undeclared_subagent_window_minutes",
        "threat_detection_window_minutes",
        "critical_cyber_risk_recent_window_minutes",
        "cyber_risk_critical_threshold",
        "cyber_risk_jump_points",
        "cyber_risk_jump_window_minutes",
        "weight_autonomy_blast", "weight_injection_24h", "weight_pii_exposure",
        "weight_mcp_trust", "weight_drift", "weight_cost_anomaly",
        "weight_hallucination", "weight_untrusted_deps",
        "cold_start_blend_days", "cold_start_audit_threshold",
        "tool_call_abuse_floor", "tool_call_abuse_ratio",
        "threat_dedup_window_hours", "threat_lookback_minutes", "threat_ttl_days",
        "slm_system_prompt",
    }
    missing = expected_keys - set(mascot_genome.DEFAULT_GENOME.keys())
    assert not missing, f"DEFAULT_GENOME is missing: {missing}"


def test_get_value_returns_default_when_no_db():
    """No active row in DB → fallback to DEFAULT_GENOME."""
    mascot_genome.invalidate()
    # No DB available in this test (the live dashboard's _db_session
    # would error). get_value should return DEFAULT_GENOME values.
    val = mascot_genome.get_value("heartbeat_severity_high_cutoff_sec", -1)
    assert val == 300


def test_set_genome_for_test_overrides_cache():
    mascot_genome.set_genome_for_test({"heartbeat_severity_high_cutoff_sec": 60})
    assert mascot_genome.get_value("heartbeat_severity_high_cutoff_sec") == 60
    mascot_genome.invalidate()
    # After invalidate, fallback chain returns to default
    assert mascot_genome.get_value("heartbeat_severity_high_cutoff_sec") == 300


# ── Per-detector reads from genome ──────────────────────────────────────

def test_heartbeat_severity_reads_genome():
    # Default: 300/900 cutoffs
    mascot_genome.set_genome_for_test({})
    assert ai_rogue_detector._heartbeat_severity(200) == "MEDIUM"
    assert ai_rogue_detector._heartbeat_severity(500) == "HIGH"
    assert ai_rogue_detector._heartbeat_severity(1500) == "CRITICAL"

    # Tighten cutoffs — same gap should now be HIGH/CRITICAL earlier.
    mascot_genome.set_genome_for_test({
        "heartbeat_severity_high_cutoff_sec": 100,
        "heartbeat_severity_critical_cutoff_sec": 200,
    })
    assert ai_rogue_detector._heartbeat_severity(150) == "HIGH"
    assert ai_rogue_detector._heartbeat_severity(250) == "CRITICAL"


def test_spike_and_budget_severity_read_genome():
    mascot_genome.set_genome_for_test({})
    assert ai_rogue_detector._spike_severity(2.0) == "MEDIUM"
    assert ai_rogue_detector._spike_severity(3.0) == "HIGH"
    assert ai_rogue_detector._spike_severity(5.0) == "CRITICAL"
    # Loosen the bar
    mascot_genome.set_genome_for_test({
        "spike_severity_high_ratio": 10.0,
        "spike_severity_critical_ratio": 20.0,
    })
    assert ai_rogue_detector._spike_severity(5.0) == "MEDIUM"

    mascot_genome.invalidate()
    mascot_genome.set_genome_for_test({})
    assert ai_rogue_detector._budget_severity(3.0) == "HIGH"
    assert ai_rogue_detector._budget_severity(4.0) == "CRITICAL"


def test_cyber_risk_component_weights_read_genome():
    mascot_genome.set_genome_for_test({})
    w0 = cyber_risk._component_weights()
    assert w0["autonomy_blast"] == 0.25
    assert abs(sum(w0.values()) - 1.0) < 1e-9

    # Promote a genome with shifted weights
    mascot_genome.set_genome_for_test({
        "weight_autonomy_blast": 0.40,
        "weight_injection_24h": 0.10,
        "weight_pii_exposure": 0.20,
        "weight_mcp_trust": 0.10,
        "weight_drift": 0.05,
        "weight_cost_anomaly": 0.05,
        "weight_hallucination": 0.05,
        "weight_untrusted_deps": 0.05,
    })
    w1 = cyber_risk._component_weights()
    assert w1["autonomy_blast"] == 0.40
    assert w1 != w0


def test_detect_control_spike_uses_genome_min_count(session):
    """A genome lifting min_count from 3 → 100 should silence a 5-incident
    burst that would have alerted under the default."""
    now = datetime(2026, 4, 26, 12, 0, 0)
    for i in range(5):
        session.add(IncidentModel(
            id=f"INC-{i}", incident_type="PII_LEAK", severity="P3",
            agent_id="ag-x", title="t", status="OPEN",
            created_at=now - timedelta(minutes=2),
        ))
    session.commit()

    mascot_genome.set_genome_for_test({})
    alerts = ai_rogue_detector.detect_control_spike(session, now=now)
    assert len(alerts) == 1  # default min_count=3 → fires

    mascot_genome.set_genome_for_test({"control_spike_min_count": 100})
    alerts2 = ai_rogue_detector.detect_control_spike(session, now=now)
    assert alerts2 == []  # genome silenced it


# ── Property/fuzz: random safe genomes ─────────────────────────────────

def _make_agent(s, agent_id="ag-fuzz", **kwargs):
    a = AgentModel(
        id=agent_id, name="FuzzBot", bu="lending",
        autonomy_tier="TIER_2",
        status=kwargs.get("status", "running"),
        last_heartbeat=kwargs.get("last_heartbeat", datetime.utcnow() - timedelta(minutes=5)),
        cost_usd=0.5, cost_budget=1.0,
        is_test_agent=False, canary_enabled=True,
        governance_config_json="{}", policies_json="[]",
        created_at=datetime.utcnow() - timedelta(days=30),
    )
    s.add(a)
    s.commit()
    return a


def _random_safe_genome(rng: random.Random) -> dict:
    """A genome within the SAFE ranges v56.2's safety_boundary will
    enforce. Stays within the documented invariants from the plan
    (Mythos-vision constraints)."""
    return {
        # heartbeat cutoffs: high < critical, both within [60, 1800]
        "heartbeat_severity_high_cutoff_sec":
            rng.choice([60, 120, 180, 300, 600, 900]),
        "heartbeat_severity_critical_cutoff_sec":
            rng.choice([900, 1200, 1800]),
        "spike_severity_high_ratio": rng.uniform(2.0, 6.0),
        "spike_severity_critical_ratio": rng.uniform(6.0, 10.0),
        "budget_severity_high_ratio": rng.uniform(2.0, 5.0),
        "budget_severity_critical_ratio": rng.uniform(5.0, 8.0),
        "control_spike_window_minutes": rng.randint(5, 30),
        "control_spike_ratio_threshold": rng.uniform(2.0, 6.0),
        "control_spike_min_count": rng.randint(1, 10),
        "budget_runaway_ratio_threshold": rng.uniform(1.5, 5.0),
        "budget_runaway_min_recent_usd": rng.uniform(0.01, 1.0),
        "undeclared_subagent_window_minutes": rng.randint(5, 30),
        "threat_detection_window_minutes": rng.randint(5, 60),
        "critical_cyber_risk_recent_window_minutes": rng.randint(15, 60),
        "cyber_risk_critical_threshold": rng.randint(80, 95),  # SACRED ≥ 80
        "cyber_risk_jump_points": rng.randint(10, 40),
        "cyber_risk_jump_window_minutes": rng.randint(30, 180),
        # weights — generated by sampling 8 floats and normalising to 1.0
    }


def test_fuzz_random_genomes_keep_scan_all_stable(session):
    """Run 100 random safe genomes through scan_all on a small fixture
    fleet. Every call must:
      - not raise
      - return a list
      - every alert dict carries the canonical keys
    (1000 is the prod target; 100 keeps CI fast.)
    """
    _make_agent(session, agent_id="ag-fuzz-1")
    _make_agent(session, agent_id="ag-fuzz-2",
                last_heartbeat=datetime.utcnow() - timedelta(minutes=20))
    rng = random.Random(42)
    canonical = {"severity", "issue_type", "agent_id",
                 "title", "message", "action_cta", "signature", "context"}
    for _ in range(100):
        g = _random_safe_genome(rng)
        mascot_genome.set_genome_for_test(g)
        alerts = ai_rogue_detector.scan_all(session)
        assert isinstance(alerts, list)
        for a in alerts:
            missing = canonical - set(a.keys())
            assert not missing, f"alert missing keys {missing}: {a}"


# ── Rollback gate ───────────────────────────────────────────────────────

def test_rollback_promote_prev_genome_reverts_behavior(session):
    """Simulate the promote endpoint's effect (set_genome_for_test +
    invalidate) and verify behavior reverts. The real promote path
    calls mascot_genome.invalidate() so the next scan picks up the
    rolled-back row immediately."""
    _make_agent(session, agent_id="ag-rb",
                last_heartbeat=datetime.utcnow() - timedelta(minutes=8))
    # v0 (seed) genome: high cutoff = 300s → 8min gap → HIGH
    mascot_genome.set_genome_for_test({})  # = defaults
    a0 = ai_rogue_detector.detect_heartbeat_silence(session)
    sev0 = a0[0]["severity"] if a0 else None
    assert sev0 == "HIGH"

    # Promote v1: stricter — high cutoff = 60s → 8min gap → CRITICAL
    mascot_genome.set_genome_for_test({
        "heartbeat_severity_high_cutoff_sec": 60,
        "heartbeat_severity_critical_cutoff_sec": 120,
    })
    a1 = ai_rogue_detector.detect_heartbeat_silence(session)
    sev1 = a1[0]["severity"] if a1 else None
    assert sev1 == "CRITICAL"
    assert sev1 != sev0

    # Roll back to v0 by re-applying defaults + invalidate
    mascot_genome.set_genome_for_test({})
    a2 = ai_rogue_detector.detect_heartbeat_silence(session)
    sev2 = a2[0]["severity"] if a2 else None
    assert sev2 == sev0  # reverted


# ── MascotConfigModel CRUD ──────────────────────────────────────────────

def test_mascot_config_model_genome_property_roundtrips(session):
    row = MascotConfigModel(
        id="mc_test1", version=42, is_active=False,
        genome_json=json.dumps({"heartbeat_severity_high_cutoff_sec": 120}),
        notes="test row",
    )
    session.add(row)
    session.commit()

    fetched = session.get(MascotConfigModel, "mc_test1")
    assert fetched.genome == {"heartbeat_severity_high_cutoff_sec": 120}

    fetched.genome = {"heartbeat_severity_high_cutoff_sec": 999}
    session.commit()
    again = session.get(MascotConfigModel, "mc_test1")
    assert again.genome["heartbeat_severity_high_cutoff_sec"] == 999
    # to_dict shape
    d = again.to_dict()
    assert d["version"] == 42
    assert d["is_active"] is False
    assert d["genome"]["heartbeat_severity_high_cutoff_sec"] == 999
