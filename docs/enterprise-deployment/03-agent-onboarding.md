# Agent Onboarding Guide

How developers wrap their agents with ACP governance and connect to the dashboard.

---

## Step 1: Register Agent in Dashboard

Before writing any code, register the agent in the dashboard:

1. Open `http://your-dashboard:3000`
2. Click **"+ Add Agent"** in sidebar
3. Fill in:
   - **Name**: `procurement-agent`
   - **BU**: `hindalco`
   - **Framework**: `LangGraph` (or CrewAI, Databricks, etc.)
   - **Endpoint**: `http://agent-server:8080`
   - **Max Iterations**: `15`
   - **Cost Budget**: `$1.00`
   - **Autonomy**: `TIER_2 (Supervised)`
   - **Require Approval**: Yes
   - **Webhook**: `https://hooks.slack.com/services/...`
4. Click **Register**
5. Note the `agent_id` from the response

## Step 2: Add ACP to Agent Code

### 1 Line — Any Framework (Recommended)

```python
from acp import govern

# Works with LangGraph, CrewAI, LangGraph Supervisor, or any Python agent
agent = govern(agent, "procurement-agent", bu="hindalco", budget=1.0)
```

All 32 active controls active. Auto-detects framework, wraps all tools, starts dashboard reporter.

### Decorator Pattern

```python
from acp import governed

@governed("procurement-agent", bu="hindalco", budget=1.0)
def build_agent():
    # Your existing code — no changes needed
    return graph.compile()
```

### Advanced — Full Control (Per-Tool Wrapping)

```python
import os
from acp import (
    ACPConfig, ACPGuard, LoopGuardConfig, CostConfig,
    AutonomyConfig, AutonomyTier, TenantConfig,
)

config = ACPConfig(
    agent_name="procurement-agent",
    license_key=os.environ.get("ACP_LICENSE_KEY", ""),
    loop_guard=LoopGuardConfig(max_iterations=15, token_budget=50000),
    cost=CostConfig(budget_per_task_usd=1.0),
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="hindalco"),
)

guard = ACPGuard(config)
guard.pre_tool_call("sap_create_po", args={"amount": 225000}, user_role="manager")
guard.post_tool_call("sap_create_po", result={"po_id": "PO-001"}, cost_usd=0.01)
```

### With Business Rules (Q2: Code, Not Prompt)

```python
from acp.controls.policy_engine import Policy, PolicyEngine

policies = PolicyEngine()
policies.add_policy(Policy(
    name="credit_limit",
    check=lambda ctx: ctx.get("amount", 0) <= 1_000_000,
    deny_message="Amount exceeds Rs.10L credit limit",
    applies_to=["sap_create_po"],
))

# Before tool call:
policies.evaluate("sap_create_po", {"amount": 225000})  # Passes
policies.evaluate("sap_create_po", {"amount": 2000000})  # Raises PolicyViolation
```

## Step 3: Add Heartbeat (5 Lines)

This sends live metrics to the dashboard every 30 seconds:

```python
import httpx, threading, time

DASHBOARD_URL = "http://your-dashboard:3000"
AGENT_ID = "agent_procurement_agent"  # From Step 1

def heartbeat():
    while True:
        try:
            metrics = guard.get_metrics()
            httpx.post(f"{DASHBOARD_URL}/api/agents/{AGENT_ID}/heartbeat", json={
                "iterations": metrics["iterations"],
                "cost_usd": metrics["cost_usd"],
                "tool_calls": metrics["tool_calls"],
                "override_rate": metrics.get("override_rate", 0),
                "status": "active",
                "pending_approvals": 0,
            }, timeout=5)
        except Exception:
            pass  # Dashboard might be temporarily down
        time.sleep(30)

threading.Thread(target=heartbeat, daemon=True).start()
```

## Step 4: Use Framework Adapter (Optional)

If you use a specific framework, the adapter generates native configs:

```python
# LangGraph
from acp.adapters.langgraph import LangGraphAdapter
adapter = LangGraphAdapter(guard)

@adapter.guarded_node
def my_tool_node(state):
    return call_tool(state)

graph_config = adapter.get_graph_config()  # recursion_limit, interrupt_before

# CrewAI
from acp.adapters.crewai import CrewAIAdapter
adapter = CrewAIAdapter(guard)
agent_config = adapter.get_agent_config()  # max_iter, memory, delegation

# Databricks
from acp.adapters.databricks import DatabricksAdapter
adapter = DatabricksAdapter(guard)
model_config = adapter.get_model_config()  # MLflow tags, registered model name
```

## Step 5: Add Observability (Optional)

```python
from acp.observability import ACPLangfuseCallback

callback = ACPLangfuseCallback(
    project="procurement",
    business_unit="hindalco",
    langfuse_public_key=os.environ.get("LANGFUSE_PUBLIC_KEY"),
    langfuse_secret_key=os.environ.get("LANGFUSE_SECRET_KEY"),
)
guard.on_event(callback.handle_event)
```

## Checklist

- [ ] Agent registered in dashboard (note the `agent_id`)
- [ ] `ACPConfig` created with correct settings
- [ ] `ACPGuard` wrapping every tool call (pre + post)
- [ ] Heartbeat thread started (sends metrics every 30s)
- [ ] Business rules added via PolicyEngine (not in prompts)
- [ ] Framework adapter used (if applicable)
- [ ] Langfuse callback connected (if using observability)
- [ ] Tested: agent stops at iteration limit
- [ ] Tested: agent stops at cost budget
- [ ] Tested: TIER_1 user blocked from write actions
