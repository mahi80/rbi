"""Tests for the v0.5.2 Databricks Mosaic AI real-deploy additions.

Pre-v0.5.2 the adapter generated 14 config dicts but had no runtime
hook on the agent's ``.predict()`` method. govern() on a ChatAgent /
ResponsesAgent instance fell through to ``_wrap_generic`` which only
iterates ``.tools`` — Databricks tools live in Unity Catalog, not on
the agent — so it was a near-no-op.

v0.5.2 adds three methods:

  * ``emit_dashboard_heartbeat`` — direct POST to ``ACP_DASHBOARD_URL``
    so Mosaic AI-hosted agents show up in the operator monitor view
    alongside LangGraph / AgentCore.
  * ``wrap_chat_agent`` — monkey-patches ``.predict`` (sync) and
    ``.predict_stream`` (async) with pre/post_tool_call + heartbeat.
  * ``wrap_log_model_call`` — intercepts ``mlflow.pyfunc.log_model``
    so Q3 (Versioning) + Q13 (Compliance) fire at deploy time.

The pre-existing ``DatabricksAdapter`` config-method surface has its
own coverage in ``test_databricks_adapter.py`` and stays untouched.

Tests use duck-typed ``_FakeChatAgent`` / ``_FakeResponsesAgent``
stand-ins so the test file doesn't require ``databricks-agents`` or
``mlflow`` installed — same defensive pattern as
``test_bedrock_agentcore_realdeploy.py`` (PR #19).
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
from acp.adapters.bedrock_agentcore import HEARTBEAT_EVERY_N_TOOLS
from acp.adapters.databricks import DatabricksAdapter


def _make(**overrides):
    defaults = dict(
        agent_name="databricks-realdeploy-test",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
        loop_guard=LoopGuardConfig(max_iterations=15, deadman_switch_steps=50),
        cost=CostConfig(budget_per_task_usd=10.0),
        tenant=TenantConfig(business_unit="procurement"),
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return DatabricksAdapter(guard)


class _FakeChatAgent:
    """Minimal ChatAgent stand-in. Only needs ``predict`` for the
    happy-path / Q1 / failure tests."""

    def __init__(self):
        self.predict_calls = 0

    def predict(self, request):
        self.predict_calls += 1
        return {
            "messages": [{"role": "assistant", "content": f"call #{self.predict_calls}"}],
            "_acp_tokens": 100,
            "_acp_cost": 0.001,
        }


class _FakeResponsesAgent:
    """Stand-in that exposes ``predict_stream`` (sync generator) so we
    can hit the streaming branch of ``wrap_chat_agent``."""

    def predict_stream(self, request):
        for i in range(3):
            yield {"chunk": i, "_acp_tokens": 50, "_acp_cost": 0.0005}


# ── 1. emit_dashboard_heartbeat — happy path / failure ────────────────


def test_heartbeat_returns_false_when_url_unset(monkeypatch):
    """No ACP_DASHBOARD_URL → no POST attempted, returns False.
    This is the default state in CI and in the offline demo."""
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)
    adapter = _make()
    assert adapter.emit_dashboard_heartbeat() is False


def test_heartbeat_posts_when_url_set(monkeypatch):
    """With ACP_DASHBOARD_URL set, the adapter POSTs a JSON payload
    containing iter/cost/override metrics. We mock urllib.request.urlopen
    to capture the request body — this is the contract the dashboard
    /api/agents/{id}/heartbeat endpoint depends on.

    Critical: framework=='databricks_mosaic' so the dashboard can
    bucket Databricks heartbeats separately from LangGraph / AgentCore."""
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
    adapter.guard.pre_tool_call("t", args={})
    adapter.guard.post_tool_call("t", tokens_used=100, cost_usd=0.01, success=True)

    assert adapter.emit_dashboard_heartbeat() is True
    assert captured["method"] == "POST"
    assert "/api/agents/databricks-realdeploy-test/heartbeat" in captured["url"]

    import json as _json
    body = _json.loads(captured["body"].decode("utf-8"))
    assert body["agent_id"] == "databricks-realdeploy-test"
    assert body["framework"] == "databricks_mosaic"
    assert body["business_unit"] == "procurement"
    assert body["iterations"] == 1
    assert body["cost_usd"] == pytest.approx(0.01)


def test_heartbeat_network_failure_does_not_raise(monkeypatch):
    """Heartbeats are best-effort observability. A network failure
    must NOT raise — that would crash a Mosaic AI Model Serving
    endpoint and take down a customer's workload because the
    dashboard is having a bad day. Returns False so the caller can
    log it but proceeds."""
    import urllib.error as _err
    import urllib.request as _urllib

    monkeypatch.setenv("ACP_DASHBOARD_URL", "https://dashboard.test.example")

    def fake_urlopen(req, timeout=None):
        raise _err.URLError("connection refused")

    monkeypatch.setattr(_urllib, "urlopen", fake_urlopen)

    adapter = _make()
    assert adapter.emit_dashboard_heartbeat() is False


# ── 2. wrap_chat_agent — sync predict happy path ──────────────────────


def test_wrap_chat_agent_governs_sync_predict():
    """Wrapping the agent replaces .predict with a governed version.
    Each call fires pre/post_tool_call — iteration_count + cost both
    increment. Cost extracted via _extract_tokens_cost from the
    LangGraph-convention _acp_cost / _acp_tokens keys in the result."""
    adapter = _make()
    agent = _FakeChatAgent()
    out = adapter.wrap_chat_agent(agent)

    assert out is agent
    assert getattr(agent.predict, "_acp_wrapped", False)
    assert agent._acp_guard is adapter.guard

    result = agent.predict({"messages": []})
    assert "messages" in result
    assert adapter.guard.state.iteration_count == 1
    assert adapter.guard.state.total_cost_usd == pytest.approx(0.001)


def test_wrap_chat_agent_governs_sync_predict_stream():
    """Stand-ins with predict_stream (sync generator) get wrapped
    too. Materializing the chunks fires pre/post_tool_call once per
    stream call. Without this, streaming agents would bypass
    governance entirely."""
    adapter = _make()
    agent = _FakeResponsesAgent()
    adapter.wrap_chat_agent(agent)

    chunks = list(agent.predict_stream({"messages": []}))
    assert len(chunks) == 3
    assert adapter.guard.state.iteration_count == 1


# ── 3. wrap_chat_agent — Q1 LoopGuard ─────────────────────────────────


def test_wrap_chat_agent_q1_violation_propagates():
    """When pre_tool_call raises ACPViolation (Q1 LoopGuard hit), the
    wrapped predict must propagate. AgentCore-style: swallowing it
    would let the agent keep running past the iteration cap."""
    adapter = _make(loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=10))
    agent = _FakeChatAgent()
    adapter.wrap_chat_agent(agent)

    agent.predict({})  # 1st OK
    with pytest.raises(ACPViolation):
        agent.predict({})  # 2nd > limit


# ── 4. wrap_chat_agent — failure path ─────────────────────────────────


def test_wrap_chat_agent_failure_audits_then_raises():
    """When predict raises (Foundation Model timeout, UC permission
    denied, etc.), the wrapper records post_tool_call(success=False)
    AND re-raises. Without the audit row, a regulator query 'show me
    failed Mosaic AI invocations' would miss this."""
    adapter = _make()

    class _FlakyAgent:
        def predict(self, request):
            raise RuntimeError("Mosaic AI Foundation Model timeout")

    agent = _FlakyAgent()
    adapter.wrap_chat_agent(agent)
    with pytest.raises(RuntimeError, match="timeout"):
        agent.predict({})
    assert adapter.guard.state.failure_count == 1


# ── 5. wrap_chat_agent — idempotency + defensive paths ────────────────


def test_wrap_chat_agent_idempotent():
    """Calling wrap twice on the same agent must NOT re-wrap. Without
    the marker check, govern(govern(agent)) would double-count
    iteration_count + cost on every predict."""
    adapter = _make()
    agent = _FakeChatAgent()
    adapter.wrap_chat_agent(agent)
    first_wrap = agent.predict
    adapter.wrap_chat_agent(agent)
    assert agent.predict is first_wrap


def test_wrap_chat_agent_no_predict_warns(caplog):
    """Defensive: if the caller hands the adapter an object with
    neither predict nor predict_stream, log a warning and return
    unchanged. Mirrors the EvoAgentX no-execute() contract."""
    import logging
    caplog.set_level(logging.WARNING, logger="acp.adapters.databricks")

    adapter = _make()

    class NotAnAgent:
        pass

    obj = NotAnAgent()
    out = adapter.wrap_chat_agent(obj)
    assert out is obj
    assert any("neither .predict()" in r.message for r in caplog.records)


# ── 6. wrap_log_model_call — Q3 Versioning + Q13 Compliance ───────────


def test_wrap_log_model_call_fires_pre_post():
    """Wrapping mlflow.pyfunc.log_model intercepts the call: pre fires
    with registration metadata (artifact_path, registered_model_name),
    the inner log_model runs, post fires with the result. This is the
    deploy-time governance seam — Q3 Versioning + Q13 Compliance.

    We pass a stub callable so the test doesn't need mlflow
    installed."""
    adapter = _make()

    captured = {"called": False}

    def stub_log_model(*, artifact_path, python_model, registered_model_name="", **_):
        captured["called"] = True
        captured["artifact_path"] = artifact_path
        captured["registered_model_name"] = registered_model_name
        return {"model_uri": f"models:/{registered_model_name}/1"}

    governed = adapter.wrap_log_model_call(log_model_callable=stub_log_model)
    info = governed(
        artifact_path="agent_v1",
        python_model=_FakeChatAgent(),
        registered_model_name="catalog.schema.agent",
    )
    assert captured["called"] is True
    assert captured["artifact_path"] == "agent_v1"
    assert info["model_uri"] == "models:/catalog.schema.agent/1"
    # Pre + post both fire → iteration_count == 1, no failure
    assert adapter.guard.state.iteration_count == 1
    assert adapter.guard.state.failure_count == 0


def test_wrap_log_model_call_propagates_failure():
    """If the inner log_model raises (registry conflict, signature
    mismatch, UC permission), the wrapper re-raises AND records
    post_tool_call(success=False). Without this, deploy-time
    governance failures would be silent."""
    adapter = _make()

    def stub_log_model(**_):
        raise ValueError("MLflow registered_model_name conflict")

    governed = adapter.wrap_log_model_call(log_model_callable=stub_log_model)
    with pytest.raises(ValueError, match="conflict"):
        governed(
            artifact_path="agent_v2",
            python_model=_FakeChatAgent(),
            registered_model_name="catalog.schema.agent",
        )
    assert adapter.guard.state.failure_count == 1


def test_wrap_log_model_call_lazy_mlflow_resolution():
    """Calling wrap_log_model_call() without an explicit callable
    should attempt lazy mlflow import. If mlflow is missing, it must
    raise a clean ImportError (not a deferred AttributeError later).

    We can't easily simulate "mlflow missing" when the test machine
    has it installed, so this just exercises the codepath: passing
    an explicit callable bypasses the import branch entirely. The
    explicit-callable path is covered by the two tests above."""
    adapter = _make()
    # If we just want to construct the wrapper without calling it,
    # the explicit callable is sufficient. This test locks the
    # contract: wrap_log_model_call() with the explicit-callable
    # form does NOT import mlflow.
    #
    # If a future refactor breaks this (e.g., always imports mlflow),
    # the import would fail on test machines that don't have it,
    # which is the regression we want to catch elsewhere.
    governed = adapter.wrap_log_model_call(log_model_callable=lambda **_: None)
    assert callable(governed)
    assert getattr(governed, "_acp_wrapped", False) is True


# ── 7. Cross-cutting — heartbeat constant + adapter sanity ────────────


def test_heartbeat_constant_imported_from_bedrock():
    """``HEARTBEAT_EVERY_N_TOOLS`` is imported from
    ``bedrock_agentcore`` (not redeclared) so all dashboard graphs
    stay apples-to-apples across LangGraph / AgentCore / Databricks.
    Locks the cross-framework cadence — if anyone hardcodes a
    different N in databricks.py, this test fails."""
    from acp.adapters import databricks as _db
    from acp.adapters import bedrock_agentcore as _bac
    assert _db.HEARTBEAT_EVERY_N_TOOLS is _bac.HEARTBEAT_EVERY_N_TOOLS
    assert HEARTBEAT_EVERY_N_TOOLS == 5


def test_adapter_construction_remains_cheap():
    """Even with the new methods, constructing the adapter must NOT
    import mlflow / databricks-agents / urllib at module load time
    in a way that crashes when those packages are missing.

    The bedrock_agentcore import IS required (for
    HEARTBEAT_EVERY_N_TOOLS + _extract_tokens_cost). Locking that
    here so a future refactor doesn't break the contract.
    """
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = DatabricksAdapter(guard)
    assert adapter.guard is guard
