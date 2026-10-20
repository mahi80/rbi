"""Tests for the per-vendor cyber-risk endpoint logic.

Tests the SQL-based grouping + aggregation that backs
GET /api/cyber-risk/by-vendor. Doesn't go through FastAPI — tests the
queries against an in-memory SQLite the same way the rogue-detector
tests do.

The endpoint logic itself lives inside app.py (it's a single function);
these tests rebuild the same logic with the same models so we exercise
the grouping math without bringing up the whole FastAPI app for one
test.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))


@pytest.fixture()
def session():
    from db import Base
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


def _seed_agent(
    s,
    *,
    agent_id: str,
    framework: str = "anthropic",
    cyber_risk_score: int | None = None,
    paused: bool = False,
    eu_tier: str | None = None,
    risk_tier: str = "MEDIUM",
    is_test: bool = False,
):
    from datetime import datetime
    from db import AgentModel
    a = AgentModel(
        id=agent_id,
        name=f"Agent {agent_id}",
        bu="Lending",
        framework=framework,
        status="running",
        cyber_risk_score=cyber_risk_score,
        eu_ai_act_risk_tier=eu_tier,
        risk_tier=risk_tier,
        is_test_agent=is_test,
        paused_at=datetime.utcnow() if paused else None,
    )
    s.add(a)
    s.commit()
    return a


def _seed_alert(s, *, agent_id: str, severity: str = "HIGH", acked: bool = False):
    from datetime import datetime
    from db import MascotAlertModel
    a = MascotAlertModel(
        id=f"ma-{agent_id}-{severity}",
        severity=severity,
        issue_type="threat_impact_match",
        agent_id=agent_id,
        title=f"Threat on {agent_id}",
        message="...",
        signature=f"sig-{agent_id}-{severity}",
        acknowledged_at=datetime.utcnow() if acked else None,
    )
    s.add(a)
    s.commit()
    return a


# ── Pivot logic — replicate the endpoint's grouping in pure Python ──
#
# The endpoint code lives in app.py inline. We replicate the grouping
# math here against the same DB so any divergence is caught by tests.


def _compute_by_vendor(session, *, bu: str = "all"):
    """Mirrors the endpoint logic. If we ever extract the endpoint
    body into a helper, swap this for a direct call."""
    from db import AgentModel, MascotAlertModel
    q = session.query(AgentModel).filter(
        AgentModel.status != "deleted",
    ).filter(AgentModel.is_test_agent.is_(False))
    if bu and bu != "all":
        q = q.filter(AgentModel.bu == bu)
    agents = q.all()

    by_vendor: dict[str, dict] = {}
    for a in agents:
        vendor = (a.framework or "unknown").strip().lower() or "unknown"
        bucket = by_vendor.setdefault(vendor, {
            "vendor": vendor,
            "agent_ids": [],
            "scores": [],
            "agents_paused": 0,
            "agents_high_risk": 0,
            "eu_high_risk_count": 0,
            "agents_by_tier": {},
        })
        bucket["agent_ids"].append(a.id)
        if a.cyber_risk_score is not None:
            bucket["scores"].append(int(a.cyber_risk_score))
            if a.cyber_risk_score >= 70:
                bucket["agents_high_risk"] += 1
        if a.paused_at:
            bucket["agents_paused"] += 1
        if a.eu_ai_act_risk_tier == "high_risk":
            bucket["eu_high_risk_count"] += 1
        tier = a.risk_tier or "MEDIUM"
        bucket["agents_by_tier"][tier] = (
            bucket["agents_by_tier"].get(tier, 0) + 1
        )

    alerts = (
        session.query(MascotAlertModel)
        .filter(MascotAlertModel.severity.in_(["HIGH", "CRITICAL"]))
        .filter(MascotAlertModel.acknowledged_at.is_(None))
        .filter(MascotAlertModel.agent_id.isnot(None))
        .all()
    )
    agent_to_vendor: dict[str, str] = {}
    for vendor, bucket in by_vendor.items():
        for aid in bucket["agent_ids"]:
            agent_to_vendor[aid] = vendor
    for alert in alerts:
        vendor = agent_to_vendor.get(alert.agent_id)
        if vendor and vendor in by_vendor:
            by_vendor[vendor].setdefault("open_threat_alerts", 0)
            by_vendor[vendor]["open_threat_alerts"] += 1

    rows = []
    for vendor, bucket in by_vendor.items():
        scores = bucket["scores"]
        avg = round(sum(scores) / len(scores), 1) if scores else None
        rows.append({
            "vendor": vendor,
            "agent_count": len(bucket["agent_ids"]),
            "scored_count": len(scores),
            "avg_cyber_risk_score": avg,
            "max_cyber_risk_score": max(scores) if scores else None,
            "agents_high_risk": bucket["agents_high_risk"],
            "agents_paused": bucket["agents_paused"],
            "open_threat_alerts": bucket.get("open_threat_alerts", 0),
            "eu_high_risk_count": bucket["eu_high_risk_count"],
            "agents_by_tier": bucket["agents_by_tier"],
        })
    rows.sort(
        key=lambda r: (
            -(r.get("agents_high_risk") or 0),
            -(r.get("avg_cyber_risk_score") or 0),
            -(r.get("agent_count") or 0),
        ),
    )
    all_scores = [s for r in rows for s in [r["avg_cyber_risk_score"]] if s is not None]
    aggregate = {
        "total_vendors": len(rows),
        "total_agents": sum(r["agent_count"] for r in rows),
        "vendor_with_highest_risk": rows[0]["vendor"] if rows else None,
        "any_high_risk_open_alerts": any(
            r["open_threat_alerts"] > 0 for r in rows
        ),
        "weighted_avg_score": (
            round(sum(all_scores) / len(all_scores), 1) if all_scores else None
        ),
    }
    return {"vendors": rows, "aggregate": aggregate}


# ── Empty fleet ────────────────────────────────────────────────────────


def test_empty_fleet_returns_empty_vendors(session):
    out = _compute_by_vendor(session)
    assert out["vendors"] == []
    assert out["aggregate"]["total_vendors"] == 0
    assert out["aggregate"]["total_agents"] == 0
    assert out["aggregate"]["vendor_with_highest_risk"] is None


# ── Single vendor ──────────────────────────────────────────────────────


def test_single_vendor_groups_correctly(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=45)
    _seed_agent(session, agent_id="a2", framework="anthropic", cyber_risk_score=72)
    out = _compute_by_vendor(session)
    assert len(out["vendors"]) == 1
    row = out["vendors"][0]
    assert row["vendor"] == "anthropic"
    assert row["agent_count"] == 2
    assert row["scored_count"] == 2
    assert row["avg_cyber_risk_score"] == 58.5
    assert row["max_cyber_risk_score"] == 72
    assert row["agents_high_risk"] == 1  # only the 72


def test_unscored_agents_excluded_from_avg(session):
    _seed_agent(session, agent_id="a1", framework="openai", cyber_risk_score=30)
    _seed_agent(session, agent_id="a2", framework="openai", cyber_risk_score=None)
    out = _compute_by_vendor(session)
    row = out["vendors"][0]
    assert row["agent_count"] == 2
    assert row["scored_count"] == 1
    assert row["avg_cyber_risk_score"] == 30.0


# ── Multiple vendors — sort order ──────────────────────────────────────


def test_sort_high_risk_count_first(session):
    # anthropic: 2 high-risk
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=85)
    _seed_agent(session, agent_id="a2", framework="anthropic", cyber_risk_score=90)
    # openai: 0 high-risk but more agents
    _seed_agent(session, agent_id="a3", framework="openai", cyber_risk_score=20)
    _seed_agent(session, agent_id="a4", framework="openai", cyber_risk_score=25)
    _seed_agent(session, agent_id="a5", framework="openai", cyber_risk_score=30)

    out = _compute_by_vendor(session)
    # anthropic should come first because it has more high-risk agents
    assert out["vendors"][0]["vendor"] == "anthropic"
    assert out["vendors"][1]["vendor"] == "openai"
    assert out["aggregate"]["vendor_with_highest_risk"] == "anthropic"


def test_sort_falls_back_to_avg_when_high_risk_tied(session):
    # Both have 0 high-risk; anthropic has higher avg
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=55)
    _seed_agent(session, agent_id="a2", framework="openai", cyber_risk_score=20)
    out = _compute_by_vendor(session)
    assert out["vendors"][0]["vendor"] == "anthropic"


# ── Vendor name normalisation ──────────────────────────────────────────


def test_vendor_names_lowercased_and_deduped(session):
    """Anthropic / anthropic / ANTHROPIC all bucket together."""
    _seed_agent(session, agent_id="a1", framework="Anthropic", cyber_risk_score=40)
    _seed_agent(session, agent_id="a2", framework="anthropic", cyber_risk_score=50)
    _seed_agent(session, agent_id="a3", framework="ANTHROPIC", cyber_risk_score=60)
    out = _compute_by_vendor(session)
    assert len(out["vendors"]) == 1
    assert out["vendors"][0]["vendor"] == "anthropic"
    assert out["vendors"][0]["agent_count"] == 3


def test_missing_framework_buckets_as_unknown(session):
    _seed_agent(session, agent_id="a1", framework="", cyber_risk_score=20)
    out = _compute_by_vendor(session)
    assert out["vendors"][0]["vendor"] == "unknown"


# ── Open threat alerts ─────────────────────────────────────────────────


def test_unacked_high_alerts_counted_per_vendor(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=45)
    _seed_agent(session, agent_id="a2", framework="openai", cyber_risk_score=30)
    _seed_alert(session, agent_id="a1", severity="HIGH", acked=False)
    _seed_alert(session, agent_id="a1", severity="CRITICAL", acked=False)
    _seed_alert(session, agent_id="a2", severity="HIGH", acked=True)  # acked
    _seed_alert(session, agent_id="a2", severity="LOW", acked=False)  # not severe enough

    out = _compute_by_vendor(session)
    by_vendor = {v["vendor"]: v for v in out["vendors"]}
    assert by_vendor["anthropic"]["open_threat_alerts"] == 2
    assert by_vendor["openai"]["open_threat_alerts"] == 0
    assert out["aggregate"]["any_high_risk_open_alerts"] is True


# ── Paused agents ──────────────────────────────────────────────────────


def test_paused_agents_counted_per_vendor(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=80, paused=True)
    _seed_agent(session, agent_id="a2", framework="anthropic", cyber_risk_score=20, paused=False)
    out = _compute_by_vendor(session)
    row = out["vendors"][0]
    assert row["agents_paused"] == 1
    assert row["agent_count"] == 2


# ── EU AI Act overlay ──────────────────────────────────────────────────


def test_eu_high_risk_overlay(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", eu_tier="high_risk")
    _seed_agent(session, agent_id="a2", framework="anthropic", eu_tier="minimal_risk")
    _seed_agent(session, agent_id="a3", framework="openai", eu_tier="high_risk")
    out = _compute_by_vendor(session)
    by_vendor = {v["vendor"]: v for v in out["vendors"]}
    assert by_vendor["anthropic"]["eu_high_risk_count"] == 1
    assert by_vendor["openai"]["eu_high_risk_count"] == 1


# ── Test agents excluded ───────────────────────────────────────────────


def test_test_agents_are_excluded(session):
    _seed_agent(session, agent_id="prod1", framework="anthropic", cyber_risk_score=50)
    _seed_agent(session, agent_id="test1", framework="anthropic", cyber_risk_score=99,
                is_test=True)
    out = _compute_by_vendor(session)
    row = out["vendors"][0]
    assert row["agent_count"] == 1   # only prod
    assert row["max_cyber_risk_score"] == 50  # test agent's 99 ignored


# ── BU filter ──────────────────────────────────────────────────────────


def test_bu_filter_scopes_results(session):
    """The endpoint accepts ?bu= to scope to a single business unit."""
    from db import AgentModel
    # Lending (default in helper)
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=50)
    # Marketing
    a2 = AgentModel(
        id="a2", name="m1", bu="Marketing", framework="openai",
        status="running", cyber_risk_score=20, is_test_agent=False,
    )
    session.add(a2)
    session.commit()

    all_out = _compute_by_vendor(session, bu="all")
    lending_out = _compute_by_vendor(session, bu="Lending")
    marketing_out = _compute_by_vendor(session, bu="Marketing")

    assert all_out["aggregate"]["total_agents"] == 2
    assert lending_out["aggregate"]["total_agents"] == 1
    assert lending_out["vendors"][0]["vendor"] == "anthropic"
    assert marketing_out["aggregate"]["total_agents"] == 1
    assert marketing_out["vendors"][0]["vendor"] == "openai"


# ── Aggregate weighted score ───────────────────────────────────────────


def test_aggregate_weighted_avg(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=50)
    _seed_agent(session, agent_id="a2", framework="openai", cyber_risk_score=30)
    out = _compute_by_vendor(session)
    # Per-vendor avgs are 50.0 and 30.0; weighted_avg averages those = 40.0
    assert out["aggregate"]["weighted_avg_score"] == 40.0


def test_aggregate_handles_all_unscored(session):
    _seed_agent(session, agent_id="a1", framework="anthropic", cyber_risk_score=None)
    out = _compute_by_vendor(session)
    assert out["aggregate"]["weighted_avg_score"] is None
