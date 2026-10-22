"""Pending approvals survive a restart (every transport); a decision made while the SOC was down
still executes on the first cycle after it comes back."""

from __future__ import annotations

import json
import logging
import tempfile

import pytest

from aegis.agents.response.agent import ResponseAgent
from aegis.agents.response.connectors import ConnectorRegistry
from aegis.agents.response.connectors import mock_cloud_waf as m
from aegis.agents.response.connectors.cloud_waf import CloudflareWafConnector
from aegis.agents.shared.evidence_chain import EvidenceChain, RecommendedAction
from aegis.hitl import DashboardHITL, FileHITL, hitl_from_env
from aegis.hitl.base import default_state_path


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "AEGIS_HITL_TRANSPORT", "ACP_DASHBOARD_URL", "AEGIS_HITL_STATE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLM_BACKEND", "mock")
    monkeypatch.setenv("ACP_HOME", tempfile.mkdtemp())


def _chain(alert_id="A-1", target="203.0.113.9"):
    return EvidenceChain(alert_id=alert_id, investigated_by="perimeter", verdict="malicious", confidence=0.93,
                         recommended_actions=[RecommendedAction(action_type="block", target=target, reasoning="r",
                                                                requires_hitl=True, confidence=0.93)])


def _agent(hitl):
    srv = m.MockCloudflare(token="t")
    cf = CloudflareWafConnector(api_token="t", zone_id="z", base_url=m.CF_BASE, transport=srv, dry_run=False)
    return ResponseAgent(connectors=ConnectorRegistry([cf]), hitl=hitl, hitl_stream=open("/dev/null", "w")), srv


def test_file_transport_executes_a_decision_made_while_the_service_was_down(tmp_path):
    d = tmp_path / "hitl"
    h1 = FileHITL(d)
    chain = _chain()
    approval_id = h1.request(chain.recommended_actions[0], chain)
    assert approval_id and (d / "pending.json").exists()
    state = json.loads((d / "pending.json").read_text())
    assert state["version"] == 1 and state["pending"][0]["approval_id"] == approval_id
    assert state["pending"][0]["chain"]["integrity_hash"] is None or isinstance(state["pending"][0]["chain"], dict)
    del h1                                                             # the process dies here
    # the analyst decides while AEGIS is down
    with (d / "decisions.jsonl").open("a") as f:
        f.write(json.dumps({"approval_id": approval_id, "status": "approved", "decided_by": "analyst"}) + "\n")
    h2 = FileHITL(d)                                                    # restart
    assert h2.restored == 1 and [p.approval_id for p in h2.pending] == [approval_id]
    assert h2.pending[0].action.target == "203.0.113.9" and h2.pending[0].chain.verdict == "malicious"
    agent, srv = _agent(h2)
    made = agent.sync_hitl()
    assert len(made) == 1 and made[0].status == "approved" and made[0].decided_by == "analyst"
    assert srv.blocked() == {"203.0.113.9"} and not h2.pending
    assert json.loads((d / "pending.json").read_text())["pending"] == []     # settled → removed from state
    # idempotent: the same (alert, action, target) after restart does not file a second card
    h3 = FileHITL(d)
    assert h3.restored == 0
    cards = [json.loads(ln) for ln in (d / "cards.jsonl").read_text().splitlines()]
    assert len([c for c in cards if c.get("kind") == "approval"]) == 1


class _Dash:
    """Dashboard transport fake: approvals created, then one is approved while 'down'."""

    def __init__(self):
        self.approvals: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method, url, payload, headers, timeout):
        self.calls.append((method, url))
        if url.endswith("/api/approvals/create"):
            self.approvals[payload["id"]] = {"status": "pending", "id": payload["id"]}
            return {"approval_id": payload["id"]}
        if "/api/approvals/" in url and method == "GET" and url.endswith("/status"):
            aid = url.rsplit("/", 2)[-2]
            return self.approvals.get(aid, {"error": "not found"})
        return {"ok": True}


def test_dashboard_transport_restores_external_ids_and_polls_them(tmp_path):
    dash = _Dash()
    state = tmp_path / "pending-dashboard.json"
    h1 = DashboardHITL("https://dash.test", "k", transport=dash, state_path=state)
    chain = _chain("A-2", "198.51.100.7")
    aid = h1.request(chain.recommended_actions[0], chain)
    assert aid in dash.approvals
    dash.approvals[aid]["status"] = "approved"
    dash.approvals[aid]["decided_by"] = "ciso@bank.test"
    h2 = DashboardHITL("https://dash.test", "k", transport=dash, state_path=state)
    assert h2.restored == 1 and h2.pending[0].external_id == aid
    agent, srv = _agent(h2)
    made = agent.sync_hitl()
    assert [d.status for d in made] == ["approved"] and srv.blocked() == {"198.51.100.7"}


def test_hitl_from_env_always_persists_and_direct_construction_does_not(monkeypatch, tmp_path):
    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://d")
    monkeypatch.setenv("AEGIS_HITL_DIR", str(tmp_path / "x"))
    h = hitl_from_env(transport=_Dash())
    assert h.state_path == tmp_path / "x" / "pending-dashboard.json" == default_state_path("dashboard")
    assert DashboardHITL("https://d", "k", transport=_Dash()).state_path is None
    monkeypatch.setenv("AEGIS_HITL_STATE", str(tmp_path / "explicit.json"))
    assert default_state_path("servicenow") == tmp_path / "explicit.json"
    monkeypatch.delenv("AEGIS_HITL_STATE"); monkeypatch.delenv("AEGIS_HITL_DIR")
    monkeypatch.setenv("ACP_HOME", str(tmp_path / "home"))
    assert default_state_path("dashboard") == tmp_path / "home" / "aegis-hitl" / "pending-dashboard.json"


def test_corrupt_or_unwritable_state_never_blocks_the_card(tmp_path, caplog):
    state = tmp_path / "pending.json"
    state.write_text("{not json")
    with caplog.at_level(logging.WARNING, logger="aegis.hitl"):
        h = FileHITL(tmp_path / "q", state_path=state)
    assert h.restored == 0 and "unreadable" in caplog.text
    # a state path that cannot be written: the approval is still filed, loudly
    bad = FileHITL(tmp_path / "q2", state_path=tmp_path / "q2" / "cards.jsonl" / "pending.json")   # parent is a file after the first card
    chain = _chain("A-3")
    with caplog.at_level(logging.ERROR, logger="aegis.hitl"):
        aid = bad.request(chain.recommended_actions[0], chain)
    assert aid and bad.pending and "will NOT survive a restart" in caplog.text


def test_service_restart_mid_incident_executes_the_pending_decision(monkeypatch, tmp_path):
    """End to end through build_pipeline: cycle 1 files the card; the process 'dies'; the analyst
    decides; a new pipeline's first cycle executes it."""
    from aegis.service import build_pipeline, run_cycle
    for k, v in {"AEGIS_EDITION": "external", "AEGIS_HITL_TRANSPORT": "file", "AEGIS_HITL_DIR": str(tmp_path / "hitl"),
                 "AEGIS_SOURCES": "sample", "AEGIS_CHECKPOINT": str(tmp_path / "cp.json"), "AEGIS_WAF_VENDOR": "mock-cloudflare",
                 "AEGIS_ENFORCEMENT_MODE": "live", "AEGIS_AUTO_BLOCK": "off", "AEGIS_SWARM": "0", "AEGIS_INVESTIGATE": "0"}.items():
        monkeypatch.setenv(k, v)
    from aegis.ingest.stream import reset_stream
    reset_stream()
    p1 = build_pipeline(tmp_path / "audit.jsonl", fresh=True, include_mock_intel=True)
    chain = _chain("WAF-restart-1", "203.0.113.77")
    summary = p1.response.execute(chain)
    assert summary.hitl_queue and p1.response._hitl.pending
    pending_id = p1.response._hitl.pending[0].approval_id
    p1.close()
    del p1                                                               # crash / redeploy
    with (tmp_path / "hitl" / "decisions.jsonl").open("a") as f:
        f.write(json.dumps({"approval_id": pending_id, "status": "approved", "decided_by": "analyst"}) + "\n")
    reset_stream()
    p2 = build_pipeline(tmp_path / "audit.jsonl", fresh=False, include_mock_intel=True)
    assert p2.response._hitl.restored == 1
    stats = run_cycle(p2, iter([]), sweep=False)
    assert stats.decisions == 1
    blocked = [r for r in p2.connectors.active_receipts if r.action_type == "block" and not r.dry_run and r.connector != "log"]
    assert [r.target for r in blocked] == ["203.0.113.77"] and blocked[0].approver == "analyst"
    p2.close()
