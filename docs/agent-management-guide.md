# How to Add and Monitor Agents

Plain English guide for managing 200 agents through the ACP Dashboard.

---

## Start the Dashboard

```bash
cd acp-platform/acp-dashboard
pip install -r requirements.txt
python app.py
```

Open **http://localhost:3000** in your browser.

---

## How to Add a New Agent

### From the UI

1. Click **"+ Add Agent"** in the left sidebar
2. Fill in the form:

| Field | What to enter | Example |
|-------|--------------|---------|
| Agent Name | A short name for the agent | `finops-agent` |
| Business Unit | Which BU this agent belongs to | `treasury` |
| Framework | What framework the agent uses | `Bedrock AgentCore` |
| Endpoint URL | Where the agent is running | `https://agent.internal:8080` |
| Max Iterations | How many tool calls per session before stopping | `15` |
| Cost Budget | Max dollars per session | `1.00` |
| Token Budget | Max tokens per session | `50000` |
| Autonomy Tier | TIER_1 (read-only), TIER_2 (needs approval), TIER_3 (autonomous) | `TIER_2` |
| Require Approval | Should write actions need manager sign-off? | `Yes` |
| Webhook URL | Where to send notifications (Slack, Teams, etc.) | `https://hooks.slack.com/...` |
| Approval Timeout | How long to wait for approval before escalating | `24 hours` |

3. Click **"Register Agent"**
4. The agent appears in **"All Agents"** with status "idle"

### From the API

```bash
curl -X POST http://localhost:3000/api/agents/register \
  -d "name=finops-agent" \
  -d "bu=treasury" \
  -d "framework=Bedrock AgentCore" \
  -d "endpoint=https://agent.internal:8080" \
  -d "max_iterations=15" \
  -d "cost_budget=1.0" \
  -d "token_budget=50000" \
  -d "autonomy_tier=TIER_2" \
  -d "require_approval=on" \
  -d "webhook_url=https://hooks.slack.com/services/xxx" \
  -d "approval_timeout_hrs=24"
```

Response: `{"status": "registered", "agent_id": "agent_finops_agent_a1b2c3"}`

---

## How to Connect a Live Agent to the Dashboard

### Automatic (Recommended — 1 Line)

Set `ACP_DASHBOARD_URL` and use `govern()`. Dashboard connection is automatic:

```bash
export ACP_DASHBOARD_URL=https://acp.your-domain.com
```

```python
from acp import govern

agent = govern(agent, "finops-agent", bu="finance", budget=1.0)
# Agent auto-registers, heartbeat starts, metrics flow to dashboard.
```

### Manual Heartbeat (Advanced)

If you need custom heartbeat logic:

```python
import httpx, time, threading

DASHBOARD_URL = "https://acp.your-domain.com"
AGENT_ID = "agent_finops_agent_a1b2c3"  # From registration

def send_heartbeat():
    while True:
        try:
            httpx.post(f"{DASHBOARD_URL}/api/agents/{AGENT_ID}/heartbeat", json={
                "iterations": guard.state.iteration_count,
                "cost_usd": guard.state.total_cost_usd,
                "tool_calls": guard.state.tool_call_count,
                "status": "active",
            })
        except Exception:
            pass
        time.sleep(30)

threading.Thread(target=send_heartbeat, daemon=True).start()
```

### Curl (manual test)

```bash
curl -X POST http://localhost:3000/api/agents/agent_finops_agent_a1b2c3/heartbeat \
  -H "Content-Type: application/json" \
  -d '{
    "iterations": 847,
    "cost_usd": 12.34,
    "tool_calls": 1234,
    "override_rate": 0.12,
    "accuracy": 0.91,
    "status": "active",
    "pending_approvals": 2
  }'
```

### What Happens

- Dashboard updates the agent's metrics immediately
- If no heartbeat for 5 minutes, agent shows as **"degraded"** (yellow dot)
- If agent sends `"status": "stopped"`, it shows as **"stopped"** (red dot)

---

## How to Monitor Agents

### All Agents View

Click **"All Agents"** in the sidebar. You see:

**Global metrics at the top:**
- Total agents, active count, degraded count
- Global cost across all agents
- Total pending approvals

**Agent cards below:**
- Each card shows: name, BU, tier, framework, status
- Live stats: tool calls, cost vs budget, override rate, pending approvals
- Click any card to see detailed view

**Filter by BU:**
- Click "Treasury", "Manufacturing", "ABCL", "FinOps" buttons
- Only agents from that BU are shown

### Agent Detail View

Click any agent card. The right panel shows:

**Live metrics:**
- Iterations, cost, tool calls, override rate

**Editable configuration:**
- Change max iterations, cost budget, autonomy tier
- Enable/disable approval requirement
- Update webhook URL
- Click "Save Configuration" to apply changes

**Policies:**
- List of business rules attached to this agent
- Each rule shows: name, condition, which tools it applies to

### Monitoring Alerts

Agents that need attention:
- **Override rate > 20%** — agent is being corrected too often, needs retraining
- **Cost near budget** — agent is spending too much, might hit limit
- **Degraded status** — no heartbeat, agent might be down
- **Pending approvals > 0** — someone needs to approve/reject

---

## How Human-in-the-Loop Works

### Setting It Up

When registering an agent, check **"Require approval for write actions"**. This means:

- Read operations (query, search, forecast) → always allowed
- Write operations (create PO, send email, modify budget) → needs human approval

### What Happens at Runtime

1. Agent tries a write action (e.g., `sap_create_po`)
2. ACP Guard detects it's a write action + TIER_2 → creates approval request
3. Approval card appears in the **"Approvals"** tab
4. If webhook URL is set, notification sent to Slack/Teams
5. Manager clicks **"Approve"** or **"Reject"** in the dashboard
6. Agent continues (approved) or stops (rejected)
7. Decision logged in audit trail

### Approval Tab

Shows live cards that auto-refresh every 3 seconds:

```
procurement-agent  treasury  TIER_2               2m ago
sap_create_po
  supplier: ABC Corp
  amount:   225000
  item:     ALU-SHEET-001

  [✓ Approve]  [✗ Reject]
```

### Review Queue (RLHF)

After an agent makes a decision, it appears in **"Review Queue"**:

```
procurement-agent  treasury                    92% confidence
Input:    PR-1234: 5000kg aluminium sheets
Decision: Recommend Supplier ABC at Rs.45/kg
Reasoning: Lowest cost among CPCB-certified

Rate: ★★★★☆  4/5    [✓ Approve]  [✎ Override]
```

- **Star rating** (1-5): feeds positive signal to RLHF reward model
- **Approve**: confirms the decision was correct
- **Override**: human provides correction → negative signal → agent learns from this

---

## How to Update Agent Configuration

### From the UI

1. Click **"All Agents"** → click the agent you want to edit
2. Change any field in the configuration form
3. Click **"Save Configuration"**

### From the API

```bash
curl -X POST http://localhost:3000/api/agents/agent_finops_agent_a1b2c3/config \
  -d "max_iterations=20" \
  -d "cost_budget=5.0" \
  -d "autonomy_tier=TIER_3" \
  -d "require_approval=off"
```

### What You Can Change

| Setting | What It Controls | Hot-reload? |
|---------|-----------------|-------------|
| Max Iterations | How many tool calls before agent stops | Next session |
| Cost Budget | Max $ per session | Next session |
| Token Budget | Max tokens per session | Next session |
| Autonomy Tier | What actions the agent can take | Immediate |
| Require Approval | Whether write actions need sign-off | Immediate |
| Webhook URL | Where notifications go | Immediate |
| Approval Timeout | How long to wait for approval | Immediate |

---

## How to Remove an Agent

### From the API

```bash
curl -X DELETE http://localhost:3000/api/agents/agent_finops_agent_a1b2c3
```

The agent disappears from the dashboard. Its historical data (audit log, decisions) remains.

---

## Monitoring 200 Agents — What to Watch

| What to check | Where | Action if bad |
|--------------|-------|---------------|
| Any agent "degraded"? | All Agents → yellow dots | Check if agent is running, restart if needed |
| Override rate > 20%? | All Agents → red % | Agent needs retraining or evolution |
| Pending approvals > 0? | Sidebar badge + Approvals tab | Manager needs to approve/reject |
| Cost near budget? | Agent detail → cost vs budget | Increase budget or investigate high usage |
| Global cost growing fast? | All Agents → global cost metric | Check which agents are spending most |
| Accuracy dropping? | Review Queue → low confidence | RLHF feedback → evolution → better agent |
| Loop guard firing? | Audit log → BLOCKED entries | Agent might be stuck, check its prompt |

---

## Architecture: How It All Connects

```
200 Agents (Bedrock, Databricks, LangGraph, etc.)
    |
    | heartbeat every 30s
    v
ACP Dashboard (http://localhost:3000)
    |
    ├── All Agents tab: global metrics + per-agent cards
    ├── Agent Detail: editable config + live metrics
    ├── Approvals tab: TIER_2 approval cards
    ├── Review Queue: RLHF feedback
    ├── Audit Log: every tool call logged
    ├── Cost Center: spend tracking per BU
    ├── Drift Monitor: accuracy trends
    └── Compliance: EU AI Act / GDPR scores
```

Each agent uses ACP SDK with the configuration from the dashboard. The heartbeat API keeps metrics in sync. Human-in-the-loop flows through the Approvals tab. Feedback flows through the Review Queue into RLHF.
