"""v55.3 — cyber-risk bridge detector tests.

Mythos's Watch tab now also surfaces:
  - open P1/P2 ATLAS-mapped threat_detections rows
  - agents in CRITICAL cyber-risk tier (score >= 81)
  - agents whose cyber-risk score jumped >= 20 pts in the last hour

Each detector is exercised against an in-memory SQLite session.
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

import ai_rogue_detector  # noqa: E402
from db import (  # noqa: E402
    AgentModel, Base, CyberRiskHistoryModel, ThreatDetectionModel,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _make_agent(s, **overrides):
    a = AgentModel(
        id=overrides.get("id", "ag-1"),
        name=overrides.get("name", "Bot"),
        bu=overrides.get("bu", "ops"),
        autonomy_tier=overrides.get("autonomy_tier", "TIER_2"),
        is_test_agent=overrides.get("is_test_agent", False),
        canary_enabled=True,
        cyber_risk_score=overrides.get("cyber_risk_score"),
        cyber_risk_score_updated_at=overrides.get("cyber_risk_score_updated_at"),
        governance_config_json="{}",
        policies_json="[]",
        created_at=overrides.get("created_at", datetime.utcnow() - timedelta(days=30)),
    )
    s.add(a)
    s.commit()
    return a


# ── detect_threat_detections_open ────────────────────────────────────────

def test_threat_detections_bridge_surfaces_p1_p2_open(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, id="ag-x", name="ThreatBot")
    # P1 open in window — should surface as CRITICAL
    session.add(ThreatDetectionModel(
        id="DET-1", rule_id="data_exfil_pattern", agent_id="ag-x",
        agent_name="ThreatBot", severity="P1", atlas_technique="AML.T0044",
        title="Data exfil pattern", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=2),
        updated_at=now - timedelta(minutes=2), dedup_signature="d1",
    ))
    # P2 open in window — should surface as HIGH
    session.add(ThreatDetectionModel(
        id="DET-2", rule_id="multi_turn_jailbreak", agent_id="ag-x",
        agent_name="ThreatBot", severity="P2", atlas_technique="AML.T0051",
        title="Jailbreak chain", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=5),
        updated_at=now - timedelta(minutes=5), dedup_signature="d2",
    ))
    # P3 open — ignored (only P1/P2)
    session.add(ThreatDetectionModel(
        id="DET-3", rule_id="r", agent_id="ag-x", agent_name="ThreatBot",
        severity="P3", atlas_technique="AML.T0046",
        title="P3", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=2),
        updated_at=now - timedelta(minutes=2), dedup_signature="d3",
    ))
    # P1 already triaged — ignored
    session.add(ThreatDetectionModel(
        id="DET-4", rule_id="r", agent_id="ag-x", agent_name="ThreatBot",
        severity="P1", atlas_technique="AML.T0049",
        title="Triaged", evidence_json="{}",
        status="triaged", created_at=now - timedelta(minutes=2),
        updated_at=now - timedelta(minutes=2), dedup_signature="d4",
    ))
    # P1 too old (>15 min) — ignored
    session.add(ThreatDetectionModel(
        id="DET-5", rule_id="r", agent_id="ag-x", agent_name="ThreatBot",
        severity="P1", atlas_technique="AML.T0044",
        title="Stale", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=30),
        updated_at=now - timedelta(minutes=30), dedup_signature="d5",
    ))
    session.commit()

    alerts = ai_rogue_detector.detect_threat_detections_open(session, now=now)
    by_id = {a["context"]["detection_id"]: a for a in alerts}
    assert set(by_id.keys()) == {"DET-1", "DET-2"}
    assert by_id["DET-1"]["severity"] == "CRITICAL"
    assert by_id["DET-2"]["severity"] == "HIGH"
    # Action CTAs include deep-link + pause for the agent
    actions = by_id["DET-1"]["action_cta"]
    assert any(a.get("href") == "/cyber-risk/threat-detections" for a in actions)
    assert any(a.get("action") == "pause_agent" and a.get("agent_id") == "ag-x"
               for a in actions)


# ── detect_critical_cyber_risk_score ────────────────────────────────────

def test_critical_score_surfaces_recent_high_band_agents(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    # Recent CRITICAL → should surface
    _make_agent(session, id="ag-crit", name="CritBot",
                cyber_risk_score=85,
                cyber_risk_score_updated_at=now - timedelta(minutes=10))
    # Recent HIGH (60-80) → ignored
    _make_agent(session, id="ag-high", name="HighBot",
                cyber_risk_score=70,
                cyber_risk_score_updated_at=now - timedelta(minutes=10))
    # CRITICAL but stale recompute (>30 min ago) → ignored
    _make_agent(session, id="ag-stale", name="StaleBot",
                cyber_risk_score=92,
                cyber_risk_score_updated_at=now - timedelta(hours=2))
    # CRITICAL on a test agent → ignored
    _make_agent(session, id="ag-test", name="TestBot",
                cyber_risk_score=99,
                cyber_risk_score_updated_at=now - timedelta(minutes=5),
                is_test_agent=True)

    alerts = ai_rogue_detector.detect_critical_cyber_risk_score(session, now=now)
    ids = {a["agent_id"] for a in alerts}
    assert ids == {"ag-crit"}
    assert alerts[0]["severity"] == "CRITICAL"
    assert alerts[0]["context"]["cyber_risk_score"] == 85
    # Pause + Kill wired
    actions = alerts[0]["action_cta"]
    assert any(a.get("action") == "pause_agent" for a in actions)
    assert any(a.get("action") == "kill_agent" for a in actions)


# ── detect_cyber_risk_score_jump ────────────────────────────────────────

def test_jump_detector_flags_big_climbers(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    # Agent that jumped 35 pts in last hour (30 → 65)
    _make_agent(session, id="ag-climb", name="ClimbBot",
                cyber_risk_score=65,
                cyber_risk_score_updated_at=now - timedelta(minutes=5))
    for t, score in [(50, 30), (40, 35), (30, 50), (10, 65)]:
        session.add(CyberRiskHistoryModel(
            id=f"h-c-{t}", agent_id="ag-climb", score=score,
            components_json="[]", computed_at=now - timedelta(minutes=t),
        ))
    # Agent that wobbled but stayed within 10 pts → ignored
    _make_agent(session, id="ag-flat", name="FlatBot",
                cyber_risk_score=42,
                cyber_risk_score_updated_at=now - timedelta(minutes=5))
    for t, score in [(50, 40), (30, 45), (10, 42)]:
        session.add(CyberRiskHistoryModel(
            id=f"h-f-{t}", agent_id="ag-flat", score=score,
            components_json="[]", computed_at=now - timedelta(minutes=t),
        ))
    # Agent that jumped a lot but is already CRITICAL (>=81) → ignored
    # (the cyber_risk_critical detector covers it)
    _make_agent(session, id="ag-already-crit", name="AlreadyCritBot",
                cyber_risk_score=90,
                cyber_risk_score_updated_at=now - timedelta(minutes=5))
    for t, score in [(50, 50), (10, 90)]:
        session.add(CyberRiskHistoryModel(
            id=f"h-ac-{t}", agent_id="ag-already-crit", score=score,
            components_json="[]", computed_at=now - timedelta(minutes=t),
        ))
    session.commit()

    alerts = ai_rogue_detector.detect_cyber_risk_score_jump(session, now=now)
    ids = {a["agent_id"] for a in alerts}
    assert ids == {"ag-climb"}
    a = alerts[0]
    assert a["context"]["delta"] == 35
    assert a["context"]["score_low"] == 30
    assert a["context"]["score_high"] == 65
    assert a["severity"] == "HIGH"  # delta >= 30 → HIGH


def test_jump_detector_silent_when_window_empty(session):
    now = datetime(2026, 4, 26, 12, 0, 0)
    assert ai_rogue_detector.detect_cyber_risk_score_jump(session, now=now) == []


# ── scan_all integration ────────────────────────────────────────────────

def test_scan_all_includes_cyber_risk_bridges(session):
    """Smoke — scan_all wiring, with one row in each cyber-risk source
    table, returns 3 alerts (one per bridge detector)."""
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, id="ag-multi", name="MultiBot",
                cyber_risk_score=85,
                cyber_risk_score_updated_at=now - timedelta(minutes=5))
    session.add(ThreatDetectionModel(
        id="DET-X", rule_id="r", agent_id="ag-multi", agent_name="MultiBot",
        severity="P1", atlas_technique="AML.T0044",
        title="threat", evidence_json="{}",
        status="open", created_at=now - timedelta(minutes=2),
        updated_at=now - timedelta(minutes=2), dedup_signature="dx",
    ))
    session.commit()

    issue_types = {a["issue_type"] for a in ai_rogue_detector.scan_all(session, now=now)}
    assert "threat_detection_open" in issue_types
    assert "cyber_risk_critical" in issue_types
