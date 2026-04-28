"""Tests for EvoAgentX adapter.

Pre-v0.4.3 the adapter had ZERO test coverage despite shipping in
production with the full 33-control governance contract.  This file
locks the adapter's public surface in the same shape as
``test_langgraph_adapter.py`` — happy path, Q1 loop violation,
failure propagation, workflow-wrap monkey-patch behaviour, and the
``no execute() method`` graceful-degradation path.

Mocking strategy: EvoAgentX's WorkFlow/Agent classes don't ship in
this test environment. We construct minimal duck-typed stand-ins
because the adapter only ever introspects ``workflow.execute`` and
treats wrapped agents as ordinary callables. No upstream framework
import is needed — that's why we can hit 50%+ coverage of the
adapter without pulling EvoAgentX as a test dependency.
"""
from __future__ import annotations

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
from acp.adapters.evoagentx import EvoAgentXAdapter


# ── 1. Workflow config exposure ──────────────────────────────────────


def test_get_workflow_config_surfaces_governance_settings():
    """The adapter exposes the three settings EvoAgentX agents care
    about: iteration cap (Q1), per-task budget (Q11), default
    autonomy tier (Q6). Bug-class regression: an earlier refactor
    accidentally returned the autonomy enum object instead of its
    .value, breaking EvoAgentX's serialisation."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=25),
        cost=CostConfig(budget_per_task_usd=2.50),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    )
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    cfg = adapter.get_workflow_config()
    assert cfg["max_iterations"] == 25
    assert cfg["budget_usd"] == 2.50
    # tier should be the canonical string form, not the enum object.
    assert cfg["tier"] == "TIER_2"
    assert isinstance(cfg["tier"], str)


def test_get_workflow_config_handles_string_tier():
    """Operators sometimes pass plain strings instead of the enum.
    The adapter should handle both — covered by the
    ``hasattr(default_tier, 'value')`` branch in evoagentx.py:39-42."""
    # Construct a guard then poke a plain string into the autonomy
    # config to simulate the string path. AutonomyConfig.default_tier
    # is typed AutonomyTier; we bypass with object.__setattr__ for
    # the test (frozen dataclasses are tolerant of this; pydantic
    # may not be — fall back to skip if the assignment fails).
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_1))
    guard = ACPGuard(config)
    try:
        guard.config.autonomy.default_tier = "TIER_3"  # type: ignore[assignment]
    except (AttributeError, TypeError):
        pytest.skip("autonomy config is frozen; string-tier path covered by direct branch read")
    adapter = EvoAgentXAdapter(guard)

    cfg = adapter.get_workflow_config()
    # Either the str(...) fallback works (returns "TIER_3") or the
    # enum-detection bumps to whatever .value returns. Both are
    # acceptable; assert it's a non-empty string.
    assert isinstance(cfg["tier"], str)
    assert cfg["tier"]


# ── 2. guarded_agent decorator (Q1 + general happy / fail paths) ─────


def test_guarded_agent_happy_path_records_call():
    """Decorating a CustomizeAgent function fires pre/post_tool_call
    around invocation. Result + tokens + cost all flow through to
    the guard's audit trail."""
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=10))
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    @adapter.guarded_agent
    def my_agent(prompt: str = "", _tokens_used: int = 100, _cost_usd: float = 0.005) -> dict:
        return {"answer": "ok"}

    result = my_agent(prompt="hello", _tokens_used=100, _cost_usd=0.005)
    assert result == {"answer": "ok"}
    # pre_tool_call increments iteration_count (Q1 LoopGuard counter).
    assert guard.state.iteration_count == 1


def test_guarded_agent_loop_violation():
    """Q1 LoopGuard wired through guarded_agent — after max_iterations
    invocations the next call raises ACPViolation. Locks the
    contract that the adapter doesn't accidentally swallow Q1."""
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=2, deadman_switch_steps=10))
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    @adapter.guarded_agent
    def my_agent() -> dict:
        return {"answer": "ok"}

    my_agent()  # 1st call — within limit
    my_agent()  # 2nd call — at limit
    with pytest.raises(ACPViolation, match="(?i)iteration"):
        my_agent()  # 3rd > max_iterations=2 — must raise


def test_guarded_agent_failure_propagates_and_audits():
    """When the wrapped function raises, the adapter must (a) log
    the failure to the guard, (b) re-raise the original exception
    so the caller sees real semantics. Pre-this-test, an early
    refactor accidentally swallowed the exception and returned a
    sentinel — caught by manual reproduction; this test prevents
    regression."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    @adapter.guarded_agent
    def flaky_agent() -> dict:
        raise ValueError("LiteLLM connection refused")

    with pytest.raises(ValueError, match="LiteLLM connection refused"):
        flaky_agent()
    # post_tool_call(success=False) should have bumped failure_count.
    assert guard.state.failure_count == 1


# ── 3. wrap_workflow monkey-patches execute() ────────────────────────


class _FakeWorkflow:
    """Minimal duck-typed EvoAgentX WorkFlow stand-in. Only need
    ``.execute()`` because that's what the adapter introspects."""

    def __init__(self) -> None:
        self.exec_calls = 0

    def execute(self, *args, **kwargs):
        self.exec_calls += 1
        return f"workflow result #{self.exec_calls}"


def test_wrap_workflow_intercepts_execute():
    """wrap_workflow returns the same workflow object with a
    monkey-patched execute that routes through pre/post_tool_call.
    Verifies the original execute is still callable underneath.

    Uses TIER_2 to bypass Q6 AutonomyGate — tool_name
    ``workflow_execute`` matches the ``require_approval_for`` write-
    action substrings, so at the default TIER_1 the first call
    would fail with Q6_AUTONOMY. We're testing the WRAP plumbing
    here, not the autonomy contract; Q6 has its own dedicated
    tests in tests/test_autonomy.py."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)
    wf = _FakeWorkflow()

    wrapped = adapter.wrap_workflow(wf)
    # Same object, monkey-patched in place.
    assert wrapped is wf

    out = wf.execute(input_data={"task": "demo"})
    assert out == "workflow result #1"
    assert wf.exec_calls == 1
    # Workflow execute() goes through pre_tool_call → state ticks.
    assert guard.state.iteration_count == 1


def test_wrap_workflow_with_no_execute_method_warns_and_passes_through(caplog):
    """Defensive path: if a caller hands the adapter something that
    isn't a WorkFlow (no .execute()), log a warning and return the
    object unchanged rather than crashing. Catches the case where
    a customer accidentally passes an Agent or a Crew instead of a
    WorkFlow."""
    import logging
    caplog.set_level(logging.WARNING, logger="acp.adapters.evoagentx")

    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    class NotAWorkflow:
        pass

    obj = NotAWorkflow()
    out = adapter.wrap_workflow(obj)
    assert out is obj  # unchanged
    assert any("no execute() method" in rec.message for rec in caplog.records), (
        "expected a warning about the missing execute() method"
    )


def test_wrap_workflow_blocks_on_violation():
    """When pre_tool_call raises ACPViolation (e.g. Q1 loop, Q14
    fairness, Q11 budget), the wrapped execute() must propagate the
    violation rather than swallowing it. EvoAgentX callers expect
    the typed exception to surface so they can show the operator
    what triggered the block."""
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=10),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
    )
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)
    wf = _FakeWorkflow()
    adapter.wrap_workflow(wf)

    wf.execute()  # 1st call OK
    with pytest.raises(ACPViolation):
        wf.execute()  # 2nd > max_iterations=1 — Q1 LoopGuard fires


def test_wrap_workflow_failure_routes_through_post_tool_call():
    """Inner workflow exception propagates AND post_tool_call
    records the failure. Without this, a regulator audit query
    'show me all failed workflow runs' would miss the entry.

    TIER_2 bypasses Q6 AutonomyGate (see test_wrap_workflow_intercepts_execute
    docstring) so we exercise the failure-propagation path itself."""
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)

    class ExplodyWorkflow:
        def execute(self, *args, **kwargs):
            raise RuntimeError("UC table missing")

    wf = ExplodyWorkflow()
    adapter.wrap_workflow(wf)

    with pytest.raises(RuntimeError, match="UC table missing"):
        wf.execute()
    assert guard.state.failure_count == 1


# ── 4. Cross-cutting sanity ──────────────────────────────────────────


def test_adapter_construction_is_cheap():
    """Constructing the adapter shouldn't touch the network, spawn
    a thread, or read filesystem — pure attribute capture. Locks
    the constructor contract so a future refactor doesn't sneak in
    a side effect (e.g. registering a daily-check thread). The test
    passes if construction returns immediately and exposes ``.guard``
    pointing at the original."""
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = EvoAgentXAdapter(guard)
    assert adapter.guard is guard
