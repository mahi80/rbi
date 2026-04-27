# Databricks Production Setup — Monitor Agents Like AWS

How to go from "notebook test" to "200 agents monitored in the dashboard."

---

## The Gap: Notebook vs Production

| Notebook (what we did) | Production (what we need) |
|----------------------|--------------------------|
| ACP SDK inline in one cell | ACP SDK installed as cluster library |
| Run manually, see output | Agents run 24/7 as Databricks Jobs |
| No dashboard connection | Heartbeat to ACP Dashboard every 30s |
| No MLflow | ACP metrics logged to MLflow |
| Single notebook | 200 agents across multiple notebooks/jobs |

---

## Step 1: Install ACP SDK as Cluster Library

### Option A: Upload wheel to DBFS

```bash
# On your laptop:
cd acp-platform/acp-sdk
pip wheel . -w dist/

# Upload to Databricks:
databricks fs cp dist/acp_sdk-0.1.0-py3-none-any.whl dbfs:/libraries/acp_sdk-0.1.0-py3-none-any.whl
```

Then in Databricks: Compute → Your Cluster → Libraries → Install New → DBFS → `/libraries/acp_sdk-0.1.0-py3-none-any.whl`

### Option B: Install from GitHub (if public)

In notebook cell:
```python
%pip install git+https://github.com/mahi80/ACP_governance_framework-.git#subdirectory=acp-sdk
```

### Option C: Init script on cluster

Create `/dbfs/init-scripts/install-acp.sh`:
```bash
#!/bin/bash
pip install git+https://github.com/mahi80/ACP_governance_framework-.git#subdirectory=acp-sdk
```

Attach to cluster: Compute → Advanced → Init Scripts → add the path.

After this, every notebook on the cluster can do `from acp import ACPConfig, ACPGuard`.

---

## Step 2: Build an Agent That Reports to Dashboard

```python
# Databricks Notebook: procurement_agent.py

from acp import (
    ACPConfig, ACPGuard, ACPDecision,
    LoopGuardConfig, CostConfig, AutonomyConfig, AutonomyTier,
    TenantConfig,
)
from acp.adapters.databricks import DatabricksAdapter
from acp.observability import ACPLangfuseCallback
import mlflow
import httpx
import threading
import time

# ── ACP Config ──
config = ACPConfig(
    agent_name="procurement-agent",
    agent_version="1.0.0",
    loop_guard=LoopGuardConfig(max_iterations=15),
    cost=CostConfig(budget_per_task_usd=1.0),
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="treasury"),
)

guard = ACPGuard(config)
adapter = DatabricksAdapter(guard)

# ── Dashboard Heartbeat ──
DASHBOARD_URL = "http://your-dashboard:3000"  # ACP Dashboard URL
AGENT_ID = "agent_procurement_agent"          # From dashboard registration

def heartbeat_loop():
    """Send metrics to ACP Dashboard every 30 seconds."""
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
            pass
        time.sleep(30)

# Start heartbeat in background
threading.Thread(target=heartbeat_loop, daemon=True).start()

# ── MLflow Logging ──
mlflow.set_experiment("/acp-agents/procurement")

with mlflow.start_run(run_name="procurement-session"):
    mlflow.log_params({
        "acp.agent": config.agent_name,
        "acp.bu": config.tenant.business_unit,
        "acp.max_iterations": config.loop_guard.max_iterations,
        "acp.cost_budget": config.cost.budget_per_task_usd,
    })

    # ── Agent Loop ──
    while guard.should_continue():
        # Your agent logic here:
        # 1. Get user query
        # 2. Call LLM (via Databricks Foundation Model or OpenAI)
        # 3. Execute tools with guard.pre/post_tool_call
        # 4. Record decisions

        guard.pre_tool_call("sap_query", args={"query": "inventory"})
        result = call_sap_api()  # Your real tool call
        guard.post_tool_call("sap_query", result=result, tokens_used=500, cost_usd=0.005)

        break  # Remove this — just for example

    # Log final metrics to MLflow
    final = guard.finalize("completed")
    mlflow.log_metrics({
        "acp.iterations": final["iterations"],
        "acp.cost_usd": final["cost_usd"],
        "acp.tool_calls": final["tool_calls"],
    })
```

---

## Step 3: Register Agent in Dashboard

Before running the agent, register it in the ACP Dashboard:

### From the UI
1. Open `http://your-dashboard:3000`
2. Click **"+ Add Agent"**
3. Fill in: name=`procurement-agent`, BU=`treasury`, framework=`Databricks`
4. Set governance: iterations=15, budget=$1.00, tier=TIER_2
5. Click **Register**
6. Note the `agent_id` — use it in the heartbeat code above

### From the API
```bash
curl -X POST http://your-dashboard:3000/api/agents/register \
  -d "name=procurement-agent" \
  -d "bu=treasury" \
  -d "framework=Databricks" \
  -d "endpoint=databricks-job://12345" \
  -d "max_iterations=15" \
  -d "cost_budget=1.0" \
  -d "autonomy_tier=TIER_2" \
  -d "require_approval=on"
```

---

## Step 4: Run as Databricks Job (24/7)

Instead of running manually in a notebook, schedule as a Job:

1. Go to **Jobs & Pipelines** → **Create Job**
2. Task type: **Notebook**
3. Notebook: `/acp-agents/procurement_agent`
4. Cluster: Your cluster with ACP SDK installed
5. Schedule: **Continuous** or **Every 5 minutes**
6. Notifications: Email on failure

Now the agent runs continuously. The heartbeat sends metrics to the dashboard every 30 seconds. You see live status in the "All Agents" tab.

---

## Step 5: Monitor in Dashboard

Open `http://your-dashboard:3000`. You'll see:

**All Agents tab:**
```
procurement-agent  treasury  TIER_2  Databricks  ● active
  Calls: 1234  Cost: $18.45/$1.00  Override: 15%  Pending: 2
```

**Click the agent** → detail panel shows:
- Live metrics (updating every 30s via heartbeat)
- Editable configuration (change budget, tier, webhook)
- Policy list

**Approvals tab:**
- When agent hits a TIER_2 write action, approval card appears
- Manager clicks Approve/Reject
- Webhook fires to Slack/Teams

**Review Queue:**
- Agent decisions appear for human rating
- Star ratings + overrides feed RLHF

---

## Step 6: Scale to 200 Agents

Register 200 agents in the dashboard (UI or API). Each agent:

1. Has its own Databricks Job (or shared notebook with different configs)
2. Uses its own `ACPGuard` with its own config
3. Sends heartbeat to dashboard every 30s
4. Shows up in the "All Agents" tab

### Bulk Registration

```python
import httpx

agents = [
    {"name": f"procurement-{i}", "bu": "treasury", "framework": "Databricks"} for i in range(80)
] + [
    {"name": f"maintenance-{i}", "bu": "treasury", "framework": "Databricks"} for i in range(40)
] + [
    {"name": f"dispatch-{i}", "bu": "manufacturing", "framework": "Databricks"} for i in range(30)
] + [
    {"name": f"quality-{i}", "bu": "manufacturing", "framework": "Databricks"} for i in range(25)
] + [
    {"name": f"analytics-{i}", "bu": "abcl", "framework": "Databricks"} for i in range(25)
]

for a in agents:
    resp = httpx.post("http://dashboard:3000/api/agents/register", data={
        "name": a["name"], "bu": a["bu"], "framework": a["framework"],
        "endpoint": f"databricks-job://{a['name']}",
        "max_iterations": "15", "cost_budget": "1.0",
        "autonomy_tier": "TIER_2", "require_approval": "on",
    })
    print(f"Registered: {a['name']} -> {resp.json()['agent_id']}")

print(f"Total: {len(agents)} agents registered")
```

---

## Architecture

```
200 Databricks Jobs (agents)
    |
    | heartbeat every 30s
    | (iterations, cost, tool_calls, override_rate, status)
    v
ACP Dashboard (http://dashboard:3000)
    |
    ├── All Agents: 200 cards with live metrics
    ├── Approvals: TIER_2 write actions need sign-off
    ├── Review Queue: rate decisions for RLHF
    ├── Cost Center: total spend across all agents
    └── Drift Monitor: accuracy trends per agent
    |
    | webhook on approve/reject
    v
Slack / Teams / ServiceNow

Each agent also logs to:
    ├── MLflow (model metrics, params, artifacts)
    ├── Langfuse (LLM traces, decision quality)
    └── Lakehouse Monitor (drift detection via Inference Tables)
```

---

## What's the Same as AWS Bedrock

| Capability | Bedrock (finops agent) | Databricks (procurement agent) |
|-----------|----------------------|-------------------------------|
| ACP SDK | Same `ACPGuard` + `ACPConfig` | Same `ACPGuard` + `ACPConfig` |
| Governance | Same 33 active controls (Q1-Q36) | Same 33 active controls (Q1-Q36) |
| Dashboard | Same heartbeat API | Same heartbeat API |
| Approvals | Same approval cards | Same approval cards |
| Review Queue | Same RLHF feedback | Same RLHF feedback |
| Cost tracking | Same per-session budget | Same per-session budget |
| Monitoring | CloudWatch metrics | MLflow metrics |
| Framework adapter | `BedrockAgentCoreAdapter` | `DatabricksAdapter` |

**The SDK code is identical. The dashboard is the same. The monitoring is the same. Only the deployment mechanism changes (AgentCore runtime vs Databricks Job).**
