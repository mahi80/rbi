# ACP SDK ↔ Dashboard Communication Architecture

**How `govern()` connects any agent — anywhere — to the ACP Governance Dashboard.**

---

## Overview

The ACP SDK uses an **agent-push, dashboard-respond** model. The agent's network only needs **outbound HTTPS (port 443)** to reach the dashboard. The dashboard never initiates connections into the agent's network. This means agents can run in any VPC, subnet, cloud, or on-premise environment — no VPN, peering, or firewall changes required.

```
┌─────────────────────────────────────────────────────────┐
│  AGENT RUNTIME (any cloud, any VPC, any machine)        │
│                                                         │
│  from acp import govern                                 │
│  agent = govern(agent, "my-agent", bu="cards")          │
│                                                         │
│  ┌───────────────────────────────────────────────────┐  │
│  │ ACP SDK internals (automatic, no user code)       │  │
│  │                                                   │  │
│  │ 1. License validation (one-time on govern() call) │  │
│  │ 2. Agent registration (one-time)                  │  │
│  │ 3. Heartbeat loop (every 10s, background thread)  │  │
│  │ 4. Control enforcement (32 controls, every call)  │  │
│  │ 5. Audit event capture (tool calls, decisions)    │  │
│  └───────────────────────────────────────────────────┘  │
│                        │                                 │
│                 OUTBOUND HTTPS                           │
│                 (port 443 only)                           │
└────────────────────────┼─────────────────────────────────┘
                         │
                  ┌──────▼──────┐
                  │  INTERNET   │
                  └──────┬──────┘
                         │
┌────────────────────────▼─────────────────────────────────┐
│  ACP DASHBOARD (dashboard.acpgovernance.com)              │
│  Azure VM 20.219.134.205                                  │
│                                                           │
│  Receives heartbeats → stores in PostgreSQL               │
│  Broadcasts via WebSocket → Governance Map UI updates     │
│  Returns control commands in heartbeat response           │
│  Validates license + agent count limits                   │
└───────────────────────────────────────────────────────────┘
```

---

## Step-by-step flow

### Step 1: License Validation (on `govern()` call)

```
govern(agent, "credit-card-agent", bu="cards", budget=5.0)
  │
  ├─ Reads ACP_LICENSE_KEY from environment
  ├─ POST https://license.acpgovernance.com/api/v1/licenses/validate
  │   └─ Response: {tier: "ENTERPRISE", max_agents: 10000, days_remaining: 360}
  ├─ Starts daily revalidation thread (every 24h)
  └─ All 32 controls initialized and attached to the agent
```

If no license key is set, the SDK uses **Embedded PRO** mode (50 agents, 32 controls, works offline — no license server call needed).

### Step 2: Agent Registration (one-time)

```
POST https://dashboard.acpgovernance.com/api/agents/register
Headers: X-API-Key: sk-sbi-acp-2026
Body: {
  name: "credit-card-agent",
  bu: "cards",
  framework: "langgraph",
  max_iterations: 15,
  cost_budget: 5.0,
  autonomy_tier: "TIER_2",
  is_workflow: true,
  sub_agents: [{name: "KYC", tier: "TIER_1"}, ...]
}
Response: {agent_id: "agent_abc123"}
```

The dashboard:
- Checks `check_license_agent_limit()` — rejects if license cap reached
- Creates agent record in PostgreSQL
- Agent appears on the Governance Map UI immediately (status: "registered")

### Step 3: Heartbeat Loop (every 10 seconds, background daemon thread)

```
Every ACP_HEARTBEAT_SEC (default: 10):

POST https://dashboard.acpgovernance.com/api/agents/{agent_id}/heartbeat
Headers: X-API-Key: sk-sbi-acp-2026
Body: {
  status: "active",
  iterations: 42,
  cost_usd: 0.15,
  tokens_used: 12500,
  tool_calls: 8,
  blocked_calls: 1,
  current_stage: "kyc_verification",    // for pipeline_progress WebSocket events
  completion_pct: 65,                   // for pipeline_progress WebSocket events
  agent_name: "credit-card-agent",
  bu: "cards",
  framework: "langgraph",
  audit_events: [...],                  // batched audit log entries
  trace_spans: [...]                    // batched Langfuse/OTel spans
}
```

The dashboard:
- Updates agent metrics in PostgreSQL
- Broadcasts `heartbeat` event via WebSocket → Governance Map refreshes within ~1s
- If `current_stage` is present, also broadcasts `pipeline_progress` event
- Checks if agent is over budget → broadcasts `agent_alert` if so
- Returns control commands in the response (see Step 4)

### Step 4: Control Commands (piggybacked on heartbeat response)

The dashboard **never calls into the agent's network**. Instead, when an operator clicks Kill/Stop/Pause on the Governance Map, the command is stored in the database and returned in the next heartbeat response:

```
Heartbeat Response (normal):
  {"status": "ok"}

Heartbeat Response (operator clicked "Stop"):
  {"status": "ok", "action": "stop", "reason": "Agent stopped from Governance Map"}

Heartbeat Response (operator clicked "Kill"):
  {"status": "ok", "action": "stop", "reason": "Agent killed from dashboard", "force": true}

Heartbeat Response (operator clicked "Pause"):
  {"status": "ok", "action": "pause", "reason": "Agent governance paused from dashboard"}
```

The SDK checks the response and acts:
```python
# Inside reporter._send_heartbeat():
if resp.get("action") == "stop":
    guard.stop()       # graceful shutdown, final heartbeat sent
elif resp.get("action") == "pause":
    guard.pause()      # controls suspended, heartbeats continue
```

Maximum latency for a control command to reach the agent: **10 seconds** (one heartbeat interval).

### Step 5: Shutdown (automatic on process exit)

```
Agent process exits (normally or crash)
  │
  ├─ atexit handler fires
  ├─ Final heartbeat with status="stopped" or status="crashed"
  ├─ Session closed on dashboard
  └─ Agent shows as "offline" on Governance Map
```

---

## Environment variables (complete reference)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `ACP_DASHBOARD_URL` | Yes (for heartbeats) | empty | Dashboard URL for registration + heartbeats |
| `ACP_API_KEY` | Yes (for heartbeats) | empty | X-API-Key header for dashboard API authentication |
| `ACP_LICENSE_KEY` | No | empty | License key for enterprise validation. If absent, uses Embedded PRO (50 agents) |
| `ACP_LICENSE_SERVER` | No | `https://license.acpgovernance.com` | License server URL |
| `ACP_ENABLE_ALL_CONTROLS` | No | `true` | Activate all 32 governance controls |
| `ACP_BU` | No | `default` | Business unit for tenant isolation |
| `ACP_TIER` | No | `TIER_2` | Autonomy tier (TIER_1=read-only, TIER_2=supervised, TIER_3=autonomous) |
| `ACP_HEARTBEAT_SEC` | No | `10` | Heartbeat interval in seconds |
| `ACP_AGENT_NAME` | No | from govern() arg | Agent display name |
| `ACP_BUDGET_MODE` | No | `approval_required` | Budget enforcement mode |
| `ACP_TOKEN_BUDGET` | No | `50000` | Max tokens per task |
| `ACP_SOFT_LIMIT` | No | `0.80` | Budget soft warning threshold (80%) |
| `ACP_HARD_BLOCK` | No | `2.00` | Budget hard block threshold (200%) |

---

## Cross-cloud deployment example

Agent on AWS Lambda, dashboard on Azure:

```python
# Lambda handler
import os
os.environ["ACP_DASHBOARD_URL"] = "https://dashboard.acpgovernance.com"
os.environ["ACP_API_KEY"] = "sk-sbi-acp-2026"
os.environ["ACP_LICENSE_KEY"] = "eyJ2IjoxLCJuIjoi..."
os.environ["ACP_BU"] = "cards"

from acp import govern
from my_agent import build_credit_card_agent

agent = build_credit_card_agent()
agent = govern(agent, "credit-card-processor", bu="cards", budget=5.0)

def handler(event, context):
    return agent.invoke(event)
```

The Lambda function sends heartbeats to `dashboard.acpgovernance.com` (Azure) every 10 seconds during execution. No VPC peering, no VPN, no firewall changes — just outbound HTTPS.

---

## Network requirements

| Direction | From | To | Port | Protocol | Required? |
|---|---|---|---|---|---|
| **Outbound** | Agent runtime | `dashboard.acpgovernance.com` | 443 | HTTPS | Yes (heartbeats + registration) |
| **Outbound** | Agent runtime | `license.acpgovernance.com` | 443 | HTTPS | Optional (license validation; skip for Embedded PRO) |
| **Inbound** | (none) | Agent runtime | (none) | (none) | **Not required** — dashboard never calls into agent network |

---

## Security

- All communication is **TLS 1.2+ encrypted** (HTTPS)
- API authentication via **X-API-Key header** on every request
- License keys are **RSA-4096 signed + AES-256-GCM encrypted + HMAC-SHA512 verified**
- Git tokens (for onboarding) are **Fernet encrypted at rest** (AES-128-CBC)
- The dashboard stores agent metrics, audit events, and traces — the agent's actual data/prompts are NOT sent unless explicitly included in trace spans

---

*Document version: April 16, 2026 | Scope D verified | Owner: Mahendra (kmsb80@gmail.com)*
