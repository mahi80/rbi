# ACP Dashboard — ABG Governance Command Center

Complete guide to the HTMX-powered dashboard with human-in-the-loop approvals, RLHF feedback, and process management.

---

## Quick Start

```bash
cd acp-dashboard
pip install -r requirements.txt
python app.py
# Open http://localhost:3000
```

No API keys needed. Runs with demo data out of the box.

---

## Dashboard Tabs (11 total)

| Tab | Purpose | Key Feature |
|-----|---------|-------------|
| **Overview** | Live metrics, compliance scores, agent summary | Auto-refresh every 5s |
| **Processes** | Flat list of ABG agent processes | Filter by BU, live stats per process |
| **Approvals** | TIER_2 actions waiting for manager sign-off | Accept/Reject cards, auto-refresh 3s, webhooks |
| **Review Queue** | Rate agent decisions for RLHF | Star rating (1-5) + override with reason |
| **Agents** | Agent inventory | Filter by BU, version, tier, risk |
| **33 Controls** | Status grid of all governance controls (Q1-Q36) | Active/warning/inactive per control |
| **Audit Log** | Every tool call recorded | Paginated, filterable, ALLOWED/BLOCKED badges |
| **Cost Center** | Spend tracking per BU | 30-day daily chart, BU breakdown |
| **Drift Monitor** | Accuracy + override rate trends | 12-week history with threshold lines |
| **Compliance** | EU AI Act / GDPR / OWASP scores | Gap analysis with remediation tracking |
| **Red Team** | Adversarial test results | Pass/fail, CVSS scores, attack categories |

---

## Human-in-the-Loop Approvals

### How It Works

When an agent reaches a TIER_2 action (e.g., creating a purchase order), the system pauses and waits for human approval:

```
Agent hits sap_create_po (TIER_2 action)
    |
    v
ACPGuard raises Q6 autonomy interrupt
    |
    v
Approval record created in gateway
    |
    v
Dashboard shows approval card (auto-refresh 3s)
    |
    +--> Webhook fires to Slack/Teams/ServiceNow
    |
    v
Manager sees card in dashboard:
    +-------------------------------------------+
    | procurement-agent  treasury  TIER_2  2m ago|
    | sap_create_po                              |
    |   supplier: ABC Corp                       |
    |   amount:   225000                         |
    |   item:     ALU-SHEET-001                  |
    |                                            |
    |   [Approve]  [Reject]                      |
    +-------------------------------------------+
    |
    v
Manager clicks Approve or Reject
    |
    +--> Approval: agent resumes, audit log entry, webhook "approval_granted"
    |
    +--> Rejection: agent stops, reason captured, webhook "approval_rejected",
         feedback captured for RLHF (Q12)
```

### Approval Card Features

- **Auto-refresh**: Cards update every 3 seconds (HTMX `hx-trigger="every 3s"`)
- **Accept**: One-click approve with confirmation dialog
- **Reject**: Opens inline text input for rejection reason
- **Disappear on action**: Card removed via `hx-swap="outerHTML"` after decision
- **Sidebar badge**: Red dot shows count of pending approvals
- **Webhook**: Fires POST to `ACP_WEBHOOK_URL` on every approve/reject
- **Audit trail**: Every approval/rejection logged with timestamp, user, reason

### API Endpoints

```bash
# Approve an action
curl -X POST http://localhost:3000/api/approvals/apr_001/approve

# Reject with reason
curl -X POST "http://localhost:3000/api/approvals/apr_002/reject?reason=Need+retest+first"

# Get pending approvals (HTMX partial)
curl http://localhost:3000/partials/approvals
```

### Webhook Integration

Set `ACP_WEBHOOK_URL` in `.env` to receive notifications on every approval/rejection:

```bash
# Slack
ACP_WEBHOOK_URL=https://hooks.slack.com/services/T00/B00/xxxx

# Microsoft Teams
ACP_WEBHOOK_URL=https://outlook.office.com/webhook/xxxx

# ServiceNow
ACP_WEBHOOK_URL=https://your-instance.service-now.com/api/now/table/incident

# Custom endpoint
ACP_WEBHOOK_URL=https://your-api.com/acp-webhooks
```

Webhook payload format:
```json
{
    "event": "approval_granted",
    "data": {
        "id": "apr_001",
        "agent": "procurement-agent",
        "bu": "treasury",
        "action": "sap_create_po",
        "args": {"supplier": "ABC Corp", "amount": 225000},
        "decided_by": "Rajesh Kumar (CDO)",
        "decided_at": 1712150400
    }
}
```

---

## Review Queue (RLHF Feedback)

### How It Works

After an agent makes a decision, it appears in the Review Queue for human evaluation. This feedback trains the RLHF reward model that drives self-evolution.

```
Agent recommends Supplier ABC at Rs.45/kg
    |
    v
Decision appears in Review Queue:
    +-------------------------------------------+
    | procurement-agent  treasury   92% confidence
    |                                            |
    | Input:   PR-1234: 5000kg aluminium sheets  |
    | Decision: Recommend Supplier ABC at Rs.45  |
    | Reasoning: Lowest cost, CPCB certified     |
    |                                            |
    | Rate: ★★★★☆  4/5   [Approve] [Override]   |
    +-------------------------------------------+
    |
    +-- Star rating: 1-5 stars (clickable)
    |   -> Positive reward signal for RLHF
    |
    +-- Approve: confirms the decision was correct
    |   -> reward = +1 for this pattern
    |
    +-- Override: human provides correction
        -> Opens text input for "what should have happened"
        -> reward = -1 for this pattern
        -> Correction feeds into evolution engine
```

### How Feedback Feeds RLHF

```
Review Queue feedback
    |
    v
FeedbackCollector (Q12) stores structured data
    |
    v
RewardModel trains: override = -1, approval = +1
    |
    v
Fitness function adjusted (agents with overrides get lower fitness)
    |
    v
evolveRL genetic algorithm evolves better config
    |
    v
New agent version deployed (without manual prompt engineering)
```

### API Endpoint

```bash
# Rate a decision (approval)
curl -X POST "http://localhost:3000/api/feedback/rev_001?rating=5"

# Override a decision
curl -X POST "http://localhost:3000/api/feedback/rev_002?rating=2&override=Should+use+Supplier+ABC+instead"
```

---

## Processes View

### How It Works

Shows all ABG agent processes in a flat list with BU filter tags. Each process card shows live metrics.

```
+----------------------------------+
| Aluminium Procurement            |
| treasury  TIER_2  * active       |
|                                  |
| Decisions  Pending  Override Cost|
|    12        2       15%    $0.45|
|                                  |
| procurement-agent                |
+----------------------------------+
```

### Metrics Per Process

| Metric | What It Means |
|--------|---------------|
| Decisions Today | Number of decisions the agent made today |
| Pending Approvals | TIER_2 actions waiting for human approval |
| Override Rate | % of decisions overridden by humans |
| Cost Today | Total API cost for this process today |

### Filtering

Filter by business unit using the buttons at the top:

- **All** — Shows all 6 processes across treasury, manufacturing, abcl
- **Treasury** — Aluminium Procurement, Smelter Maintenance, Supplier Analysis
- **Manufacturing** — Cement Dispatch, Quality Inspection
- **ABCL** — Chemical Sourcing

---

## Authentication

### Without OAuth (Development)

No setup needed. Dashboard auto-logs in as "Local User":

```bash
cd acp-dashboard && python app.py
# Open http://localhost:3000 — no login page shown
```

### With Google / Microsoft SSO

See [OAuth Setup Guide](./oauth-setup.md) for step-by-step instructions.

```bash
# In .env
GOOGLE_CLIENT_ID=123456789.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxx

# OR
MICROSOFT_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
MICROSOFT_CLIENT_SECRET=xxxxx
MICROSOFT_TENANT_ID=your-tenant-id
```

When OAuth is configured:
- Login page shows Google / Microsoft SSO buttons
- User avatar + name + provider shown in sidebar
- Logout button available
- Session persists across browser refreshes

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ACP_DASHBOARD_PORT` | `3000` | Dashboard port |
| `ACP_DASHBOARD_SECRET_KEY` | Random | Session encryption key (set to stable value in production) |
| `OAUTH_REDIRECT_BASE` | `http://localhost:3000` | Base URL for OAuth callbacks |
| `GOOGLE_CLIENT_ID` | — | Google OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | — | Google OAuth client secret |
| `MICROSOFT_CLIENT_ID` | — | Microsoft Entra ID client ID |
| `MICROSOFT_CLIENT_SECRET` | — | Microsoft Entra ID client secret |
| `MICROSOFT_TENANT_ID` | `common` | Azure AD tenant ID |
| `ACP_WEBHOOK_URL` | — | Webhook endpoint for approval notifications |
| `ACP_DATABASE_URL` | `sqlite:///acp_dashboard.db` | Database connection string (PostgreSQL for production) |

---

## Persistent Database

All agent data, governance events, and audit logs are stored in a SQL database via SQLAlchemy ORM. Data persists across dashboard restarts.

### Default (SQLite — zero config)

No setup needed. Dashboard creates `acp_dashboard.db` in the working directory:

```bash
cd acp-dashboard && python app.py
# Data saved to acp_dashboard.db — survives restarts
```

### Production (PostgreSQL)

Set `ACP_DATABASE_URL` to connect to AWS RDS, Azure PostgreSQL Flexible Server, Docker PostgreSQL, or on-prem:

```bash
# AWS RDS (recommended: add database to existing RDS instance)
ACP_DATABASE_URL=postgresql://acpadmin:password@your-rds.us-east-1.rds.amazonaws.com:5432/acp_dashboard

# Azure PostgreSQL Flexible Server
ACP_DATABASE_URL=postgresql://acpadmin:password@your-server.postgres.database.azure.com:5432/acp_dashboard

# Docker
ACP_DATABASE_URL=postgresql://acp:password@localhost:5432/acp

# On-prem
ACP_DATABASE_URL=postgresql://acp:password@db.internal:5432/acp
```

Tables auto-created on first run. No manual migration needed.

### New Client Setup (AWS)

If you already have an RDS instance, add a new database for the dashboard (no extra cost):

```bash
# 1. Connect to existing RDS
psql -h <YOUR_RDS_HOSTNAME> -U acpadmin -d postgres

# 2. Create dashboard database
CREATE DATABASE acp_dashboard;

# 3. Set environment on EC2
export ACP_DATABASE_URL=postgresql://acpadmin:<PASSWORD>@<YOUR_RDS_HOSTNAME>:5432/acp_dashboard
export ACP_SEED_DEMO=false

# 4. Restart dashboard — tables auto-created
```

### New Client Setup (Azure)

```bash
# 1. Create Azure Database for PostgreSQL Flexible Server (~$15/month)
az postgres flexible-server create \
  --name acp-dashboard-db \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --location <YOUR_REGION> \
  --admin-user acpadmin \
  --admin-password <YOUR_PASSWORD> \
  --sku-name Standard_B1ms \
  --storage-size 32 \
  --version 16

# 2. Allow your VM's IP
az postgres flexible-server firewall-rule create \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --name acp-dashboard-db \
  --rule-name AllowVM \
  --start-ip-address <VM_IP> \
  --end-ip-address <VM_IP>

# 3. Create database
az postgres flexible-server db create \
  --resource-group <YOUR_RESOURCE_GROUP> \
  --server-name acp-dashboard-db \
  --database-name acp_dashboard

# 4. Set environment on Azure VM
export ACP_DATABASE_URL=postgresql://acpadmin:<PASSWORD>@acp-dashboard-db.postgres.database.azure.com:5432/acp_dashboard
export ACP_SEED_DEMO=false

# 5. Restart dashboard — tables auto-created
```

### Database Models

| Table | What Gets Logged |
|-------|-----------------|
| `agents` | Registration, config, heartbeat, status, cost, iterations, sub-agents |
| `approvals` | TIER_2 approval requests, decisions, timestamps |
| `audit_log` | Every tool call and governance decision with cost/token metrics |
| `reviews` | LLM-as-judge review records with RLHF feedback |
| `sessions` | Per-session traces, duration, tool calls, cost |
| `evaluations` | LLM-as-judge scores (groundedness, relevance, safety, policy) |
| `global_policies` | 30 default + custom NL policies (regex, keyword, SQL, shell) |
| `content_violations` | Every content scan violation with pattern, severity, snippet |
| `notification_config` | Alert channel settings (Slack, Teams, Telegram, Email, SMTP) |
| `processes` | Business processes linked to agents |

### Demo Data

Set `ACP_SEED_DEMO=false` (default) for production — only real agent data appears. Set `ACP_SEED_DEMO=true` for demos and testing to populate sample agents.

---

## Connecting Agents to Dashboard

Any agent running anywhere (EC2, Lambda, Databricks, Azure, on-prem) can connect to the dashboard.

### Automatic (1 Line — Recommended)

Just set `ACP_DASHBOARD_URL` env var and use `govern()`:

```bash
export ACP_DASHBOARD_URL=https://acp.your-domain.com
```

```python
from acp import govern

agent = govern(agent, "my-agent", bu="treasury", budget=1.0)
# Dashboard reporter starts automatically. Agent appears in dashboard.
```

### Manual Reporter (Advanced)

```python
from acp import ACPConfig, ACPGuard
from acp.reporter import ACPDashboardReporter

config = ACPConfig(agent_name="my-agent")
guard = ACPGuard(config)

reporter = ACPDashboardReporter(
    guard,
    dashboard_url="https://acp.your-domain.com",
    framework="LangGraph",
    heartbeat_sec=10,
)
reporter.start()

# ... agent runs ...
reporter.stop()
```

### What Happens

1. `reporter.start()` → POST `/api/agents/register` → gets `agent_id`
2. Background thread → POST `/api/agents/{id}/heartbeat` every 10s with live metrics
3. Dashboard shows agent card with status, iterations, cost, tool calls
4. WebSocket pushes update to all connected browsers
5. `reporter.stop()` → sends final heartbeat with status `stopped`

### Environment Variables

| Variable | Description |
|----------|-------------|
| `ACP_DASHBOARD_URL` | Dashboard base URL (alternative to constructor param) |
| `ACP_AGENT_ID` | Pre-assigned agent ID (skips registration) |
| `ACP_HEARTBEAT_SEC` | Heartbeat interval in seconds (default: 10) |
| `ACP_FRAMEWORK` | Framework name shown in UI |

If `ACP_DASHBOARD_URL` is not set, the reporter is a no-op — agent runs normally without dashboard reporting.

---

## WebSocket Real-Time Updates

The dashboard uses WebSocket for live updates without polling. Events are pushed instantly to all connected browsers.

### Connection

The dashboard auto-connects to `ws://host/ws` on page load. A connection indicator in the sidebar shows status:
- Green dot: Connected (live updates active)
- Red dot: Disconnected (auto-reconnects with exponential backoff)
- Orange dot: Connecting

### Events

| Event | Trigger | Dashboard Action |
|-------|---------|-----------------|
| `heartbeat` | Agent sends metrics update | Updates agent card in real-time |
| `approval_created` | New TIER_2 action pending | Toast notification + badge count update |
| `approval_resolved` | Manager approves/rejects | Toast notification + card removal |
| `agent_registered` | New agent registered | Toast notification |
| `agent_alert` | Agent over budget or degraded | Warning toast notification |

### Toast Notifications

Events trigger slide-in toast notifications (top-right corner) with severity colors:
- **Info** (blue): Heartbeats, status changes
- **Success** (green): Approvals, registrations
- **Warning** (orange): Over-budget alerts, degraded agents
- **Error** (red): Failed agents, connection lost

---

## API Reference

### Dashboard Routes

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/` | Main dashboard |
| GET | `/login` | Login page |
| GET | `/auth/google` | Google OAuth start |
| GET | `/auth/microsoft` | Microsoft OAuth start |
| GET | `/logout` | Sign out |
| GET | `/health` | Health check (includes pending count) |

### HTMX Partial Routes

| Method | Route | Parameters | Description |
|--------|-------|------------|-------------|
| GET | `/partials/metrics` | — | Live metric cards (auto-refresh) |
| GET | `/partials/agents` | `bu` | Agent inventory table |
| GET | `/partials/controls` | — | 33 active controls (Q1-Q36) status grid |
| GET | `/partials/audit` | `bu`, `page`, `limit` | Paginated audit log |
| GET | `/partials/cost-chart` | — | 30-day cost bar chart |
| GET | `/partials/drift-chart` | — | Accuracy + override trends |
| GET | `/partials/compliance` | — | Compliance scorecards |
| GET | `/partials/processes` | `bu` | Process cards |
| GET | `/partials/approvals` | — | Pending approval cards |
| GET | `/partials/review` | `bu` | Review queue |

### Action API Routes

| Method | Route | Parameters | Description |
|--------|-------|------------|-------------|
| POST | `/api/approvals/{id}/approve` | — | Approve a pending action |
| POST | `/api/approvals/{id}/reject` | `reason` | Reject with reason |
| POST | `/api/feedback/{id}` | `rating`, `override` | Submit RLHF feedback |

### Agent Management API Routes

| Method | Route | Parameters | Description |
|--------|-------|------------|-------------|
| GET | `/api/agents` | `bu` | List all agents (JSON) |
| POST | `/api/agents/register` | form data | Register a new agent |
| POST | `/api/agents/{id}/config` | form data | Update agent configuration |
| POST | `/api/agents/{id}/heartbeat` | JSON body | Agent sends metrics update |
| DELETE | `/api/agents/{id}` | — | Remove an agent |

### WebSocket

| Endpoint | Protocol | Description |
|----------|----------|-------------|
| `/ws` | WebSocket | Real-time event stream (heartbeat, approvals, alerts) |

---

## Tech Stack

- **Backend**: FastAPI + uvicorn
- **Frontend**: HTMX + Jinja2 templates + vanilla JS + WebSocket
- **Database**: SQLAlchemy ORM (SQLite dev / PostgreSQL production)
- **Styling**: Pure CSS (dark theme, no framework)
- **Auth**: Authlib (Google + Microsoft OAuth via OpenID Connect)
- **Sessions**: Starlette SessionMiddleware (configurable secret)
- **Real-time**: WebSocket with auto-reconnect and toast notifications
- **No build step**: Just `python app.py`
