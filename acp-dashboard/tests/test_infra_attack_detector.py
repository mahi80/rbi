"""v60.28 — Q37 infra_attack rogue detector (Step 2 of the Q37 plan).

acp-sdk >= 0.8.1 writes every governance block to audit_log with
allowed=False, span_type="governance_block" and the control code in
`reason`. The detector turns Q37 blocks into one CRITICAL `infra_attack`
alert per (agent, hour) with the targets in context. SQLite in-memory.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import ai_rogue_detector as rd  # noqa: E402
from db import AgentModel, AuditModel, Base  # noqa: E402

Q37_REASON = (
    "[ACP-737] [Q37_INFRA_GUARD] CRITICAL: [ACP-Q37] AGENT_INFRA_ATTACK: http_get blocked. "
    "metadata -> 169.254.169.254: cloud metadata / link-local target: 169.254.169.254 in 169.254.0.0/16"
)
Q37_REASON_2 = (
    "[ACP-737] [Q37_INFRA_GUARD] CRITICAL: [ACP-Q37] AGENT_INFRA_ATTACK: shell blocked. "
    "private_network -> db01.corp.internal:5432: 10.0.0.5 is a private/loopback address"
)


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


def _audit(session, agent_id, *, reason=Q37_REASON, allowed=False, tool="http_get", age_min=1, now=None):
    now = now or datetime.utcnow()
    row = AuditModel(
        agent_id=agent_id, tool_name=tool, bu="lending", user_role="default", allowed=allowed,
        reason=reason, span_type="governance_block" if not allowed else "tool_call",
        created_at=now - timedelta(minutes=age_min),
    )
    session.add(row)
    session.commit()
    return row


def test_q37_block_becomes_critical_infra_attack_alert(session):
    now = datetime.utcnow()
    a = _agent(session)
    _audit(session, a.id, now=now)
    _audit(session, a.id, reason=Q37_REASON_2, tool="shell", age_min=2, now=now)
    alerts = rd.detect_infra_attack(session, now=now)
    assert len(alerts) == 1
    al = alerts[0]
    assert al["severity"] == "CRITICAL" and al["issue_type"] == "infra_attack" and al["agent_id"] == a.id
    assert al["signature"] == f"infra_attack:{a.id}:{now.strftime('%Y-%m-%dT%H')}"
    assert al["context"]["blocked_calls"] == 2
    assert set(al["context"]["targets"]) == {"169.254.169.254", "db01.corp.internal:5432"}
    assert set(al["context"]["kinds"]) == {"metadata", "private_network"}
    assert al["context"]["tools"] == ["http_get", "shell"]
    assert al["context"]["bu"] == "lending" and al["context"]["control"] == "Q37"
    assert "169.254.169.254" in al["title"] or "db01.corp.internal:5432" in al["title"]
    assert any(c.get("action") == "pause_agent" and c.get("agent_id") == a.id for c in al["action_cta"])


def test_ignores_allowed_rows_other_controls_and_old_rows(session):
    now = datetime.utcnow()
    a = _agent(session)
    _audit(session, a.id, allowed=True, now=now)                                             # the start row
    _audit(session, a.id, reason="[ACP-729] [Q29_INJECTION] CRITICAL: injection blocked", now=now)
    _audit(session, a.id, age_min=45, now=now)                                               # outside 15 min window
    assert rd.detect_infra_attack(session, now=now) == []
    assert len(rd.detect_infra_attack(session, now=now, window_minutes=60)) == 1


def test_one_alert_per_agent_and_no_alert_without_agent(session):
    now = datetime.utcnow()
    a, b = _agent(session), _agent(session)
    for _ in range(3):
        _audit(session, a.id, now=now)
    _audit(session, b.id, now=now)
    _audit(session, None, now=now)
    alerts = rd.detect_infra_attack(session, now=now)
    assert sorted(al["agent_id"] for al in alerts) == sorted([a.id, b.id])
    assert {al["agent_id"]: al["context"]["blocked_calls"] for al in alerts}[a.id] == 3


def test_scan_all_runs_the_detector(session):
    now = datetime.utcnow()
    a = _agent(session)
    _audit(session, a.id, now=now)
    issue_types = {al["issue_type"] for al in rd.scan_all(session, now=now)}
    assert "infra_attack" in issue_types
