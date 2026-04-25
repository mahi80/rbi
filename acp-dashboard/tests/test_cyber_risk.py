"""Tests for cyber_risk.py — Phase 1 of the Cyber Risk dashboard section.

Uses an in-memory SQLite engine + Base.metadata.create_all() so we can
exercise the full compute_score / persist_score / recompute_all surface
without touching Postgres or running Alembic.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Make ``acp-dashboard`` importable as the working directory varies between
# local pytest and CI. db.py + cyber_risk.py both live there.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import cyber_risk  # noqa: E402
from db import (  # noqa: E402
    AgentModel,
    Base,
    CyberRiskHistoryModel,
    IncidentModel,
    MCPServerTrustModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _make_agent(s, **overrides) -> AgentModel:
    a = AgentModel(
        id=overrides.get("id", "agent-1"),
        name=overrides.get("name", "Test Agent"),
        bu=overrides.get("bu", "banking"),
        autonomy_tier=overrides.get("autonomy_tier", "TIER_2"),
        cost_budget=overrides.get("cost_budget", 1.0),
        cost_usd=overrides.get("cost_usd", 0.0),
        accuracy=overrides.get("accuracy", 1.0),
        override_rate=overrides.get("override_rate", 0.0),
        # Force "not cold-start" by setting created_at well in the past;
        # individual tests override this when they want cold-start behavior.
        created_at=overrides.get("created_at", datetime.utcnow() - timedelta(days=30)),
        is_test_agent=False,
        canary_enabled=True,
        governance_config_json=overrides.get("governance_config_json", "{}"),
        policies_json=overrides.get("policies_json", "[]"),
    )
    s.add(a)
    s.commit()
    return a


def _ageless_audit(s, agent_id: str, count: int) -> None:
    """Insert ``count`` audit rows so cold-start gating treats the agent
    as warm. Uses raw SQL so we don't have to instantiate AuditModel."""
    from db import AuditModel
    for i in range(count):
        s.add(AuditModel(
            id=f"a-{agent_id}-{i}",
            agent_id=agent_id,
            tool_name="search",
            allowed=True,
            created_at=datetime.utcnow() - timedelta(minutes=10),
            sandbox_run_id=None,
        ))
    s.commit()


# ── Pure-function tests (no DB) ─────────────────────────────────────────

def test_weights_sum_to_one():
    assert abs(sum(cyber_risk.COMPONENT_WEIGHTS.values()) - 1.0) < 1e-9


@pytest.mark.parametrize("tool,expected", [
    ("search", 1),
    ("read", 1),
    ("write_file", 2),
    ("send_email", 3),
    ("transfer_funds", 4),
    ("delete", 5),
    ("drop_table", 5),
    ("agent.send_email", 3),  # substring match
    ("totally_unknown_tool", 2),  # default
])
def test_tool_blast_lookup(tool, expected):
    assert cyber_risk._tool_blast(tool) == expected


@pytest.mark.parametrize("count,expected", [
    (0, 0), (1, 25), (3, 25), (4, 50), (10, 50), (11, 75), (30, 75), (31, 100), (1000, 100),
])
def test_inject_subscore_curve(count, expected):
    assert cyber_risk._inject_subscore(count) == expected


@pytest.mark.parametrize("count,expected", [
    (0, 0), (1, 40), (2, 70), (3, 70), (10, 90), (11, 100),
])
def test_pii_subscore_curve(count, expected):
    assert cyber_risk._pii_subscore(count) == expected


@pytest.mark.parametrize("util,expected", [
    (0, 0), (49, 0), (50, 25), (74, 25), (75, 50), (89, 50),
    (90, 70), (99, 70), (100, 85), (199, 85), (200, 100), (500, 100),
])
def test_cost_subscore_bands(util, expected):
    assert cyber_risk._cost_subscore(util) == expected


@pytest.mark.parametrize("score,tier", [
    (0, "LOW"), (30, "LOW"), (31, "MEDIUM"), (60, "MEDIUM"),
    (61, "HIGH"), (80, "HIGH"), (81, "CRITICAL"), (100, "CRITICAL"),
])
def test_tier_bands(score, tier):
    assert cyber_risk._tier_from_score(score) == tier


def test_baseline_includes_financial_uplift():
    plain = cyber_risk._baseline_score("TIER_2", "operations")
    fin = cyber_risk._baseline_score("TIER_2", "banking")
    assert fin > plain


def test_max_blast_picks_worst():
    a = AgentModel(
        id="x", name="x",
        governance_config_json=json.dumps({
            "tool_permissions": {"allow_list": ["search", "send_email", "transfer_funds"]}
        }),
    )
    assert cyber_risk._max_blast_for_agent(a) == 4  # transfer_funds


def test_max_blast_falls_back_to_tier_default_when_no_tools():
    a = AgentModel(id="x", name="x", autonomy_tier="TIER_3", bu="banking")
    # TIER_3 + financial BU + no allow-list → conservative 4
    assert cyber_risk._max_blast_for_agent(a) == 4

    b = AgentModel(id="y", name="y", autonomy_tier="TIER_1", bu="ops")
    assert cyber_risk._max_blast_for_agent(b) == 2


# ── Integration tests (in-memory DB) ────────────────────────────────────

def test_cold_start_returns_baseline(session):
    """Brand-new agent (just created, no audit) gets the baseline score."""
    a = _make_agent(
        session, id="new-1", autonomy_tier="TIER_2", bu="banking",
        created_at=datetime.utcnow() - timedelta(hours=1),
    )
    breakdown = cyber_risk.compute_score(a, session)
    assert breakdown["baseline"] is True
    assert breakdown["score"] == cyber_risk._baseline_score("TIER_2", "banking")
    assert breakdown["tier"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    assert all("contribution" in c for c in breakdown["components"])


def test_warm_agent_clean_signals_low_score(session):
    """Agent with 30+ days of history and zero incidents should score
    only on the autonomy×blast component."""
    a = _make_agent(session, id="warm-1", autonomy_tier="TIER_1", bu="ops")
    _ageless_audit(session, "warm-1", 200)
    breakdown = cyber_risk.compute_score(a, session)
    assert breakdown["baseline"] is False
    # TIER_1 (1) × default blast (2) / 15 × 100 = 13. Weighted at 25% = ~3.
    assert 0 <= breakdown["score"] <= 30


def test_injection_pressure_pushes_score_up(session):
    """Stack 15 injection-related incidents in the last 24h and confirm
    that the injection_24h component fires its top band."""
    a = _make_agent(session, id="inj-1")
    _ageless_audit(session, "inj-1", 200)
    for i in range(15):
        session.add(IncidentModel(
            id=f"inc-{i}",
            incident_type="UNAUTHORIZED_ACCESS",
            severity="P2",
            agent_id="inj-1",
            created_at=datetime.utcnow() - timedelta(minutes=10),
        ))
    session.commit()
    breakdown = cyber_risk.compute_score(a, session)
    inj = next(c for c in breakdown["components"] if c["id"] == "injection_24h")
    assert inj["raw"] == 15
    assert inj["subscore"] == 75


def test_mcp_trust_deficit_penalises(session):
    a = _make_agent(session, id="mcp-1")
    _ageless_audit(session, "mcp-1", 200)
    for i, status in enumerate(["trusted", "trusted", "drifted", "blocked"]):
        session.add(MCPServerTrustModel(
            id=f"mcp-{i}",
            agent_id="mcp-1",
            mcp_url=f"https://example/{i}",
            status=status,
            first_seen_at=datetime.utcnow(),
            last_seen_at=datetime.utcnow(),
        ))
    session.commit()
    breakdown = cyber_risk.compute_score(a, session)
    mcp = next(c for c in breakdown["components"] if c["id"] == "mcp_trust")
    assert mcp["raw"]["bad"] == 2
    assert mcp["raw"]["total"] == 4
    assert mcp["subscore"] == 50


def test_persist_score_writes_history_and_columns(session):
    a = _make_agent(session, id="persist-1")
    _ageless_audit(session, "persist-1", 200)
    breakdown = cyber_risk.compute_score(a, session)
    cyber_risk.persist_score(a, breakdown, session)
    session.commit()
    assert a.cyber_risk_score == breakdown["score"]
    assert a.cyber_risk_score_updated_at is not None
    history = session.query(CyberRiskHistoryModel).filter(
        CyberRiskHistoryModel.agent_id == "persist-1"
    ).all()
    assert len(history) == 1
    assert history[0].score == breakdown["score"]


def test_recompute_all_emits_threshold_crossings(session):
    """Seed an agent at score 25 (LOW band), then pile on signals so the
    next recompute pushes it past 60 → expect a 30 AND 60 crossing."""
    a = _make_agent(
        session, id="cross-1",
        autonomy_tier="TIER_3", bu="banking",
        # TIER_3 + financial-tier tool → autonomy_blast = 3 × 4 / 15 × 100 = 80.
        governance_config_json=json.dumps({
            "tool_permissions": {"allow_list": ["search", "transfer_funds"]}
        }),
        cost_budget=1.0,
    )
    _ageless_audit(session, "cross-1", 200)
    a.cyber_risk_score = 25  # baseline previous
    session.commit()

    for i in range(50):
        session.add(IncidentModel(
            id=f"x-inc-{i}",
            incident_type="UNAUTHORIZED_ACCESS",
            agent_id="cross-1",
            severity="P2",
            created_at=datetime.utcnow() - timedelta(minutes=5),
        ))
    for i in range(15):  # ≥ 11 PII → subscore 100, contribution 20.
        session.add(IncidentModel(
            id=f"x-pii-{i}",
            incident_type="PII_LEAK",
            agent_id="cross-1",
            severity="P1",
            created_at=datetime.utcnow() - timedelta(minutes=5),
        ))
    a.override_rate = 0.7
    a.cost_usd = 1.5  # 150% utilisation
    session.commit()

    summary = cyber_risk.recompute_all(session)
    assert summary["scored"] == 1
    crossings = {c["threshold"] for c in summary["crossings"] if c["agent_id"] == "cross-1"}
    assert 30 in crossings
    assert 60 in crossings


def test_get_history_returns_chronological(session):
    a = _make_agent(session, id="hist-1")
    for i, score in enumerate([10, 20, 30, 40]):
        session.add(CyberRiskHistoryModel(
            id=f"h-{i}",
            agent_id="hist-1",
            score=score,
            components_json="[]",
            computed_at=datetime.utcnow() - timedelta(hours=4 - i),
        ))
    session.commit()
    trend = cyber_risk.get_history("hist-1", session, limit=10)
    assert [p["s"] for p in trend] == [10, 20, 30, 40]
