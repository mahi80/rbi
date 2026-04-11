"""Tests for Langfuse observability callback."""

from acp import ACPConfig, ACPGuard, CostConfig, TenantConfig
from acp.observability import ACPLangfuseCallback


def test_callback_without_langfuse():
    """Should work even when langfuse is not installed."""
    callback = ACPLangfuseCallback(
        project="test",
        business_unit="test-bu",
        enabled=False,
    )
    assert callback.get_total_cost() == 0.0
    assert callback.get_scores() == []
    assert callback.get_events() == []


def test_callback_handles_events():
    config = ACPConfig(
        agent_name="test-agent",
        tenant=TenantConfig(business_unit="hindalco"),
    )
    guard = ACPGuard(config)
    callback = ACPLangfuseCallback(project="test", enabled=False)
    guard.on_event(callback.handle_event)

    guard.pre_tool_call("sap_query", args={"q": "test"})
    guard.post_tool_call("sap_query", tokens_used=500, cost_usd=0.01, success=True)

    events = callback.get_events()
    assert len(events) == 2
    assert events[0]["event_type"] == "tool_call_start"
    assert events[1]["event_type"] == "tool_call_end"


def test_callback_tracks_cost():
    callback = ACPLangfuseCallback(
        project="test",
        cost_budget_usd=1.0,
        enabled=False,
    )

    callback.trace_tool_call("tool1", cost_usd=0.25)
    callback.trace_tool_call("tool2", cost_usd=0.30)

    assert callback.get_total_cost() == 0.55


def test_callback_scores_decisions():
    callback = ACPLangfuseCallback(
        project="test",
        quality_threshold=0.85,
        enabled=False,
    )

    callback.score_decision("d1", quality=0.92, business_impact=50000)

    scores = callback.get_scores()
    assert len(scores) == 3  # quality, business_impact, compliance
    assert scores[0]["name"] == "quality"
    assert scores[0]["value"] == 0.92


def test_callback_session_lifecycle():
    config = ACPConfig(agent_name="lifecycle-test")
    guard = ACPGuard(config)
    callback = ACPLangfuseCallback(project="test", enabled=False)
    guard.on_event(callback.handle_event)

    guard.pre_tool_call("tool", args={})
    guard.post_tool_call("tool", tokens_used=100, cost_usd=0.005, success=True)
    guard.finalize("completed")

    events = callback.get_events()
    assert events[-1]["event_type"] == "session_end"
