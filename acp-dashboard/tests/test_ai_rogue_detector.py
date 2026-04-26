"""Tests for ai_rogue_detector — v54.0 Mythos rogue scanner.

Uses an in-memory SQLite engine + Base.metadata.create_all to mount the
real ORM models without running Alembic. Each test seeds synthetic rows
and asserts the detector emits (or doesn't emit) the right alert.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def session():
    """Fresh in-memory SQLite, all tables created from the live ORM."""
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


def _make_agent(
    s, *, agent_id: str, name: str, status: str = "running",
    last_heartbeat: datetime | None = None, sub_agents: list[dict] | None = None,
    cost_usd: float = 0.0, agent_code: str | None = None,
    is_test_agent: bool = False,
):
    from db import AgentModel
    a = AgentModel(
        id=agent_id, name=name, status=status,
        last_heartbeat=last_heartbeat,
        sub_agents_json=json.dumps(sub_agents or []),
        cost_usd=cost_usd,
        agent_code=agent_code,
        is_test_agent=is_test_agent,
        bu="ops", framework="langgraph",
    )
    s.add(a)
    s.commit()
    return a


# ── Detector 1: heartbeat silence ───────────────────────────────────────

def test_heartbeat_silence_flags_running_agent_with_stale_heartbeat(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_silent", name="GhostBot", status="running",
                last_heartbeat=now - timedelta(seconds=600))  # 10 min stale → HIGH
    _make_agent(session, agent_id="ag_fresh", name="LiveBot", status="running",
                last_heartbeat=now - timedelta(seconds=15))  # fresh → ignored
    _make_agent(session, agent_id="ag_idle", name="IdleBot", status="idle",
                last_heartbeat=now - timedelta(hours=2))  # not running → ignored

    alerts = detect_heartbeat_silence(session, now=now)

    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_silent"
    assert a["issue_type"] == "heartbeat_silence"
    assert a["severity"] == "HIGH"  # 600s gap → HIGH bucket
    assert a["signature"] == "heartbeat_silence:ag_silent"
    # action_cta has Pause + Kill wired with agent_id
    actions = a["action_cta"]
    assert any(act.get("action") == "pause_agent" and act.get("agent_id") == "ag_silent"
               for act in actions)


def test_heartbeat_silence_skips_test_agents(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_test", name="TestBot", status="running",
                last_heartbeat=now - timedelta(minutes=20),
                is_test_agent=True)
    alerts = detect_heartbeat_silence(session, now=now)
    assert alerts == []


def test_heartbeat_severity_scales_with_gap(session):
    from ai_rogue_detector import detect_heartbeat_silence
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_med", name="MedBot", status="running",
                last_heartbeat=now - timedelta(seconds=120))  # 2m → MEDIUM
    _make_agent(session, agent_id="ag_crit", name="CritBot", status="running",
                last_heartbeat=now - timedelta(minutes=20))  # 20m → CRITICAL
    alerts = {a["agent_id"]: a["severity"] for a in detect_heartbeat_silence(session, now=now)}
    assert alerts["ag_med"] == "MEDIUM"
    assert alerts["ag_crit"] == "CRITICAL"


# ── Detector 2: fresh incidents ─────────────────────────────────────────

def test_fresh_incidents_flags_recent_p1_p2(session):
    from ai_rogue_detector import detect_fresh_incidents
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    # P1 fresh, OPEN → CRITICAL
    session.add(IncidentModel(
        id="INC-1", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_a", agent_name="AgentA", title="PII leak",
        status="OPEN", created_at=now - timedelta(minutes=2),
    ))
    # P2 fresh, INVESTIGATING → HIGH
    session.add(IncidentModel(
        id="INC-2", incident_type="DRIFT", severity="P2",
        agent_id="ag_b", agent_name="AgentB", title="Drift",
        status="INVESTIGATING", created_at=now - timedelta(minutes=10),
    ))
    # P1 already resolved → ignored
    session.add(IncidentModel(
        id="INC-3", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_c", title="Old PII",
        status="RESOLVED", created_at=now - timedelta(minutes=5),
    ))
    # P3 fresh → ignored (only P1/P2)
    session.add(IncidentModel(
        id="INC-4", incident_type="DRIFT", severity="P3",
        agent_id="ag_d", title="Minor",
        status="OPEN", created_at=now - timedelta(minutes=3),
    ))
    # P1 stale (>15 min) → ignored
    session.add(IncidentModel(
        id="INC-5", incident_type="PII_LEAK", severity="P1",
        agent_id="ag_e", title="Stale",
        status="OPEN", created_at=now - timedelta(minutes=30),
    ))
    session.commit()

    alerts = detect_fresh_incidents(session, now=now)
    sev = {a["context"]["incident_id"]: a["severity"] for a in alerts}
    assert sev == {"INC-1": "CRITICAL", "INC-2": "HIGH"}


# ── Detector 3: control spike ───────────────────────────────────────────

def test_control_spike_detects_3x_burst(session):
    from ai_rogue_detector import detect_control_spike
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    # Current 10-min window: 6 incidents on (ag_x, PII_LEAK)
    for i in range(6):
        session.add(IncidentModel(
            id=f"CUR-{i}", incident_type="PII_LEAK", severity="P3",
            agent_id="ag_x", title="cur", status="OPEN",
            created_at=now - timedelta(minutes=2),
        ))
    # Baseline 24h ago, same window length: 1 incident → ratio 6x
    session.add(IncidentModel(
        id="BASE-1", incident_type="PII_LEAK", severity="P3",
        agent_id="ag_x", title="baseline", status="RESOLVED",
        created_at=now - timedelta(hours=24, minutes=2),
    ))
    # Different agent, only 2 incidents → below min_count(3)
    for i in range(2):
        session.add(IncidentModel(
            id=f"OTHER-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_y", title="quiet", status="OPEN",
            created_at=now - timedelta(minutes=3),
        ))
    session.commit()

    alerts = detect_control_spike(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_x"
    assert a["context"]["incident_type"] == "PII_LEAK"
    assert a["context"]["current_count"] == 6
    assert a["context"]["baseline_count"] == 1
    assert a["context"]["ratio"] >= 3.0
    assert a["severity"] in ("CRITICAL", "HIGH")
    assert a["signature"] == "control_spike:ag_x:PII_LEAK"


def test_control_spike_below_threshold_is_silent(session):
    from ai_rogue_detector import detect_control_spike
    from db import IncidentModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    # 3 current vs 2 baseline → 1.5x, under threshold
    for i in range(3):
        session.add(IncidentModel(
            id=f"CUR-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_z", title="x", status="OPEN",
            created_at=now - timedelta(minutes=4),
        ))
    for i in range(2):
        session.add(IncidentModel(
            id=f"BASE-{i}", incident_type="DRIFT", severity="P3",
            agent_id="ag_z", title="x", status="OPEN",
            created_at=now - timedelta(hours=24, minutes=4),
        ))
    session.commit()
    alerts = detect_control_spike(session, now=now, ratio_threshold=3.0)
    assert alerts == []


# ── Detector 4: budget runaway ──────────────────────────────────────────

def test_budget_runaway_detects_2x_burn(session):
    from ai_rogue_detector import detect_budget_runaway
    from db import TraceSpanModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_burn", name="BurnBot", status="running")

    # Recent 60 min: $5
    for i in range(5):
        session.add(TraceSpanModel(
            id=f"recent-{i}", trace_id=f"t{i}", agent_id="ag_burn",
            cost_usd=1.0, started_at=now - timedelta(minutes=10),
        ))
    # 24h baseline including recent: $24 total → $1/h average
    # We need extra historical span so baseline_hourly = ($24 - 5) / 24 ≈ $0.79/h is wrong;
    # baseline_hourly = $24 / 24 = $1/h, recent = $5 → ratio 5x.
    for i in range(19):
        session.add(TraceSpanModel(
            id=f"hist-{i}", trace_id=f"th{i}", agent_id="ag_burn",
            cost_usd=1.0, started_at=now - timedelta(hours=10, minutes=i),
        ))
    session.commit()

    alerts = detect_budget_runaway(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_burn"
    assert a["context"]["ratio"] >= 2.0
    assert a["severity"] in ("CRITICAL", "HIGH", "MEDIUM")
    assert a["signature"] == "budget_runaway:ag_burn"


def test_budget_runaway_ignores_dust(session):
    from ai_rogue_detector import detect_budget_runaway
    from db import TraceSpanModel
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_dust", name="DustBot", status="running")
    session.add(TraceSpanModel(
        id="dust-1", trace_id="t1", agent_id="ag_dust",
        cost_usd=0.001, started_at=now - timedelta(minutes=10),
    ))
    session.commit()
    alerts = detect_budget_runaway(session, now=now)
    assert alerts == []  # below min_recent_usd=0.10


# ── Detector 5: undeclared sub-agent ────────────────────────────────────

def test_undeclared_subagent_flags_cross_agent_invocation(session):
    from ai_rogue_detector import detect_undeclared_subagent
    from db import AuditModel
    now = datetime(2026, 4, 26, 12, 0, 0)

    _make_agent(session, agent_id="ag_parent", name="ParentBot",
                sub_agents=[{"name": "ResearchAgent", "tier": "TIER_2"}])
    _make_agent(session, agent_id="ag_shadow", name="ShadowAgent",
                agent_code="SHADOW-01")

    # Declared call → ignored
    session.add(AuditModel(
        id="aud-1", agent_id="ag_parent", tool_name="ResearchAgent_search",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    # Cross-agent invocation matching ag_shadow's name → flagged
    session.add(AuditModel(
        id="aud-2", agent_id="ag_parent", tool_name="invoke_ShadowAgent",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    # Plain tool_call not matching any agent → ignored
    session.add(AuditModel(
        id="aud-3", agent_id="ag_parent", tool_name="http_get",
        bu="ops", span_type="tool_call",
        created_at=now - timedelta(minutes=2),
    ))
    session.commit()

    alerts = detect_undeclared_subagent(session, now=now)
    assert len(alerts) == 1
    a = alerts[0]
    assert a["agent_id"] == "ag_parent"
    assert "ShadowAgent" in a["context"]["tool_name"]
    assert a["context"]["looks_like_agent_id"] == "ag_shadow"
    assert a["severity"] == "HIGH"


# ── scan_all integration ────────────────────────────────────────────────

def test_scan_all_runs_every_detector(session):
    """scan_all should never raise, and merges results from all five
    detectors. Empty DB → empty list."""
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 26, 12, 0, 0)
    assert scan_all(session, now=now) == []


def test_scan_all_returns_dicts_with_expected_keys(session):
    """Sanity — every alert in scan_all output has the canonical
    keys, regardless of which detectors fired.

    v57.0: scan_all also runs the daily threat-intel pulse, which
    surfaces an INFO alert for any non-test agent matching the
    advisory feed. The original test asserted len==1 (heartbeat
    only); now it accepts ≥1 (heartbeat + intel pulse) and checks
    the canonical-key invariant on every alert.
    """
    from ai_rogue_detector import scan_all
    now = datetime(2026, 4, 26, 12, 0, 0)
    _make_agent(session, agent_id="ag_silent", name="Silent", status="running",
                last_heartbeat=now - timedelta(minutes=20))
    alerts = scan_all(session, now=now)
    assert len(alerts) >= 1
    required = {"severity", "issue_type", "agent_id", "title", "message",
                "action_cta", "signature", "context"}
    issue_types = {a["issue_type"] for a in alerts}
    assert "heartbeat_silence" in issue_types
    for a in alerts:
        missing = required - set(a.keys())
        assert not missing, f"alert missing keys {missing}: {a}"
