"""Tests for cyber_risk_quant.py — v55.2 coverage.

Covers BU loss-factor lookup, coverage_gap math, ALE formula, and the
v55.2 fresh-on-NULL fallback.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import cyber_risk_quant  # noqa: E402
from db import AgentModel, AuditModel, Base  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


# ── _bu_loss_factor ─────────────────────────────────────────────────────

@pytest.mark.parametrize("bu,expected", [
    ("banking", 50_000_000),
    ("BANKING", 50_000_000),
    ("lending", 40_000_000),
    ("wealth", 20_000_000),
    ("insurance", 10_000_000),
    ("securities", 15_000_000),
    ("operations", 5_000_000),
    ("", 5_000_000),
    (None, 5_000_000),
])
def test_bu_loss_factor(bu, expected):
    assert cyber_risk_quant._bu_loss_factor(bu) == expected


# ── _coverage_gap floor + ceiling ───────────────────────────────────────

def test_coverage_gap_floor_at_0_2_when_all_controls_on():
    a = AgentModel(
        id="x", name="x",
        governance_config_json=json.dumps({
            "enabled_controls": [f"Q{i}" for i in range(1, 37)],  # all 36 on
        }),
    )
    gap = cyber_risk_quant._coverage_gap(a)
    assert gap == pytest.approx(0.2)


def test_coverage_gap_ceiling_at_1_0_when_all_disabled():
    """All 36 controls explicitly disabled → coverage_gap should land at
    the 1.0 ceiling. (Empty enabled_controls alone defaults to "all
    36 on" via the disabled_controls fallback path — see
    cyber_risk_quant._coverage_gap.)"""
    a = AgentModel(
        id="x", name="x",
        governance_config_json=json.dumps({
            "disabled_controls": [f"Q{i}" for i in range(1, 37)],
        }),
    )
    gap = cyber_risk_quant._coverage_gap(a)
    assert gap == pytest.approx(1.0)


def test_coverage_gap_falls_back_to_0_5_on_garbage_json():
    a = AgentModel(
        id="x", name="x",
        governance_config_json="{not valid json",
    )
    gap = cyber_risk_quant._coverage_gap(a)
    # Falls into the except clause (gap=0.5) → 0.2 + 0.8 * 0.5 = 0.6
    assert gap == pytest.approx(0.6)


# ── compute_quant ALE formula ───────────────────────────────────────────

def test_compute_quant_uses_documented_ale_formula(session):
    """ALE = SLE × ARO with SLE = blast × bu_loss_factor and
    ARO = (score / 100) × baseline × coverage_gap."""
    a = AgentModel(
        id="qa-1", name="QuantBot", bu="lending",
        autonomy_tier="TIER_3",
        cyber_risk_score=80,
        governance_config_json=json.dumps({
            "tool_permissions": {"allow_list": ["transfer_funds"]},  # blast=4
            "enabled_controls": [f"Q{i}" for i in range(1, 19)],     # 18/36 = 0.5
        }),
        policies_json="[]",
        is_test_agent=False, canary_enabled=True,
    )
    session.add(a)
    session.commit()

    out = cyber_risk_quant.compute_quant(a, session=session)
    # blast=4, bu_loss_factor=lending=4cr (40_000_000)
    assert out["max_blast_radius"] == 4
    assert out["bu_loss_factor_inr"] == 40_000_000
    assert out["sle_inr"] == 4 * 40_000_000
    # 18/36 controls → 1 - 0.5 = 0.5; gap = 0.2 + 0.8*0.5 = 0.6
    assert out["coverage_gap"] == pytest.approx(0.6, rel=1e-6)
    # ARO = 0.8 * 0.6 * baseline (BASELINE_EVENTS_PER_YEAR=0.6 in module)
    expected_aro = 0.8 * 0.6 * cyber_risk_quant.BASELINE_EVENTS_PER_YEAR
    assert out["aro_per_year"] == pytest.approx(expected_aro, abs=1e-3)
    assert out["ale_inr_per_year"] == int(out["sle_inr"] * out["aro_per_year"])


# ── v55.2 fresh-on-NULL fallback ────────────────────────────────────────

def test_compute_quant_falls_back_to_fresh_compute_when_score_is_null(session):
    """Cold-start agent (cyber_risk_score is None). With session passed,
    compute_quant should call compute_score() rather than treat as 0."""
    a = AgentModel(
        id="qa-cs", name="ColdStartBot", bu="banking",
        autonomy_tier="TIER_2",
        cyber_risk_score=None,
        # Recently created → cold-start blends to baseline (≥20)
        created_at=datetime.utcnow() - timedelta(hours=2),
        governance_config_json=json.dumps({
            "tool_permissions": {"allow_list": ["search"]},
            "enabled_controls": [f"Q{i}" for i in range(1, 33)],  # max coverage
        }),
        policies_json="[]",
        is_test_agent=False, canary_enabled=True,
    )
    session.add(a)
    session.commit()

    # Without session: ALE=0 (score treated as 0)
    out_stale = cyber_risk_quant.compute_quant(a)
    assert out_stale["cyber_risk_score"] == 0
    assert out_stale["ale_inr_per_year"] == 0

    # With session: cold-start baseline kicks in — score should be > 0
    out_fresh = cyber_risk_quant.compute_quant(a, session=session)
    assert out_fresh["cyber_risk_score"] > 0
    assert out_fresh["ale_inr_per_year"] > 0


# ── compute_all aggregation roll-up ─────────────────────────────────────

def test_compute_all_aggregates_by_bu(session):
    for i, bu in enumerate(["banking", "banking", "lending"]):
        session.add(AgentModel(
            id=f"a-{i}", name=f"Bot{i}", bu=bu,
            autonomy_tier="TIER_2",
            cyber_risk_score=50,
            governance_config_json="{}", policies_json="[]",
            is_test_agent=False, canary_enabled=True,
        ))
    session.commit()
    out = cyber_risk_quant.compute_all(session)
    assert out["currency"] == "INR"
    assert out["aggregate"]["total_agents"] == 3
    assert "banking" in out["aggregate"]["by_bu"]
    assert out["aggregate"]["by_bu"]["banking"]["count"] == 2
    assert out["aggregate"]["by_bu"]["lending"]["count"] == 1
