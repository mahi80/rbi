# LangGraph Integration Guide

## Installation

```bash
pip install -e "./acp-sdk[langgraph]"
```

## 1-Line Integration (Recommended)

```python
from acp import govern

graph = builder.compile()
graph = govern(graph, "my-langgraph-agent", budget=1.0)  # Done. All tools governed.
```

Auto-detects LangGraph, wraps all ToolNode tools, sets recursion_limit, starts dashboard reporter.

## Advanced Integration (Per-Tool Control)

```python
from acp import ACPConfig, ACPGuard, LoopGuardConfig, AutonomyConfig, AutonomyTier
from acp.adapters.langgraph import LangGraphAdapter

config = ACPConfig(
    agent_name="my-langgraph-agent",
    loop_guard=LoopGuardConfig(max_iterations=15),
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
)
guard = ACPGuard(config)
adapter = LangGraphAdapter(guard)
```

## Guarded Nodes

Wrap your LangGraph nodes with ACP governance:

```python
@adapter.guarded_node
def tool_node(state):
    """This node is protected by ACP — loop, cost, autonomy checks run automatically."""
    result = call_external_tool(state["query"])
    return {"messages": [result]}

@adapter.guarded_tool
def sap_create_po(amount: int, supplier: str) -> dict:
    """Individual tool with ACP governance."""
    return sap.create_po(amount=amount, supplier=supplier)
```

## Graph Configuration

```python
from langgraph.graph import StateGraph, END

builder = StateGraph(AgentState)
builder.add_node("agent", agent_node)
builder.add_node("tools", tool_node)

# Use ACP conditional edge for continue/end/escalate
builder.add_conditional_edges(
    "agent",
    adapter.should_continue_edge,
    {"continue": "tools", "end": END, "escalate": "human_review"},
)

graph = builder.compile()

# Invoke with ACP config (recursion_limit, interrupt_before, metadata)
result = graph.invoke(
    {"messages": [user_message]},
    config=adapter.get_graph_config(),
)
```

## What the Adapter Provides

| ACP Control | LangGraph Mapping |
|------------|-------------------|
| Q1 max_iterations | `recursion_limit` parameter |
| Q6 TIER_1 | `interrupt_after` on tool nodes |
| Q6 TIER_2 | `interrupt_before` on tool nodes |
| Q6 TIER_3 | No interrupts (autonomous) |
| All controls | `guarded_node` / `guarded_tool` decorators |
| Continue/stop | `should_continue_edge` conditional function |
| Metrics | `inject_acp_state` adds metrics to graph state |
