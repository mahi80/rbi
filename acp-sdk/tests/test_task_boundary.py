"""v0.8.2 — per-task counters reset at every invocation (ACPGuard.begin_task).

Before: Q1's iteration cap and Q11's per-task budget counted for the guard's
whole lifetime, so a server governed with govern() was blocked after
``max_iterations`` calls in total (about one loan application).
"""

from __future__ import annotations

import asyncio

import pytest

from acp import ACPConfig, ACPGuard, ACPViolation, LoopGuardConfig, get_guard, govern


def _guard(max_iter: int = 3) -> ACPGuard:
    return ACPGuard(ACPConfig(agent_name="server", loop_guard=LoopGuardConfig(max_iterations=max_iter)))


def test_begin_task_resets_per_task_counters_and_keeps_session_state():
    g = _guard(max_iter=3)
    for i in range(3):
        g.pre_tool_call("step", {"i": i})
        g.post_tool_call("step", result={}, success=True, tokens_used=10, cost_usd=0.01)
    with pytest.raises(ACPViolation):
        g.pre_tool_call("step", {"i": 99})  # 4th call of the task trips Q1
    g._paused = False
    tid = g.begin_task("alert-42")
    assert tid == "alert-42"
    assert g.state.iteration_count == 0 and g.state.tool_call_count == 0
    assert g.state.total_cost_usd == 0.0 and g.state.total_tokens_used == 0
    assert g.state.task_count == 1
    g.pre_tool_call("step", {"i": 0})  # a fresh task may run again
    starts = [e for e in g.state.events if e.event_type == "task_start"]
    assert starts and starts[-1].data["task_id"] == "alert-42"
    assert starts[-1].data["previous_task"] is None  # first explicit task
    g.begin_task()
    assert g.state.task_count == 2
    prev = [e for e in g.state.events if e.event_type == "task_start"][-1].data["previous_task"]
    assert prev["task_id"] == "alert-42" and prev["iterations"] == 1


def test_begin_task_does_not_clear_the_pause_flag():
    g = _guard()
    g._paused = True
    g.begin_task()
    assert g._paused is True
    with pytest.raises(ACPViolation):
        g.pre_tool_call("step", {})


class _FakeGraph:
    """Looks enough like a compiled LangGraph for _wrap_langgraph."""

    nodes: dict = {}

    def __init__(self):
        self.calls: list[tuple[str, dict | None]] = []

    def invoke(self, input_data, config=None, **kw):
        self.calls.append(("invoke", config))
        return {"ok": True}

    async def ainvoke(self, input_data, config=None, **kw):
        self.calls.append(("ainvoke", config))
        return {"ok": True}

    def stream(self, input_data, config=None, **kw):
        self.calls.append(("stream", config))
        yield {"chunk": 1}

    async def astream(self, input_data, config=None, **kw):
        self.calls.append(("astream", config))
        yield {"chunk": 1}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("ACP_HOME", str(tmp_path))
    monkeypatch.delenv("ACP_DASHBOARD_URL", raising=False)


def test_langgraph_entry_points_open_a_task_per_call():
    graph = govern(_FakeGraph(), name="graph-server", framework="langgraph", max_iterations=7)
    guard = get_guard(graph)
    graph.invoke({"x": 1})
    asyncio.run(graph.ainvoke({"x": 2}))
    list(graph.stream({"x": 3}))

    async def _drain():
        async for _ in graph.astream({"x": 4}):
            pass

    asyncio.run(_drain())
    assert guard.state.task_count == 4
    assert [c[0] for c in graph.calls] == ["invoke", "ainvoke", "stream", "astream"]
    assert all(c[1]["recursion_limit"] == 7 + 5 for c in graph.calls)  # ACP recursion limit injected


def test_langgraph_task_boundary_makes_the_iteration_cap_per_invocation():
    graph = govern(_FakeGraph(), name="graph-cap", framework="langgraph", max_iterations=2)
    guard = get_guard(graph)
    for _ in range(3):  # three "requests", each with two node calls
        graph.invoke({})
        guard.pre_tool_call("node_a", {})
        guard.post_tool_call("node_a", result={}, success=True)
        guard.pre_tool_call("node_b", {})
        guard.post_tool_call("node_b", result={}, success=True)
    assert guard.state.task_count == 3  # never tripped Q1 across requests
