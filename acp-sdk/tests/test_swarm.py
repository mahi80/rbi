"""Tests for ACPSwarm — multi-agent swarm governance."""

import pytest
from acp.controls.swarm import ACPSwarm, SwarmMode, SwarmBudgetExceeded, SwarmRateLimited, CrossAgentLoop
from acp import AutonomyTier


def test_register_agents():
    swarm = ACPSwarm("test", global_budget_usd=10.0, max_concurrent_agents=5)
    guard1 = swarm.register_agent("agent-1")
    guard2 = swarm.register_agent("agent-2")
    assert len(swarm.get_agent_ids()) == 2
    assert guard1 is not guard2


def test_global_budget():
    swarm = ACPSwarm("test", global_budget_usd=0.10, max_concurrent_agents=10, global_iteration_limit=100)
    swarm.register_agent("agent-1")
    agent_id = swarm.get_agent_ids()[0]

    for _ in range(5):
        swarm.pre_tool_call(agent_id, "tool")
        swarm.post_tool_call(agent_id, cost_usd=0.02)

    with pytest.raises(SwarmBudgetExceeded):
        swarm.pre_tool_call(agent_id, "tool")


def test_global_iteration_limit():
    swarm = ACPSwarm("test", global_budget_usd=100, global_iteration_limit=5, max_concurrent_agents=10)
    swarm.register_agent("agent-1")
    agent_id = swarm.get_agent_ids()[0]

    for _ in range(5):
        swarm.pre_tool_call(agent_id, "tool")

    from acp.guard import ACPViolation
    with pytest.raises(ACPViolation, match="Global iteration limit"):
        swarm.pre_tool_call(agent_id, "tool")


def test_cross_agent_loop_detection():
    swarm = ACPSwarm("test", global_budget_usd=100, max_concurrent_agents=10, global_iteration_limit=100)
    swarm.register_agent("agent-a")
    swarm.register_agent("agent-b")
    swarm.register_agent("agent-c")
    ids = swarm.get_agent_ids()
    a, b, c = ids[0], ids[1], ids[2]

    swarm.pre_tool_call(a, "call", target_agent_id=b)  # A -> B
    swarm.pre_tool_call(b, "call", target_agent_id=c)  # B -> C

    with pytest.raises(CrossAgentLoop):
        swarm.pre_tool_call(c, "call", target_agent_id=a)  # C -> A = LOOP


def test_no_loop_for_linear_chain():
    swarm = ACPSwarm("test", global_budget_usd=100, max_concurrent_agents=10, global_iteration_limit=100)
    swarm.register_agent("agent-a")
    swarm.register_agent("agent-b")
    swarm.register_agent("agent-c")
    ids = swarm.get_agent_ids()

    swarm.pre_tool_call(ids[0], "call", target_agent_id=ids[1])
    swarm.pre_tool_call(ids[1], "call", target_agent_id=ids[2])
    # No loop — should pass


def test_swarm_metrics():
    swarm = ACPSwarm("test-swarm", business_unit="hindalco", global_budget_usd=50.0, max_concurrent_agents=10, global_iteration_limit=100)
    for i in range(5):
        swarm.register_agent(f"agent-{i}")

    agent_id = swarm.get_agent_ids()[0]
    swarm.pre_tool_call(agent_id, "sap_query")
    swarm.post_tool_call(agent_id, cost_usd=0.05)

    metrics = swarm.get_swarm_metrics()
    assert metrics["total_agents"] == 5
    assert metrics["swarm_name"] == "test-swarm"
    assert metrics["business_unit"] == "hindalco"
    assert metrics["global_cost_usd"] == pytest.approx(0.05, abs=0.01)
    assert metrics["global_iterations"] == 1


def test_shutdown():
    swarm = ACPSwarm("test", global_budget_usd=10, max_concurrent_agents=5, global_iteration_limit=100)
    swarm.register_agent("agent-1")
    final = swarm.shutdown()
    assert final["total_agents"] == 1


def test_200_agents():
    """Test that 200 agents can be registered and tracked."""
    swarm = ACPSwarm("mega", global_budget_usd=100, max_concurrent_agents=200, global_iteration_limit=10000)
    for i in range(200):
        swarm.register_agent(f"agent-{i:03d}")
    assert len(swarm.get_agent_ids()) == 200

    # Make 1 call per agent
    for agent_id in swarm.get_agent_ids()[:50]:  # first 50
        swarm.pre_tool_call(agent_id, "tool")
        swarm.post_tool_call(agent_id, cost_usd=0.01)

    metrics = swarm.get_swarm_metrics()
    assert metrics["total_agents"] == 200
    assert metrics["global_iterations"] == 50
