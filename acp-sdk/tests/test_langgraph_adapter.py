"""Tests for LangGraph adapter."""

import pytest

from acp import ACPConfig, ACPGuard, ACPViolation, AutonomyConfig, AutonomyTier, LoopGuardConfig
from acp.adapters.langgraph import LangGraphAdapter


def test_recursion_limit():
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=15))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    assert adapter.recursion_limit == 20  # 15 + 5 buffer


def test_interrupt_before_tier2():
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    assert adapter.interrupt_before is not None
    assert "tool_node" in adapter.interrupt_before


def test_no_interrupt_tier3():
    config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    assert adapter.interrupt_before is None


def test_graph_config():
    config = ACPConfig(
        agent_name="test-agent",
        agent_version="1.0.0",
        loop_guard=LoopGuardConfig(max_iterations=10),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    )
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    graph_config = adapter.get_graph_config()
    assert graph_config["recursion_limit"] == 15
    assert graph_config["metadata"]["acp_agent"] == "test-agent"
    assert "interrupt_before" in graph_config


def test_guarded_node_success():
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=10))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    @adapter.guarded_node
    def my_node(state):
        return {"result": "ok"}

    result = my_node({})
    assert result["result"] == "ok"
    assert guard.state.iteration_count == 1


def test_guarded_node_loop_violation():
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=2, deadman_switch_steps=10))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    @adapter.guarded_node
    def my_node(state):
        return {"result": "ok"}

    my_node({})  # 1
    my_node({})  # 2

    with pytest.raises(ACPViolation, match="Iteration limit"):
        my_node({})  # 3 > 2


def test_guarded_node_failure():
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    @adapter.guarded_node
    def failing_node(state):
        raise ValueError("SAP connection failed")

    with pytest.raises(ValueError, match="SAP connection"):
        failing_node({})

    assert guard.state.failure_count == 1


def test_guarded_tool():
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    @adapter.guarded_tool
    def sap_query(query: str = "") -> dict:
        return {"data": [1, 2, 3]}

    result = sap_query(query="test")
    assert result["data"] == [1, 2, 3]
    assert guard.state.tool_call_count == 1


def test_should_continue_edge():
    config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=2, deadman_switch_steps=10))
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    assert adapter.should_continue_edge({}) == "continue"

    guard.state.iteration_count = 2
    assert adapter.should_continue_edge({}) == "end"


def test_should_continue_edge_escalate():
    config = ACPConfig()
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    guard.state.status = "escalated"
    assert adapter.should_continue_edge({}) == "escalate"


def test_inject_acp_state():
    config = ACPConfig(agent_name="inject-test")
    guard = ACPGuard(config)
    adapter = LangGraphAdapter(guard)

    state = {"messages": []}
    state = adapter.inject_acp_state(state)

    assert "_acp_metrics" in state
    assert state["_acp_metrics"]["agent_name"] == "inject-test"
    assert state["_acp_can_continue"] is True
