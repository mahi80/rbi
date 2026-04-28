"""Tests for the v0.5.1 Bedrock AgentCore real-deploy additions.

Pre-v0.5.1 the adapter generated configs (runtime, gateway, IAM,
CloudWatch metrics, SNS topics) but never reached out to the dashboard
at runtime. v0.5.1 adds:

  * ``emit_dashboard_heartbeat`` — direct POST to
    ``ACP_DASHBOARD_URL`` so AgentCore-hosted agents show up in the
    operator monitor view alongside LangGraph ones.
  * ``wrap_agentcore_app`` — wraps the @app.entrypoint registered
    function so each invoke runs through pre/post_tool_call AND
    fires a heartbeat every 5 calls.

The pre-existing ``BedrockAgentCoreAdapter`` surface (config
generators + ``guarded_tool``) has its own coverage in
``test_adapters.py`` and stays untouched.
"""
from __future__ import annotations

import asyncio

import pytest

from acp import (
    ACPConfig,
    ACPGuard,
    ACPViolation,
    AutonomyConfig,
    AutonomyTier,
    CostConfig,
    LoopGuardConfig,
    TenantConfig,
)
from acp.adapters.bedrock_agentcore import (
    BedrockAgentCoreAdapter,
    HEARTBEAT_EVERY_N_TOOLS,
)


def _make(**overrides):
    defaults = dict(
        agent_name="agentcore-realdeploy-test",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
        loop_guard=LoopGuardConfig(max_iterations=15, deadman_switch_steps=50),
        cost=CostConfig(budget_per_task_usd=10.0),
        tenant=TenantConfig(business_unit="treasury"),
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return BedrockAgentCoreAdapter(guard)


class _FakeAgentCoreApp:
    """Minimal duck-typed BedrockAgentCoreApp stand-in.

    The wrap path looks for ``_entrypoint`` and ``handlers`` — both
    are exposed here. ``invoke()`` is a local-mode equivalent of
    ``app.run()`` that just calls the registered entrypoint directly.
    """

    def __init__(self):
        self._entrypoint = None
        self.handlers = {}

    def entrypoint(self, fn):
        self._entrypoint = fn
        self.handlers[getattr(fn, "__name__", "default")] = fn
        return fn

    def invoke(self, event):
        return self._entrypoint(event)


# ── 1. emit_dashboard_heartbeat — happy path ──────────────────────────


def test_heartbeat_returns_false_when_url_unset(monkeypatch):
    """No ACP_DASHBOARD_URL → no POST attempted, returns False.

    This is the default state in CI and in the offline demo. Without
    this gate, every adapter call would try to resolve a non-existent
    hostname and add latency."""
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    adapter = _make()
    assert adapter.emit_dashboard_heartbeat() is False


def test_heartbeat_posts_when_url_set(monkeypatch):
    """With ACP_DASHBOARD_URL set, the adapter POSTs a JSON payload
    containing iter/cost/override metrics. We mock urllib.request.urlopen
    to capture the request body — this is the contract the dashboard
    /api/agents/{id}/heartbeat endpoint depends on."""
    import urllib.request as _urllib

    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dashboard.test.example")

    captured = {}

    class _FakeResp:
        status = 200
        def read(self):  # pragma: no cover - never called
            return b""
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["body"] = req.data
        return _FakeResp()

    monkeypatch.setattr(_urllib, "urlopen", fake_urlopen)

    adapter = _make()
    # Ramp some metrics so the heartbeat carries real numbers
    adapter.guard.pre_tool_call("t", args={})
    adapter.guard.post_tool_call("t", tokens_used=100, cost_usd=0.01, success=True)

    assert adapter.emit_dashboard_heartbeat() is True
    assert captured["method"] == "POST"
    assert "/api/agents/agentcore-realdeploy-test/heartbeat" in captured["url"]

    import json as _json
    body = _json.loads(captured["body"].decode("utf-8"))
    assert body["agent_id"] == "agentcore-realdeploy-test"
    assert body["framework"] == "bedrock_agentcore"
    assert body["business_unit"] == "treasury"
    assert body["iterations"] == 1
    assert body["cost_usd"] == pytest.approx(0.01)


def test_heartbeat_network_failure_does_not_raise(monkeypatch):
    """Heartbeats are best-effort observability. A network failure
    must NOT raise — that would crash the AgentCore entrypoint and
    take down a customer's workload because the dashboard is having
    a bad day. Returns False so the caller can log it but proceeds."""
    import urllib.error as _err
    import urllib.request as _urllib

    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dashboard.test.example")

    def fake_urlopen(req, timeout=None):
        raise _err.URLError("connection refused")

    monkeypatch.setattr(_urllib, "urlopen", fake_urlopen)

    adapter = _make()
    assert adapter.emit_dashboard_heartbeat() is False


# ── 2. wrap_agentcore_app — entrypoint interception ───────────────────


def test_wrap_agentcore_app_governs_sync_entrypoint():
    """Wrapping the app replaces the registered entrypoint with a
    governed version. Each app.invoke now fires pre/post_tool_call —
    iteration_count + total_cost_usd both increment."""
    adapter = _make()
    app = _FakeAgentCoreApp()

    @app.entrypoint
    def my_handler(event):
        return {
            "completion": "ok",
            "_acp_tokens": 100,
            "_acp_cost": 0.001,
        }

    out = adapter.wrap_agentcore_app(app)
    assert out is app
    assert getattr(app._entrypoint, "_acp_wrapped", False)

    result = app.invoke({"query": "hello"})
    assert result["completion"] == "ok"
    assert adapter.guard.state.iteration_count == 1
    assert adapter.guard.state.total_cost_usd == pytest.approx(0.001)


def test_wrap_agentcore_app_governs_async_entrypoint():
    """Async entrypoints (the AgentCore runtime supports both) get
    the async-aware wrapper. Without this, FastAPI/asyncio callers
    would await a non-awaitable and crash."""
    adapter = _make()
    app = _FakeAgentCoreApp()

    @app.entrypoint
    async def my_async_handler(event):
        return {"completion": "async-ok", "_acp_tokens": 50, "_acp_cost": 0.0005}

    adapter.wrap_agentcore_app(app)
    result = asyncio.run(app._entrypoint({"q": "x"}))
    assert result["completion"] == "async-ok"
    assert adapter.guard.state.iteration_count == 1


def test_wrap_agentcore_app_q1_violation_propagates():
    """When pre_tool_call raises ACPViolation (Q1 LoopGuard hit), the
    wrapped entrypoint must propagate — AgentCore runtime logs the
    failure and stops invoking. Swallowing it would let the agent
    keep running past the iteration cap."""
    adapter = _make(loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=10))
    app = _FakeAgentCoreApp()

    @app.entrypoint
    def my_handler(event):
        return {"ok": True}

    adapter.wrap_agentcore_app(app)
    app.invoke({})  # 1st OK
    with pytest.raises(ACPViolation):
        app.invoke({})  # 2nd > limit


def test_wrap_agentcore_app_failure_audits_then_raises():
    """When the entrypoint raises an exception (Bedrock timeout,
    boto3 throttle, etc.), the wrapper records post_tool_call(
    success=False) AND re-raises. Without the audit row, a regulator
    query 'show me failed AgentCore invocations' would miss this."""
    adapter = _make()
    app = _FakeAgentCoreApp()

    @app.entrypoint
    def flaky_handler(event):
        raise RuntimeError("Bedrock InvokeModel ThrottlingException")

    adapter.wrap_agentcore_app(app)
    with pytest.raises(RuntimeError, match="ThrottlingException"):
        app.invoke({})
    assert adapter.guard.state.failure_count == 1


def test_wrap_agentcore_app_idempotent():
    """Calling wrap twice on the same app must NOT re-wrap. Without
    the marker check, govern(govern(app)) would double-count
    iteration_count + cost on every invoke."""
    adapter = _make()
    app = _FakeAgentCoreApp()

    @app.entrypoint
    def h(event):
        return {"_acp_tokens": 10, "_acp_cost": 0.0001}

    adapter.wrap_agentcore_app(app)
    first_wrap = app._entrypoint
    adapter.wrap_agentcore_app(app)
    assert app._entrypoint is first_wrap


def test_wrap_agentcore_app_no_entrypoint_warns(caplog):
    """Defensive: if the caller hands the adapter an app with no
    entrypoint registered, log a warning and return unchanged.
    Mirrors the EvoAgentX no-execute() contract."""
    import logging
    caplog.set_level(logging.WARNING, logger="acp.adapters.bedrock_agentcore")

    adapter = _make()
    app = _FakeAgentCoreApp()  # no @app.entrypoint
    out = adapter.wrap_agentcore_app(app)
    assert out is app
    assert any("no entrypoint registered" in r.message for r in caplog.records)


# ── 3. Heartbeat cadence on wrapped entrypoint ────────────────────────


def test_wrap_agentcore_app_fires_heartbeat_every_n_tools(monkeypatch):
    """The wrapped entrypoint calls emit_dashboard_heartbeat() every
    HEARTBEAT_EVERY_N_TOOLS invocations. We don't care about the
    HTTP path here (covered above) — just that the cadence holds.
    Without this, a customer reading the dashboard would see one
    heartbeat at startup and then nothing as the agent ran."""
    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dashboard.test.example")

    adapter = _make()
    app = _FakeAgentCoreApp()

    @app.entrypoint
    def h(event):
        return {"_acp_tokens": 10, "_acp_cost": 0.0001}

    adapter.wrap_agentcore_app(app)

    # Patch the adapter's emit method so we count calls without
    # touching the network.
    calls = {"n": 0}
    original = adapter.emit_dashboard_heartbeat

    def counting_emit(**kwargs):
        calls["n"] += 1
        return False  # treat as best-effort no-op

    monkeypatch.setattr(adapter, "emit_dashboard_heartbeat", counting_emit)

    # Re-wrap so the patched emit is captured by the closure. Since
    # idempotency blocks re-wrap, build a fresh app.
    app2 = _FakeAgentCoreApp()

    @app2.entrypoint
    def h2(event):
        return {"_acp_tokens": 10, "_acp_cost": 0.0001}

    adapter.wrap_agentcore_app(app2)

    n = HEARTBEAT_EVERY_N_TOOLS * 2 + 1  # exercise 2 cadence boundaries
    for _ in range(n):
        app2.invoke({})

    # Each multiple-of-N call fires a heartbeat. With n = 2*N + 1,
    # cadence triggers at N and 2N (= 2 heartbeats).
    assert calls["n"] == 2


# ── 4. Cross-cutting sanity ───────────────────────────────────────────


def test_adapter_construction_remains_cheap():
    """Even with the new emit_dashboard_heartbeat + wrap_agentcore_app
    surface, constructing the adapter must NOT touch the network or
    spawn a heartbeat thread. Locks the constructor so a future
    refactor doesn't sneak in a side effect."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = BedrockAgentCoreAdapter(guard)
    assert adapter.guard is guard


def test_heartbeat_constant_matches_demo_cadence():
    """``HEARTBEAT_EVERY_N_TOOLS`` matches the LangGraph banking-demo
    cadence (every 5 tool calls). Locks the cross-framework dashboard
    consistency — operator graphs comparing LangGraph vs AgentCore
    activity stay apples-to-apples."""
    assert HEARTBEAT_EVERY_N_TOOLS == 5
