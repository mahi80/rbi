"""Q36 integration tests — SDK ↔ dashboard wiring.

These tests cover the pieces unit tests don't touch: the HTTP push to
``/api/mcp-trust/ingest`` fires with the right payload on state
transitions, and is suppressed on the happy-path ``allow`` action.

Mocked at the httpx layer — no live dashboard needed in CI.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from acp.controls.mcp_trust import MCPServerBlocked, MCPServerTrust

from ._fakeguard import _FakeGuardWithIncidents


MCP_URL = "https://mcp.example.com"
FP1 = "aa" * 32
FP2 = "bb" * 32
MANIFEST1 = "11" * 32
MANIFEST2 = "22" * 32


@pytest.fixture
def env_with_dashboard(monkeypatch):
    """Set ACP_DASHBOARD_URL + API key so the push path activates."""
    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dash.test")
    monkeypatch.setenv("ACP_API_KEY", "test-key")


def _install_fake_httpx(monkeypatch):
    """Install a fake httpx.Client we can introspect. Returns the client mock
    so the test can inspect ``.post.call_args``."""
    import httpx as real_httpx
    fake_client = MagicMock()
    fake_client.__enter__ = MagicMock(return_value=fake_client)
    fake_client.__exit__ = MagicMock(return_value=False)
    fake_client.post = MagicMock(return_value=MagicMock(status_code=200))
    monkeypatch.setattr(real_httpx, "Client", MagicMock(return_value=fake_client))
    return fake_client


def test_q36_tofu_first_use_pushes_state_to_dashboard(env_with_dashboard, monkeypatch):
    """First-use should POST one record to /api/mcp-trust/ingest."""
    fake_client = _install_fake_httpx(monkeypatch)

    trust = MCPServerTrust(mode="tofu", guard=_FakeGuardWithIncidents())
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )

    # Inspect every POST URL the SDK made; at least one should target
    # /api/mcp-trust/ingest with the expected payload.
    push_calls = [
        c for c in fake_client.post.call_args_list
        if "/api/mcp-trust/ingest" in (c.args[0] if c.args else "")
    ]
    assert push_calls, "SDK never called /api/mcp-trust/ingest on tofu pin"
    payload = push_calls[0].kwargs.get("json") or (push_calls[0].args[1] if len(push_calls[0].args) > 1 else {})
    assert payload["agent_id"] == "a1"
    assert payload["mcp_url"] == MCP_URL
    assert payload["tls_fingerprint"] == FP1
    assert payload["tool_manifest"] == MANIFEST1


def test_q36_happy_path_allow_does_not_push_to_dashboard(env_with_dashboard, monkeypatch):
    """Second call with no drift ('allow') must not spam the dashboard —
    push is reserved for state transitions only."""
    fake_client = _install_fake_httpx(monkeypatch)

    trust = MCPServerTrust(mode="tofu", guard=_FakeGuardWithIncidents())
    # First-use — pushes (tofu_pinned)
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    pushes_after_first = sum(
        1 for c in fake_client.post.call_args_list
        if "/api/mcp-trust/ingest" in (c.args[0] if c.args else "")
    )

    # Second call, same state — should be a pure 'allow' and must NOT push.
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    pushes_after_second = sum(
        1 for c in fake_client.post.call_args_list
        if "/api/mcp-trust/ingest" in (c.args[0] if c.args else "")
    )
    assert pushes_after_second == pushes_after_first, (
        "SDK pushed on a happy-path 'allow' — should only push on state transitions"
    )


def test_q36_manifest_drift_pushes_drifted_status(env_with_dashboard, monkeypatch):
    """Manifest drift should push with status='drifted' so operators see the
    record land on the MCP Trust page before they even refresh."""
    fake_client = _install_fake_httpx(monkeypatch)

    trust = MCPServerTrust(mode="tofu", guard=_FakeGuardWithIncidents())
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )

    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
        )

    push_calls = [
        c for c in fake_client.post.call_args_list
        if "/api/mcp-trust/ingest" in (c.args[0] if c.args else "")
    ]
    # First push (tofu_pinned) + second push (manifest_drift) = 2 total
    assert len(push_calls) >= 2
    # Inspect the drift push — it should carry status='drifted'
    drift_payload = push_calls[-1].kwargs.get("json") or {}
    assert drift_payload.get("status") == "drifted"


def test_q36_without_dashboard_url_no_push_attempted(monkeypatch):
    """When ACP_DASHBOARD_URL is unset, the SDK must NOT attempt a POST —
    customer dev environments should not spam localhost."""
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    fake_client = _install_fake_httpx(monkeypatch)

    trust = MCPServerTrust(mode="tofu", guard=_FakeGuardWithIncidents())
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )

    ingest_calls = [
        c for c in fake_client.post.call_args_list
        if "/api/mcp-trust/ingest" in (c.args[0] if c.args else "")
    ]
    assert ingest_calls == []


def test_q36_dashboard_push_failure_does_not_break_enforcement(env_with_dashboard, monkeypatch):
    """Network error on push must not prevent the control from raising
    MCPServerBlocked — enforcement is primary, telemetry is best-effort."""
    import httpx as real_httpx
    fake_client = MagicMock()
    fake_client.__enter__ = MagicMock(return_value=fake_client)
    fake_client.__exit__ = MagicMock(return_value=False)
    fake_client.post = MagicMock(side_effect=RuntimeError("dashboard unreachable"))
    monkeypatch.setattr(real_httpx, "Client", MagicMock(return_value=fake_client))

    trust = MCPServerTrust(mode="tofu", guard=_FakeGuardWithIncidents())
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # Drift should still raise — the broken dashboard didn't swallow it.
    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
        )
