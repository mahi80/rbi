"""Tests for ACPGuard — main orchestrator."""

import pytest

from acp import (
    ACPConfig,
    ACPDecision,
    ACPGuard,
    ACPViolation,
    CostConfig,
    LoopGuardConfig,
    TenantConfig,
)


def test_guard_basic_flow():
    config = ACPConfig(
        agent_name="test-agent",
        loop_guard=LoopGuardConfig(max_iterations=5),
        tenant=TenantConfig(business_unit="test-bu"),
    )
    guard = ACPGuard(config)

    guard.pre_tool_call("read_data", args={"query": "test"})
    guard.post_tool_call("read_data", tokens_used=100, cost_usd=0.001, success=True)

    assert guard.state.iteration_count == 1
    assert guard.state.total_tokens_used == 100
    assert guard.state.total_cost_usd == 0.001
    assert guard.should_continue()


def test_guard_loop_violation():
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=3, deadman_switch_steps=10),
    )
    guard = ACPGuard(config)

    for i in range(3):
        guard.pre_tool_call("tool", args={})
        guard.post_tool_call("tool", success=True)

    with pytest.raises(ACPViolation, match="Iteration limit exceeded"):
        guard.pre_tool_call("tool", args={})


def test_guard_cost_violation():
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=100),
        cost=CostConfig(budget_per_task_usd=0.10, budget_mode="hard_limit"),
    )
    guard = ACPGuard(config)

    guard.pre_tool_call("tool", args={})
    with pytest.raises(ACPViolation, match="Budget exceeded"):
        guard.post_tool_call("tool", cost_usd=0.15, success=True)


def test_guard_should_continue_false_after_budget():
    config = ACPConfig(
        loop_guard=LoopGuardConfig(max_iterations=100),
        cost=CostConfig(budget_per_task_usd=0.10, budget_mode="hard_limit"),
    )
    guard = ACPGuard(config)

    guard.pre_tool_call("tool", args={})
    guard.post_tool_call("tool", cost_usd=0.05, success=True)
    assert guard.should_continue()

    guard.pre_tool_call("tool", args={})
    guard.post_tool_call("tool", cost_usd=0.04, success=True)
    assert guard.should_continue()

    guard.pre_tool_call("tool", args={})
    with pytest.raises(ACPViolation):
        guard.post_tool_call("tool", cost_usd=0.02, success=True)


def test_guard_event_handlers():
    events = []
    config = ACPConfig()
    guard = ACPGuard(config)
    guard.on_event(lambda e: events.append(e))

    guard.pre_tool_call("test_tool", args={"x": 1})
    guard.post_tool_call("test_tool", tokens_used=50, success=True)

    assert len(events) == 2
    assert events[0].event_type == "tool_call_start"
    assert events[1].event_type == "tool_call_end"


def test_guard_decision_recording():
    config = ACPConfig(agent_name="test-agent")
    guard = ACPGuard(config)

    guard.record_decision(ACPDecision(
        decision_id="d1",
        agent_name="",
        input_summary="PR-1234",
        output_summary="Recommend supplier ABC",
        reasoning="Lowest cost",
        confidence=0.92,
    ))

    assert len(guard.state.decisions) == 1
    assert guard.state.decisions[0].decision_id == "d1"
    assert guard.state.decisions[0].agent_name == "test-agent"


def test_guard_override_recording():
    config = ACPConfig()
    guard = ACPGuard(config)

    guard.record_decision(ACPDecision(
        decision_id="d1",
        agent_name="",
        input_summary="test",
        output_summary="test",
        reasoning="test",
    ))

    guard.record_override("d1", "Manager preferred different supplier")

    assert guard.state.decisions[0].was_overridden is True
    assert "Manager preferred" in guard.state.decisions[0].override_reason


def test_guard_metrics():
    config = ACPConfig(agent_name="metrics-test", tenant=TenantConfig(business_unit="test-bu"))
    guard = ACPGuard(config)

    guard.pre_tool_call("tool", args={})
    guard.post_tool_call("tool", tokens_used=500, cost_usd=0.01, success=True)

    metrics = guard.get_metrics()
    assert metrics["agent_name"] == "metrics-test"
    assert metrics["business_unit"] == "test-bu"
    assert metrics["iterations"] == 1
    assert metrics["tokens_used"] == 500
    assert metrics["cost_usd"] == 0.01


def test_guard_finalize():
    config = ACPConfig()
    guard = ACPGuard(config)
    guard.pre_tool_call("tool", args={})
    guard.post_tool_call("tool", success=True)

    final = guard.finalize("completed")
    assert final["status"] == "completed"
    assert guard.state.status == "completed"
