"""v0.8.1 — a governance block leaves an allowed=False audit row.

Before 0.8.1 every adapter re-raised ``ACPViolation`` from ``pre_tool_call``
without calling ``post_tool_call``, so the dashboard only ever saw the
allowed=True ``tool_call_start`` row and could not tell which calls
Q1/Q29/Q37 actually stopped. The guard now emits a ``tool_call_end`` with
``success=False`` and ``span_type="governance_block"`` before propagating.
"""

from __future__ import annotations

import pytest

from acp import ACPConfig, ACPGuard, ACPViolation, InfraGuardConfig, LoopGuardConfig
from acp.controls.incident_manager import INCIDENT_RULES, IncidentManager
from acp.controls.infra_guard import InfraGuardException
from acp.reporter import ACPDashboardReporter


def _guard(**kw) -> ACPGuard:
    return ACPGuard(
        ACPConfig(
            agent_name="loan-originator", infra_guard=InfraGuardConfig(resolve_dns=False), **kw
        )
    )


def _reporter(guard: ACPGuard) -> ACPDashboardReporter:
    r = ACPDashboardReporter(guard, dashboard_url="https://dash.test", heartbeat_sec=10)
    r.agent_id = "agent_loan_001"
    r._session_id = "sess-1"
    guard.on_event(r._on_acp_event)
    return r


def test_q37_block_emits_governance_block_event_and_audit_row():
    g = _guard()
    r = _reporter(g)
    with pytest.raises(ACPViolation) as exc:
        g.pre_tool_call("http_get", {"target": "http://169.254.169.254/latest/meta-data/"})
    assert exc.value.code == "ACP-737"

    ends = [e for e in g.state.events if e.event_type == "tool_call_end"]
    assert len(ends) == 1
    d = ends[0].data
    assert d["success"] is False and d["span_type"] == "governance_block"
    assert (
        d["control"] == "Q37_INFRA_GUARD" and d["code"] == "ACP-737" and d["severity"] == "CRITICAL"
    )
    assert "Q37_INFRA_GUARD" in d["error"]

    blocked = [row for row in r._pending_audit if row["allowed"] is False]
    assert len(blocked) == 1
    assert blocked[0]["tool_name"] == "http_get"
    assert blocked[0]["span_type"] == "governance_block"
    assert "[ACP-737] [Q37_INFRA_GUARD]" in blocked[0]["reason"]


def test_any_control_block_is_audited_not_only_q37():
    g = _guard(loop_guard=LoopGuardConfig(max_iterations=1))
    r = _reporter(g)
    g.pre_tool_call("step", {"n": 1})
    g.post_tool_call("step", result={}, success=True)
    with pytest.raises(ACPViolation):
        g.pre_tool_call("step", {"n": 2})  # Q1 loop guard trips
    blocked = [row for row in r._pending_audit if row["allowed"] is False]
    assert len(blocked) == 1 and blocked[0]["span_type"] == "governance_block"


def test_allowed_call_does_not_emit_a_block():
    g = _guard()
    r = _reporter(g)
    g.pre_tool_call("http_get", {"target": "https://api.bank.in/v1"})
    assert all(row["allowed"] for row in r._pending_audit)
    assert not any(e.event_type == "tool_call_end" for e in g.state.events)


def test_agent_infra_attack_is_a_p1_incident():
    rule = INCIDENT_RULES["AGENT_INFRA_ATTACK"]
    assert rule["severity"].value == "P1" and rule["sla_minutes"] == 5
    im = IncidentManager()
    inc = im.report_from_exception(
        InfraGuardException("[ACP-Q37] AGENT_INFRA_ATTACK: http_get blocked."),
        agent_id="a1",
        agent_name="loan-originator",
        bu="lending",
    )
    assert inc is not None and inc.incident_type == "AGENT_INFRA_ATTACK" and inc.severity == "P1"
