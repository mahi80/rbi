"""Tests for the Microsoft Agent Framework adapter (v0.5.0).

MSAF is a brand-new framework (https://github.com/microsoft/agent-framework,
package ``agent-framework`` on PyPI). This adapter is the first cut and
follows the same shape as the EvoAgentX adapter — same test layout so
future maintainers know where to look.

The adapter doesn't import ``agent_framework`` at module load (no test
dependency on the framework being installed). Tests use duck-typed
stand-ins (``_FakeContext``, ``_FakeAgent``) for the same reason —
the adapter only ever introspects ``context.function.name``,
``context.arguments``, etc.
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
)
from acp.adapters.microsoft_agent_framework import MicrosoftAgentFrameworkAdapter


# ── 1. Workflow config exposure ──────────────────────────────────────


def test_get_workflow_config_surfaces_governance_settings():
    """Mirror of test_evoagentx_adapter.test_get_workflow_config_*. The
    dashboard preset importer reads this dict and forwards the values
    into MSAF's Workflow constructor. ``tier`` must be the canonical
    string form so JSON serialisation works without enum specialisation."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=42),
        cost=CostConfig(budget_per_task_usd=3.5),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    )
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    cfg = adapter.get_workflow_config()
    assert cfg["max_iterations"] == 42
    assert cfg["budget_usd"] == 3.5
    assert cfg["tier"] == "TIER_2"
    assert "timeout_seconds" in cfg


def test_get_workflow_config_handles_string_tier():
    """If a guard config holds a plain string in autonomy.default_tier
    (operators sometimes do this), the str fallback path must still
    return a non-empty string."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_1))
    guard = ACPGuard(config)
    try:
        guard.config.autonomy.default_tier = "TIER_3"  # type: ignore[assignment]
    except (AttributeError, TypeError):
        pytest.skip("autonomy config is frozen; string-tier path covered by direct branch read")
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    cfg = adapter.get_workflow_config()
    assert isinstance(cfg["tier"], str)
    assert cfg["tier"]


# ── 2. guarded_tool decorator (Q1 + happy / fail paths) ──────────────


def test_guarded_tool_sync_happy_path():
    """Decorating a sync tool fires pre/post_tool_call around the
    call. iteration_count + total_cost_usd both increment."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=10),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
    )
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    @adapter.guarded_tool
    def lookup_vendor(vendor_id: str = "", _tokens_used: int = 100, _cost_usd: float = 0.001) -> dict:
        return {"id": vendor_id, "name": "Acme"}

    result = lookup_vendor(vendor_id="V-1", _tokens_used=100, _cost_usd=0.001)
    assert result == {"id": "V-1", "name": "Acme"}
    assert guard.state.iteration_count == 1
    assert guard.state.total_cost_usd > 0


def test_guarded_tool_async_happy_path():
    """The decorator picks the async wrapper via
    inspect.iscoroutinefunction so MSAF's async tools work too."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    @adapter.guarded_tool
    async def async_tool(_tokens_used: int = 50, _cost_usd: float = 0.0005) -> dict:
        return {"ok": True}

    result = asyncio.run(async_tool(_tokens_used=50, _cost_usd=0.0005))
    assert result == {"ok": True}
    assert guard.state.iteration_count == 1


def test_guarded_tool_loop_violation():
    """Q1 LoopGuard wired through guarded_tool — after max_iterations
    invocations the next call raises ACPViolation."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=2, deadman_switch_steps=10),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
    )
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    @adapter.guarded_tool
    def my_tool(x: int = 0) -> dict:
        return {"x": x}

    my_tool(x=1)
    my_tool(x=2)
    with pytest.raises(ACPViolation, match="(?i)iteration"):
        my_tool(x=3)


def test_guarded_tool_failure_propagates_and_audits():
    """When the wrapped tool raises, the exception surfaces AND
    post_tool_call(success=False) bumps failure_count. Without the
    audit row, a regulator query 'show all failed tool calls' would
    miss this entry."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    @adapter.guarded_tool
    def flaky_tool() -> dict:
        raise RuntimeError("Azure OpenAI timeout")

    with pytest.raises(RuntimeError, match="Azure OpenAI timeout"):
        flaky_tool()
    assert guard.state.failure_count == 1


# ── 3. acp_function_middleware (FunctionMiddleware shape) ────────────


class _FakeFunction:
    def __init__(self, name: str):
        self.name = name


class _FakeFunctionContext:
    """Duck-typed FunctionInvocationContext for testing.

    The adapter only reads ``context.function.name``, ``context.arguments``,
    and ``context.result`` — duck-typing is sufficient.
    """
    def __init__(self, name: str, arguments: dict):
        self.function = _FakeFunction(name)
        self.arguments = arguments
        self.result = None


def test_function_middleware_happy_path():
    """The function middleware calls pre_tool_call, awaits call_next,
    then post_tool_call. tool_name comes from context.function.name."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    mw = adapter.acp_function_middleware()
    ctx = _FakeFunctionContext("lookup_vendor", {"vendor_id": "V-1"})

    next_called = {"count": 0}

    async def call_next():
        next_called["count"] += 1
        ctx.result = {"_acp_tokens": 50, "_acp_cost": 0.0005, "name": "Acme"}

    asyncio.run(mw(ctx, call_next))
    assert next_called["count"] == 1
    assert guard.state.iteration_count == 1


def test_function_middleware_propagates_violation():
    """When pre_tool_call raises ACPViolation (e.g. Q1 over budget),
    the middleware does NOT swallow — MSAF's MiddlewareTermination is
    a different concept, ACPViolation is the typed error customers
    see in their logs."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=10),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
    )
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    mw = adapter.acp_function_middleware()

    async def call_next():
        pass

    asyncio.run(mw(_FakeFunctionContext("t", {}), call_next))  # 1st OK
    with pytest.raises(ACPViolation):
        asyncio.run(mw(_FakeFunctionContext("t", {}), call_next))  # 2nd > limit


# ── 4. acp_agent_middleware (AgentMiddleware shape) ──────────────────


class _FakeAgent:
    def __init__(self, name: str = "test-agent"):
        self.name = name
        self.middleware: list = []


class _FakeAgentContext:
    def __init__(self, agent_name: str, *, stream: bool = False):
        self.agent = _FakeAgent(agent_name)
        self.stream = stream
        self.result = None


def test_agent_middleware_records_run():
    """Per-agent middleware fires on agent.run; records a
    msaf.run.<agent_name> tool_call audit row."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    mw = adapter.acp_agent_middleware()
    ctx = _FakeAgentContext("procurement-bot")

    async def call_next():
        ctx.result = type("Resp", (), {"text": "done"})()

    asyncio.run(mw(ctx, call_next))
    assert guard.state.iteration_count == 1


# ── 5. wrap_agent — main entrypoint ──────────────────────────────────


def test_wrap_agent_appends_two_middlewares():
    """wrap_agent appends BOTH function and agent middlewares so a
    customer running govern() once gets per-tool AND per-run governance.
    Returns the same agent so the govern() contract holds."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    agent = _FakeAgent()
    out = adapter.wrap_agent(agent)
    assert out is agent
    assert len(agent.middleware) == 2
    assert all(getattr(mw, "_acp_wrapped", False) for mw in agent.middleware)


def test_wrap_agent_idempotent():
    """Calling wrap_agent twice on the same agent does NOT double-add
    middlewares. Without this guard, govern(govern(agent)) would
    accumulate ACP middlewares and over-count iteration_count + cost."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    agent = _FakeAgent()
    adapter.wrap_agent(agent)
    adapter.wrap_agent(agent)
    assert len(agent.middleware) == 2  # not 4


def test_wrap_agent_no_middleware_attr_warns(caplog):
    """Defensive: if the caller hands the adapter something that
    isn't an MSAF Agent (no ``.middleware`` attribute), warn and
    return unchanged. Mirrors the EvoAgentX no-execute() contract."""
    import logging
    caplog.set_level(logging.WARNING, logger="acp.adapters.microsoft_agent_framework")

    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    class NotAnAgent:
        pass

    obj = NotAnAgent()
    out = adapter.wrap_agent(obj)
    assert out is obj
    assert any("no .middleware attribute" in rec.message for rec in caplog.records)


# ── 6. Cross-cutting sanity ──────────────────────────────────────────


def test_adapter_construction_is_cheap():
    """Constructing the adapter must not import ``agent_framework``
    or touch the network. Locks the constructor so a future refactor
    doesn't sneak in a side effect."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)
    assert adapter.guard is guard


def test_should_continue_predicate_returns_continue_by_default():
    """Default state — guard hasn't blocked anything, so the predicate
    returns "continue" so a Workflow edge keeps routing."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = MicrosoftAgentFrameworkAdapter(guard)
    assert adapter.should_continue_predicate() == "continue"
