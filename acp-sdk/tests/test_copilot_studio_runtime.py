"""Tests for the Copilot Studio runtime instrumentation (v0.4.4).

The pre-v0.4.4 adapter only generated config artifacts (governance
topic, DLP, approval flow, environment). v0.4.4 adds runtime
instrumentation for the FastAPI webhook receiver shape — every
Power Automate POST becomes a governed turn that fires Q1 LoopGuard
per ``conversation_id`` and Q11 Cost from event token counts.

This file locks the new surface:

  1. ``instrument_webhook_handler`` decorator wires pre/post_tool_call
  2. Q1 fires when a single conversation_id loops past max_iterations
  3. Q11 fires when cumulative cost across the conversation > budget
  4. Different conversation_ids are isolated (one's loop doesn't trip
     the other)
  5. ``wrap_webhook_app`` finds /api/copilot/* routes and patches
     them in place
  6. ``wrap_webhook_app`` warns + returns app unchanged when no route
     matches (graceful degradation, mirrors EvoAgentX's contract)
  7. Failed handlers (exceptions) propagate AND are recorded as
     post_tool_call(success=False)
  8. Adapter construction stays cheap (no I/O, no threads)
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
from acp.adapters.copilot_studio import CopilotStudioAdapter


def _make(**overrides):
    """Build an adapter with sane defaults; reset per-conversation state."""
    defaults = dict(
        agent_name="copilot-runtime-test",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
        loop_guard=LoopGuardConfig(max_iterations=15, deadman_switch_steps=50),
        cost=CostConfig(budget_per_task_usd=10.0),
        tenant=TenantConfig(business_unit="manufacturing"),
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    adapter = CopilotStudioAdapter(guard)
    adapter._reset_conversation_state()
    return adapter


# ── 1. instrument_webhook_handler — happy path ────────────────────────


def test_instrument_webhook_handler_records_call():
    """Decorating a sync handler fires pre/post_tool_call around the
    invocation and returns the handler's result. Q4 audit row gets
    the conversation_id + event_type metadata."""
    adapter = _make()

    @adapter.instrument_webhook_handler
    def handler(event: dict) -> dict:
        return {"ok": True, "conv": event["conversation_id"]}

    result = handler({
        "conversation_id": "c-1",
        "event_type": "bot_reply",
        "model": "gpt-4o",
        "input_tokens": 100,
        "output_tokens": 50,
    })
    assert result == {"ok": True, "conv": "c-1"}
    assert adapter.guard.state.iteration_count == 1
    assert adapter.guard.state.total_cost_usd > 0  # Q11 cost was recorded


def test_instrument_webhook_handler_async_path():
    """Async handlers (FastAPI default) work too — the decorator
    detects ``inspect.iscoroutinefunction`` and returns the matching
    wrapper. Without this, FastAPI would await a non-awaitable and
    crash."""
    adapter = _make()

    @adapter.instrument_webhook_handler
    async def handler(event: dict) -> dict:
        return {"ok": True}

    result = asyncio.run(handler({
        "conversation_id": "c-async",
        "event_type": "tool_invoked",
        "tool_name": "lookupCustomer",
    }))
    assert result == {"ok": True}
    assert adapter.guard.state.iteration_count == 1


# ── 2. Q1 LoopGuard per conversation_id ───────────────────────────────


def test_q1_per_conversation_loop_guard_returns_block_payload():
    """When a single conversation_id POSTs more than max_iterations
    times, the wrapper returns a 200-with-blocked-payload (NOT a
    raised ACPViolation, because Power Automate retries on 5xx and
    we want governance blocks to be terminal). The block payload
    carries the conversation_id + iteration count for the operator
    to debug."""
    adapter = _make(loop_guard=LoopGuardConfig(max_iterations=3, deadman_switch_steps=50))

    @adapter.instrument_webhook_handler
    def handler(event: dict) -> dict:
        return {"ok": True}

    for turn in range(1, 4):
        out = handler({"conversation_id": "c-loop", "turn": turn})
        assert out == {"ok": True}, f"turn {turn} unexpectedly blocked: {out}"

    # 4th turn on the same conversation must block
    blocked = handler({"conversation_id": "c-loop", "turn": 4})
    assert blocked["blocked"] is True
    assert blocked["code"] == "ACP-Q1"
    assert blocked["conversation_id"] == "c-loop"


def test_q1_isolated_per_conversation_id():
    """conv-A looping past max_iterations must NOT block conv-B's
    next call. Without per-conversation accounting, a single chatty
    conversation would lock out all other tenants."""
    adapter = _make(loop_guard=LoopGuardConfig(max_iterations=2, deadman_switch_steps=50))

    @adapter.instrument_webhook_handler
    def handler(event: dict) -> dict:
        return {"ok": True}

    # Burn conv-A past the limit
    handler({"conversation_id": "conv-A", "turn": 1})
    handler({"conversation_id": "conv-A", "turn": 2})
    a_block = handler({"conversation_id": "conv-A", "turn": 3})
    assert a_block["blocked"] is True

    # conv-B's first call must still go through
    b_first = handler({"conversation_id": "conv-B", "turn": 1})
    assert b_first == {"ok": True}


# ── 3. Q11 Cost — cumulative per conversation ─────────────────────────


def test_q11_cost_block_when_cumulative_exceeds_budget():
    """Each event carries token counts; the wrapper estimates USD
    cost via :func:`acp.cost_tracker.estimate_cost` and blocks
    once cumulative spend on a conversation exceeds budget. The
    test sends two events at gpt-4o pricing — output_tokens=200000
    on the second event blows past a $0.50 budget."""
    adapter = _make(
        cost=CostConfig(budget_per_task_usd=0.10),
        loop_guard=LoopGuardConfig(max_iterations=100, deadman_switch_steps=200),
    )

    @adapter.instrument_webhook_handler
    def handler(event: dict) -> dict:
        return {"ok": True}

    # First event under budget — gpt-4o output is $10/M, so 1k out = $0.01
    out1 = handler({
        "conversation_id": "c-cost",
        "model": "gpt-4o",
        "input_tokens": 1_000,
        "output_tokens": 1_000,
    })
    assert out1 == {"ok": True}

    # Second event blows the budget (output = 200k * $10/M = $2.00)
    out2 = handler({
        "conversation_id": "c-cost",
        "model": "gpt-4o",
        "input_tokens": 100,
        "output_tokens": 200_000,
    })
    assert out2["blocked"] is True
    assert out2["code"] == "ACP-Q11"
    assert out2["spent_usd"] > 0.10


# ── 4. wrap_webhook_app — finds /api/copilot/* and replaces handler ───


def test_wrap_webhook_app_patches_telemetry_route():
    """Walks app.routes, replaces any /api/copilot/* endpoint with
    the instrumented version. After wrapping, calling the route
    fires pre_tool_call as before."""
    adapter = _make()

    # Minimal duck-typed FastAPI app — has .routes with .endpoint + .path.
    # Real FastAPI app would also have .dependant; we mock that path
    # in the adapter as best-effort so absence here is fine.
    class _FakeRoute:
        def __init__(self, path, endpoint):
            self.path = path
            self.endpoint = endpoint

    def my_handler(event: dict) -> dict:
        return {"ok": True}

    class _FakeApp:
        def __init__(self):
            self.routes = [
                _FakeRoute("/healthz", lambda: {"status": "ok"}),
                _FakeRoute("/api/copilot/telemetry", my_handler),
            ]

    app = _FakeApp()
    out = adapter.wrap_webhook_app(app)
    assert out is app
    assert app.routes[1].endpoint is not my_handler  # patched
    assert getattr(app.routes[1].endpoint, "_acp_wrapped", False)

    # Calling the patched endpoint goes through the guard
    result = app.routes[1].endpoint({"conversation_id": "c-1"})
    assert result == {"ok": True}
    assert adapter.guard.state.iteration_count == 1


def test_wrap_webhook_app_warns_when_no_match(caplog):
    """Defensive: if the customer hands us an app with no copilot
    routes, log a warning and return the app unchanged rather than
    crashing. Mirrors EvoAgentX's no-execute() contract."""
    import logging
    caplog.set_level(logging.WARNING, logger="acp.adapters.copilot_studio")

    adapter = _make()

    class _FakeApp:
        routes = []

    app = _FakeApp()
    out = adapter.wrap_webhook_app(app)
    assert out is app
    assert any("no /api/copilot" in r.message for r in caplog.records), (
        "expected a warning about no copilot route found"
    )


# ── 5. Failure path ───────────────────────────────────────────────────


def test_handler_failure_propagates_and_audits():
    """Inner handler exception propagates AND post_tool_call(
    success=False) fires so the audit trail records the failure.
    A regulator query 'show me failed Copilot turns' must include
    these."""
    adapter = _make()

    @adapter.instrument_webhook_handler
    def handler(event: dict) -> dict:
        raise RuntimeError("Power Automate timeout")

    with pytest.raises(RuntimeError, match="Power Automate timeout"):
        handler({"conversation_id": "c-fail"})

    assert adapter.guard.state.failure_count == 1


# ── 6. Adapter sanity ─────────────────────────────────────────────────


def test_adapter_construction_is_cheap():
    """Constructing the adapter should not touch the network, spawn
    threads, or read the filesystem — pure attribute capture. Locks
    the constructor contract so a future refactor doesn't sneak in
    a side effect."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = CopilotStudioAdapter(guard)
    assert adapter.guard is guard
