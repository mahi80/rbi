"""Phase 0.2 — HITL cards become dashboard approvals; decisions come back.

A fake transport stands in for the dashboard; no network, no SDK needed.
"""

from __future__ import annotations

import io

import pytest

from aegis.agents.response.agent import ResponseAgent
from aegis.agents.shared.evidence_chain import EvidenceChain, RecommendedAction
from aegis.hitl import DashboardHITL, hitl_from_env


class FakeDashboard:
    """Records what the agent sends and lets a test decide approvals."""

    def __init__(self, *, fail=False):
        self.calls: list[tuple[str, str, dict | None, dict]] = []
        self.statuses: dict[str, dict] = {}
        self.fail = fail

    def __call__(self, method, url, json_body, headers, timeout):
        self.calls.append((method, url, json_body, headers))
        if self.fail:
            raise ConnectionError("dashboard down")
        if url.endswith("/api/approvals/create"):
            self.statuses[json_body["id"]] = {"status": "pending"}
            return {"status": "pending", "approval_id": json_body["id"]}
        approval_id = url.rsplit("/", 2)[-2]
        return {"approval_id": approval_id, **self.statuses.get(approval_id, {"error": "not found"})}

    def decide(self, approval_id, status, by="ciso@bank.in", reason=""):
        self.statuses[approval_id] = {"status": status, "decided_by": by, "reject_reason": reason}


def _chain(alert_id="web-001"):
    chain = EvidenceChain(alert_id=alert_id, investigated_by="perimeter", verdict="malicious", confidence=0.91)
    chain.specialist_invocations.append("perimeter")
    chain.recommended_actions.append(RecommendedAction(
        action_type="throttle", target="203.0.113.7", reasoning="burst", requires_hitl=False, confidence=0.9))
    chain.recommended_actions.append(RecommendedAction(
        action_type="block", target="203.0.113.7", reasoning="credential stuffing from this ASN",
        requires_hitl=False, confidence=0.93))
    chain.integrity_hash = f"sha256:{alert_id}"  # set by AuditLog.append in the real pipeline
    return chain.finalize()


def _hitl(dash, **kw):
    return DashboardHITL("https://dash.test", "k3y", agent_name="aegis-soc-orchestrator", bu="Security",
                         transport=dash, **kw)


def test_hitl_card_is_filed_as_a_dashboard_approval_not_printed():
    dash = FakeDashboard()
    out = io.StringIO()
    agent = ResponseAgent(hitl=_hitl(dash), hitl_stream=out)
    summary = agent.execute(_chain())

    assert [a.action.action_type for a in summary.executed] == ["throttle"]
    assert [a.action.action_type for a in summary.hitl_queue] == ["block"]
    assert "dashboard approval aegis_web-001_block_" in summary.hitl_queue[0].note
    assert out.getvalue() == ""  # no stdout card

    method, url, body, headers = dash.calls[0]
    assert (method, url) == ("POST", "https://dash.test/api/approvals/create")
    assert headers["X-API-Key"] == "k3y"
    assert body["agent"] == "aegis-soc-orchestrator" and body["bu"] == "Security" and body["tier"] == "TIER_2"
    assert body["action"] == "block -> 203.0.113.7"
    args = body["args"]
    assert args["source"] == "aegis" and args["alert_id"] == "web-001"
    assert args["verdict"] == "malicious" and args["chain_confidence"] == 0.91
    assert args["integrity_hash"] == "sha256:web-001" and args["specialists"] == ["perimeter"]
    assert "payload" not in args  # the approver sees the decision context, never the raw alert


def test_dashboard_down_falls_back_to_the_stdout_card():
    dash = FakeDashboard(fail=True)
    out = io.StringIO()
    agent = ResponseAgent(hitl=_hitl(dash), hitl_stream=out)
    summary = agent.execute(_chain())
    assert "[HITL APPROVAL REQUEST]" in out.getvalue()
    assert "dashboard approval" not in summary.hitl_queue[0].note


def test_sync_executes_approved_and_records_rejected():
    dash = FakeDashboard()
    hitl = _hitl(dash)
    agent = ResponseAgent(hitl=hitl, hitl_stream=io.StringIO())
    agent.execute(_chain("web-001"))
    agent.execute(_chain("web-002"))
    assert len(hitl.pending) == 2
    assert agent.sync_hitl() == []  # still pending on the dashboard

    ids = [p.approval_id for p in hitl.pending]
    dash.decide(ids[0], "approved", by="ciso@bank.in")
    dash.decide(ids[1], "rejected", by="soc-lead@bank.in", reason="known partner scanner")
    decisions = agent.sync_hitl()

    assert {d.status for d in decisions} == {"approved", "rejected"}
    approved = next(d for d in decisions if d.status == "approved")
    assert approved.executed.status == "executed" and "ciso@bank.in" in approved.executed.note
    rejected = next(d for d in decisions if d.status == "rejected")
    assert rejected.executed is None and rejected.reason == "known partner scanner"
    assert hitl.pending == [] and len(hitl.decisions) == 2
    assert agent._high_impact_counter == 1  # only the approved action consumed the blast-radius budget


def test_request_is_idempotent_per_alert_action_target():
    dash = FakeDashboard()
    hitl = _hitl(dash)
    chain = _chain()
    first = hitl.request(chain.recommended_actions[1], chain)
    second = hitl.request(chain.recommended_actions[1], chain)
    assert first == second and len(dash.calls) == 1


def test_expiry_settles_old_requests_without_executing():
    dash = FakeDashboard()
    hitl = _hitl(dash)
    agent = ResponseAgent(hitl=hitl, hitl_stream=io.StringIO())
    agent.execute(_chain())
    hitl.pending[0].requested_at -= 10_000
    decisions = agent.sync_hitl(max_age_sec=3600)
    assert decisions[0].status == "expired" and decisions[0].executed is None
    assert hitl.pending == []


def test_hitl_from_env(monkeypatch):
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    assert hitl_from_env() is None
    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dash.example/")
    monkeypatch.setenv("ACP_API_KEY", "abc")
    h = hitl_from_env()
    assert h is not None and h.dashboard_url == "https://dash.example" and h.api_key == "abc"


def test_no_transport_keeps_the_old_behaviour():
    out = io.StringIO()
    agent = ResponseAgent(hitl_stream=out)
    summary = agent.execute(_chain())
    assert "[HITL APPROVAL REQUEST]" in out.getvalue()
    assert agent.sync_hitl() == []
    assert len(summary.hitl_queue) == 1
