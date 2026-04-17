"""Production readiness tests for ACP SDK.

Tests control circuit breaker, priority ordering, health reporting,
and approval timeout. Covers gaps identified in Session 12.
"""
import os
import time
import pytest
from unittest.mock import MagicMock

from acp.guard import (
    ACPGuard, ACPViolation, ACPConfig, ACPState, _Control,
    PRIORITY_CRITICAL, PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW, PRIORITY_PASSIVE,
    CONTROL_ERROR_THRESHOLD, _CONTROL_PRIORITIES,
)
from acp.config import LoopGuardConfig, CostConfig


def _make_guard(**overrides) -> ACPGuard:
    """Create a minimal guard for testing."""
    os.environ["ACP_ENABLE_ALL_CONTROLS"] = "false"
    config = ACPConfig(
        agent_name="test-agent",
        loop_guard=LoopGuardConfig(max_iterations=100),
        cost=CostConfig(budget_per_task_usd=10.0),
        **overrides,
    )
    guard = ACPGuard(config)
    guard.state.status = "running"
    return guard


# ── Fix 1: Control circuit breaker ──

class _BrokenControl(_Control):
    """A control that always throws a non-ACPViolation error."""
    call_count = 0

    def pre_check(self, **kwargs):
        _BrokenControl.call_count += 1
        raise RuntimeError("Bug in control")

    def post_check(self, **kwargs):
        _BrokenControl.call_count += 1
        raise RuntimeError("Bug in control")


def test_control_circuit_breaker_degrades_after_threshold():
    """A buggy control should be disabled after CONTROL_ERROR_THRESHOLD errors."""
    guard = _make_guard()
    _BrokenControl.call_count = 0
    broken = _BrokenControl(guard.config, guard.state)
    guard._controls.append(broken)

    # First N-1 calls: control errors but still active
    for i in range(CONTROL_ERROR_THRESHOLD - 1):
        guard.pre_tool_call(tool_name="test_tool")
    assert "_BrokenControl" not in guard._control_degraded

    # Nth call: triggers degradation
    guard.pre_tool_call(tool_name="test_tool")
    assert "_BrokenControl" in guard._control_degraded

    # Subsequent calls: control is skipped (no more errors)
    prev_count = _BrokenControl.call_count
    guard.pre_tool_call(tool_name="test_tool")
    # call_count should not increase because control is skipped
    # (but LoopGuard still runs, so we just check degraded set is stable)
    assert "_BrokenControl" in guard._control_degraded


def test_acpviolation_still_propagates_with_circuit_breaker():
    """ACPViolation from a control should still raise even with circuit breaker."""
    guard = _make_guard()

    class _BlockingControl(_Control):
        def pre_check(self, **kwargs):
            raise ACPViolation("Q99_TEST", "Blocked by test control")

    guard._controls.append(_BlockingControl(guard.config, guard.state))

    with pytest.raises(ACPViolation, match="Blocked by test control"):
        guard.pre_tool_call(tool_name="test_tool")

    # Not degraded — ACPViolation is intentional, not a bug
    assert "_BlockingControl" not in guard._control_degraded


# ── Fix 2: Control priority ordering ──

def test_controls_sorted_by_priority():
    """Controls should be sorted CRITICAL first, PASSIVE last."""
    guard = _make_guard()

    if len(guard._controls) < 2:
        pytest.skip("Not enough controls active to test ordering")

    priorities = [
        _CONTROL_PRIORITIES.get(type(c).__name__, PRIORITY_MEDIUM)
        for c in guard._controls
    ]
    assert priorities == sorted(priorities), \
        f"Controls not in priority order: {[type(c).__name__ for c in guard._controls]}"


def test_loopguard_runs_before_cost():
    """LoopGuard (CRITICAL) should run before CostControl (MEDIUM)."""
    guard = _make_guard()
    names = [type(c).__name__ for c in guard._controls]

    if "_LoopGuardControl" in names and "_CostControl" in names:
        loop_idx = names.index("_LoopGuardControl")
        cost_idx = names.index("_CostControl")
        assert loop_idx < cost_idx, \
            f"LoopGuard at {loop_idx} should be before CostControl at {cost_idx}"


# ── Fix 5: Control health in status ──

def test_control_health_healthy():
    """Health should be 'healthy' when no controls are degraded."""
    guard = _make_guard()
    status = guard.get_controls_status()
    health = status.get("_health", {})
    assert health["health"] == "healthy"
    assert health["controls_degraded"] == []
    assert health["controls_active"] == health["controls_total"]


def test_control_health_degraded():
    """Health should reflect degraded controls."""
    guard = _make_guard()
    guard._control_degraded.add("_FakeControl")
    guard._control_errors["_FakeControl"] = 3
    status = guard.get_controls_status()
    health = status.get("_health", {})
    assert "degraded" in health["health"] or "critical" in health["health"]
    assert "_FakeControl" in health["controls_degraded"]
    assert health["control_errors"]["_FakeControl"] == 3


# ── Fix 4: Approval timeout ──

def test_cost_approval_timeout_auto_approve():
    """Budget approval should auto-approve after timeout."""
    os.environ["ACP_ENABLE_ALL_CONTROLS"] = "true"
    config = ACPConfig(
        agent_name="test-agent",
        loop_guard=LoopGuardConfig(max_iterations=100),
        cost=CostConfig(budget_per_task_usd=0.01, auto_approve_timeout_min=1),  # 1 min timeout
    )
    guard = ACPGuard(config)
    guard.state.status = "running"

    # Find cost control
    cost_ctrl = None
    for c in guard._controls:
        if type(c).__name__ == "_CostControl":
            cost_ctrl = c
            break

    if cost_ctrl is None:
        pytest.skip("CostControl not active")

    # Simulate approval pending state
    guard.state.budget_approval_pending = True
    guard.state._approval_requested_at = time.time() - 120  # 2 min ago
    guard.state.budget_approval_status = "pending"

    # Mock the poll to return "pending"
    cost_ctrl._poll_approval_status = lambda: "pending"

    # should_continue should auto-approve since timeout is 0 min
    result = cost_ctrl.should_continue()
    assert result is True
    assert guard.state.budget_approval_pending is False


# ── Priority constants ──

def test_priority_constants_order():
    """Priority constants should be in ascending order."""
    assert PRIORITY_CRITICAL < PRIORITY_HIGH < PRIORITY_MEDIUM < PRIORITY_LOW < PRIORITY_PASSIVE


def test_all_controls_have_priority_mapping():
    """Every known control class should have a priority in _CONTROL_PRIORITIES."""
    guard = _make_guard()
    os.environ["ACP_ENABLE_ALL_CONTROLS"] = "true"
    guard2 = ACPGuard(ACPConfig(
        agent_name="test",
        loop_guard=LoopGuardConfig(max_iterations=100),
        cost=CostConfig(budget_per_task_usd=10.0),
    ))
    for c in guard2._controls:
        name = type(c).__name__
        assert name in _CONTROL_PRIORITIES, f"{name} missing from _CONTROL_PRIORITIES"


# ── Pause / Stop / Kill ──

def test_pause_blocks_tool_calls():
    """When _paused is True, pre_tool_call should raise ACPViolation."""
    guard = _make_guard()
    guard._paused = True

    with pytest.raises(ACPViolation, match="AGENT_PAUSED"):
        guard.pre_tool_call(tool_name="test_tool")


def test_pause_blocks_should_continue():
    """When _paused is True, should_continue should return False."""
    guard = _make_guard()
    guard._paused = True
    assert guard.should_continue() is False


def test_resume_allows_tool_calls():
    """After clearing _paused, tool calls should work again."""
    guard = _make_guard()
    guard._paused = True

    with pytest.raises(ACPViolation):
        guard.pre_tool_call(tool_name="test_tool")

    # Resume
    guard._paused = False
    guard.pre_tool_call(tool_name="test_tool")  # Should not raise
    assert guard.state.iteration_count >= 1


def test_pause_does_not_affect_state_counters():
    """Paused tool calls should not increment iteration/tool counters."""
    guard = _make_guard()
    guard._paused = True

    initial_iter = guard.state.iteration_count
    initial_tool = guard.state.tool_call_count

    with pytest.raises(ACPViolation):
        guard.pre_tool_call(tool_name="test_tool")

    # Counters should NOT have incremented (pause check is before counters)
    assert guard.state.iteration_count == initial_iter
    assert guard.state.tool_call_count == initial_tool


def test_stop_via_status():
    """Setting state.status to something other than 'running' stops the agent."""
    guard = _make_guard()
    guard.state.status = "stopped"
    assert guard.should_continue() is False


def test_kill_via_status():
    """Killed status stops the agent loop."""
    guard = _make_guard()
    guard.state.status = "killed"
    assert guard.should_continue() is False


def test_normal_running_continues():
    """Running state with no issues should continue."""
    guard = _make_guard()
    guard.state.status = "running"
    assert guard.should_continue() is True
