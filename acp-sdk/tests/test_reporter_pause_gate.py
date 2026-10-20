"""Reporter honours the dashboard pause-gate (423 Locked).

Background: the dashboard's heartbeat endpoint answers 423 Locked with
``{"status": "paused", "paused_reason": ..., "paused_by": ...}`` once Q has
auto-paused an agent (threat-impact scan, dashboard v59.5) or an operator has
set ``paused_at``. Until v0.7.2 the SDK only logged that status code and kept
calling tools, so the automatic kill switch never reached the agent — only the
manual Pause/Kill path (200 + ``{"action": "pause"|"stop"}``) worked.

Mocked at the httpx layer — no live dashboard needed in CI.
"""
from unittest.mock import MagicMock

import pytest

from acp import (
    ACPConfig, ACPGuard, ACPViolation, AutonomyConfig, AutonomyTier,
    CostConfig, LoopGuardConfig, TenantConfig,
)
from acp.reporter import ACPDashboardReporter


def _guard() -> ACPGuard:
    return ACPGuard(ACPConfig(
        agent_name="loan-originator",
        agent_version="1.0.0",
        loop_guard=LoopGuardConfig(max_iterations=15),
        cost=CostConfig(budget_per_task_usd=1.0),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        tenant=TenantConfig(business_unit="lending"),
    ))


def _reporter(guard: ACPGuard) -> ACPDashboardReporter:
    r = ACPDashboardReporter(guard, dashboard_url="https://dash.test", heartbeat_sec=10)
    r.agent_id = "agent_loan_001"
    return r


def _fake_response(status_code: int, body: dict | None = None, text: str = "") -> MagicMock:
    resp = MagicMock(status_code=status_code, text=text)
    resp.json = MagicMock(return_value=body if body is not None else {})
    return resp


def _install_fake_httpx(monkeypatch, responses: list[MagicMock]) -> MagicMock:
    """Install a fake httpx.Client whose .post() returns ``responses`` in order."""
    import httpx as real_httpx
    fake_client = MagicMock()
    fake_client.__enter__ = MagicMock(return_value=fake_client)
    fake_client.__exit__ = MagicMock(return_value=False)
    fake_client.post = MagicMock(side_effect=responses)
    monkeypatch.setattr(real_httpx, "Client", MagicMock(return_value=fake_client))
    return fake_client


PAUSED_423 = {
    "status": "paused",
    "agent_id": "agent_loan_001",
    "paused_at": "2026-10-20T12:00:00",
    "paused_reason": "LANGCHAIN-2024-EXEC matched framework=langchain",
    "paused_by": "Q threat-impact scanner",
}


def test_423_pause_gate_sets_guard_paused_and_blocks_tool_calls(monkeypatch):
    guard = _guard()
    reporter = _reporter(guard)
    _install_fake_httpx(monkeypatch, [_fake_response(423, PAUSED_423)])

    assert reporter._send_heartbeat() is True
    assert guard._paused is True
    assert guard.should_continue() is False
    with pytest.raises(ACPViolation) as exc:
        guard.pre_tool_call("fetch_credit_score", {"customer_id": "C-1"})
    assert exc.value.code == "ACP-150"


def test_423_pause_gate_then_200_resumes(monkeypatch):
    guard = _guard()
    reporter = _reporter(guard)
    _install_fake_httpx(monkeypatch, [
        _fake_response(423, PAUSED_423),
        _fake_response(200, {"status": "ok", "agent_id": "agent_loan_001"}),
    ])

    reporter._send_heartbeat()
    assert guard._paused is True
    reporter._send_heartbeat()          # dashboard unpaused: 200 with no action
    assert guard._paused is False
    assert guard.should_continue() is True


def test_423_pause_gate_is_idempotent_across_heartbeats(monkeypatch):
    guard = _guard()
    reporter = _reporter(guard)
    _install_fake_httpx(monkeypatch, [_fake_response(423, PAUSED_423)] * 3)

    for _ in range(3):
        assert reporter._send_heartbeat() is True
    assert guard._paused is True


def test_423_license_gate_does_not_pause(monkeypatch):
    """The license gate also answers 423; it keeps the old log-only behaviour."""
    guard = _guard()
    reporter = _reporter(guard)
    body = {"status": "license_gate_blocked", "gate_reason": "renew_license"}
    _install_fake_httpx(monkeypatch, [_fake_response(423, body, text="license")])

    assert reporter._send_heartbeat() is False
    assert guard._paused is False
    assert guard.should_continue() is True


def test_423_with_unparseable_body_does_not_pause(monkeypatch):
    guard = _guard()
    reporter = _reporter(guard)
    resp = MagicMock(status_code=423, text="Locked")
    resp.json = MagicMock(side_effect=ValueError("not json"))
    _install_fake_httpx(monkeypatch, [resp])

    assert reporter._send_heartbeat() is False
    assert guard._paused is False


def test_pause_reason_formatting():
    resp = _fake_response(423, PAUSED_423)
    assert ACPDashboardReporter._pause_reason(resp) == (
        "LANGCHAIN-2024-EXEC matched framework=langchain (by Q threat-impact scanner)"
    )
    assert ACPDashboardReporter._pause_reason(_fake_response(423, {"status": "paused"})) == ""
