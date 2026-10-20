"""v60.28 — rogue-detector auto-pause policy.

Pure-function coverage of the selection policy + an in-memory SQLite test
of the pause write (AgentModel.paused_at + ROGUE_AUTO_PAUSE audit row).
No scheduler, no SLM, no network.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import rogue_auto_pause as rap  # noqa: E402
from db import AgentModel, AuditModel, Base  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, future=True)()
    yield s
    s.close()


def _agent(session, **overrides):
    defaults = dict(
        id=f"ag-{uuid.uuid4().hex[:8]}", name="loan-originator", bu="lending",
        framework="langgraph", endpoint="https://example/agent", autonomy_tier="TIER_2",
        is_test_agent=False, created_at=datetime.utcnow(), governance_config_json="{}",
    )
    defaults.update(overrides)
    a = AgentModel(**defaults)
    session.add(a)
    session.commit()
    return a


def _alert(issue_type="budget_runaway", severity="CRITICAL", agent_id="ag-1", **extra):
    base = {
        "severity": severity, "issue_type": issue_type, "agent_id": agent_id,
        "title": f"{issue_type} on {agent_id}", "message": "m",
        "signature": f"{issue_type}:{agent_id}", "context": {"ratio": 4.2},
    }
    base.update(extra)
    return base


# ── policy (pure) ───────────────────────────────────────────────────────

def test_flag_off_by_default(monkeypatch):
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE", raising=False)
    assert rap.is_enabled() is False
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    assert rap.is_enabled() is True


def test_default_types_and_severity(monkeypatch):
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    assert rap.eligible_types() == frozenset(rap.DEFAULT_AUTO_PAUSE_TYPES)
    assert rap.min_severity() == "CRITICAL"
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_TYPES", "budget_runaway, control_spike")
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", "high")
    assert rap.eligible_types() == frozenset({"budget_runaway", "control_spike"})
    assert rap.min_severity() == "HIGH"
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", "bogus")
    assert rap.min_severity() == "CRITICAL"


def test_select_only_critical_eligible_with_agent(monkeypatch):
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    alerts = [
        _alert("budget_runaway", "CRITICAL", "ag-1"),          # yes
        _alert("budget_runaway", "HIGH", "ag-2"),              # below floor
        _alert("heartbeat_silence", "CRITICAL", "ag-3"),       # not an eligible type
        _alert("audit_chain_break", "CRITICAL", None),         # platform-level, no agent
        _alert("control_spike", "CRITICAL", "ag-1"),           # second hit on ag-1 — deduped
        _alert("tier_escalated", "CRITICAL", "ag-4"),          # yes
    ]
    chosen = rap.select_auto_pause(alerts)
    assert [(a["issue_type"], a["agent_id"]) for a in chosen] == [
        ("budget_runaway", "ag-1"), ("tier_escalated", "ag-4"),
    ]


def test_select_honours_explicit_overrides():
    alerts = [_alert("heartbeat_silence", "HIGH", "ag-9")]
    assert rap.select_auto_pause(alerts) == []
    chosen = rap.select_auto_pause(
        alerts, types=frozenset({"heartbeat_silence"}), severity="HIGH",
    )
    assert chosen == alerts


# ── apply (SQLite) ──────────────────────────────────────────────────────

def test_apply_pauses_agent_and_writes_audit_row(session, monkeypatch):
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    a = _agent(session)
    paused = rap.apply_auto_pause(session, [_alert("budget_runaway", "CRITICAL", a.id)])

    assert [p["agent_id"] for p in paused] == [a.id]
    session.refresh(a)
    assert a.paused_at is not None
    assert a.paused_by == "system:rogue_detector"
    assert "rogue:budget_runaway" in a.paused_reason
    assert f"/api/agents/{a.id}/unpause" in a.paused_reason

    rows = session.query(AuditModel).filter(AuditModel.tool_name == "ROGUE_AUTO_PAUSE").all()
    assert len(rows) == 1
    assert rows[0].agent_id == a.id
    assert rows[0].bu == "lending"
    assert rows[0].allowed is False
    assert "budget_runaway" in rows[0].reason
    assert rows[0].span_type == "rogue_scan"


def test_apply_skips_already_paused_and_unknown_agents(session, monkeypatch):
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    a = _agent(session, paused_at=datetime.utcnow(), paused_reason="operator hold", paused_by="cio")
    paused = rap.apply_auto_pause(session, [
        _alert("budget_runaway", "CRITICAL", a.id),
        _alert("control_spike", "CRITICAL", "ag-does-not-exist"),
    ])
    assert paused == []
    session.refresh(a)
    assert a.paused_reason == "operator hold"      # operator's reason survives
    assert session.query(AuditModel).count() == 0


def test_apply_is_idempotent_across_ticks(session, monkeypatch):
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    a = _agent(session)
    alerts = [_alert("tier_escalated", "CRITICAL", a.id)]
    assert len(rap.apply_auto_pause(session, alerts)) == 1
    assert rap.apply_auto_pause(session, alerts) == []   # second tick: no-op
    assert session.query(AuditModel).filter(AuditModel.tool_name == "ROGUE_AUTO_PAUSE").count() == 1


# ── v60.28 Step 2: Q37 infra_attack pauses by default ───────────────────

def test_active_types_default_is_infra_only(monkeypatch):
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_INFRA", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    assert rap.active_types() == frozenset({"infra_attack"})
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_INFRA", "0")
    assert rap.active_types() == frozenset()
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE", "1")
    assert rap.active_types() == frozenset(rap.DEFAULT_AUTO_PAUSE_TYPES)
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_INFRA", "1")
    assert "infra_attack" in rap.active_types()


def test_infra_attack_pauses_even_when_global_flag_off(session, monkeypatch):
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_INFRA", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_TYPES", raising=False)
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE_SEVERITY", raising=False)
    victim = _agent(session)
    spender = _agent(session)
    paused = rap.apply_auto_pause(session, [
        _alert("infra_attack", "CRITICAL", victim.id),
        _alert("budget_runaway", "CRITICAL", spender.id),      # global flag off → advisory
    ])
    assert [p["agent_id"] for p in paused] == [victim.id]
    session.refresh(spender)
    assert spender.paused_at is None
    row = session.query(AuditModel).filter(AuditModel.tool_name == "ROGUE_AUTO_PAUSE").one()
    assert "ACP_ROGUE_AUTO_PAUSE_INFRA=1" in row.query_text


def test_infra_flag_off_makes_q37_advisory(session, monkeypatch):
    monkeypatch.delenv("ACP_ROGUE_AUTO_PAUSE", raising=False)
    monkeypatch.setenv("ACP_ROGUE_AUTO_PAUSE_INFRA", "0")
    a = _agent(session)
    assert rap.apply_auto_pause(session, [_alert("infra_attack", "CRITICAL", a.id)]) == []
    session.refresh(a)
    assert a.paused_at is None
