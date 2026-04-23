# ACP — AEGIS AI Governance Platform

**Enterprise AI governance for banking and regulated industries.**

32 active controls | 6 compliance frameworks | 9 framework adapters | One line of code

```python
from acp import govern
agent = govern(agent, "my-agent", bu="lending", budget=5.0)
# All 32 governance controls now active (Q1-Q35, 5 reserved slots)
```

---

## 🚀 Demo-Day Morning Startup (2026-04-24)

> **Tomorrow's demo quick-start.** Run these top-to-bottom. Stops when dashboard health returns 200.

### 1. Wake up vm-mirofish (if deallocated overnight)

```bash
# Start the VM (no-op if already running — takes ~30s from deallocated)
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish

# Optional capacity bump for heavy demo load (10+ concurrent viewers):
# az vm resize -g RG-ACP-DASHBOARD -n vm-mirofish --size Standard_B4ms

# Confirm it's up
az vm show -g RG-ACP-DASHBOARD -n vm-mirofish -d --query "{size:hardwareProfile.vmSize, power:powerState}" -o table
```

### 2. Confirm containers + dashboard are healthy

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts 'docker ps --filter name=acp-google --format "{{.Image}} | {{.Status}}"' \
  --query "value[0].message" -o tsv

# Then hit health externally
curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w "health=%{http_code}\n"
# Expect: acpgovernance/acp:scope-d-v49 | Up XXX (healthy)
#         health=200
```

**If `acp-google` is stopped or missing**, redeploy with the tag:

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript --scripts "bash -c '
  docker stop acp-google 2>/dev/null; docker rm acp-google 2>/dev/null;
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:scope-d-v49;
  docker network connect loan-origination-agents_loan-network acp-google;
  sleep 25;
  curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w \"health=%{http_code}\\n\"
'"
```

### 3. Pre-demo seed data (so pages aren't empty on stage)

Pull the API key from the VM env into a shell variable once, then run the three POSTs:

```bash
# Get API key into local env (one-shot)
export ACP_API_KEY=$(az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
  --command-id RunShellScript --scripts 'grep ACP_API_KEY /root/acp-google.env | cut -d= -f2 | tr -d " "' \
  --query "value[0].message" -o tsv | grep -oP '[a-f0-9]{64,}' | head -1)

# a) Seed an AI Policy (Rec 14)
curl -sk -X POST -H "X-API-Key: $ACP_API_KEY" -H "Content-Type: application/json" \
  https://dashboard.acpgovernance.com/api/ai-policy \
  -d '{
    "title": "ACME Bank — Board-Approved AI Policy",
    "version": "v1.0.0",
    "bu": "lending",
    "body_md": "Board-approved AI governance for lending decisions per RBI FREE-AI Committee Report (Aug 2025) Recommendation 14. Covers scope, risk appetite, operational safeguards, consumer protection, and liability framework.",
    "scope": {"products": ["personal_loan", "credit_card"], "regions": ["IN"]},
    "risk_appetite": {"max_autonomy_tier": "TIER_2", "human_in_loop_threshold": 0.7},
    "operational_safeguards": ["Q23 pre-deploy red team", "Q36 MCP Server Trust", "Q14 4/5ths-rule bias monitoring"],
    "consumer_protection": {"grievance_url": "/grievances", "right_to_explanation": true},
    "liability_framework": "Graded liability per FREE-AI Rec 8 with recurrence tracking"
  }' | python -m json.tool | head -10

# Approve it so it shows as board_approved on /ai-policy (replace <POLICY_ID> with the id from the create response)
# curl -sk -X POST -H "X-API-Key: $ACP_API_KEY" -H "Content-Type: application/json" \
#   https://dashboard.acpgovernance.com/api/ai-policy/<POLICY_ID>/approve \
#   -d '{"approved_by":"Shri Example Chairperson","approved_role":"board_chair","board_minutes_ref":"Board-Mins/2026-04/AGM-42","next_review_at":"2027-04-23T10:00:00"}'

# b) Seed a consumer grievance (Rec 18) — public endpoint, no API key needed
curl -sk -X POST -H "Content-Type: application/json" \
  https://dashboard.acpgovernance.com/api/grievances \
  -d '{
    "complainant_name": "Demo Customer",
    "complainant_email": "demo@example.com",
    "agent_id": "agent_lending_loan_processing_disbursement_3aacaf",
    "decision_id": "DEMO-DECISION-001",
    "category": "explanation",
    "body": "I was declined for a personal loan on 2026-04-22. Under the DPDP Act and RBI FREE-AI guidelines I am requesting a written explanation of how the AI system arrived at this decision."
  }' | python -m json.tool

# c) Seed a BCP drill (Rec 21)
curl -sk -X POST -H "X-API-Key: $ACP_API_KEY" -H "Content-Type: application/json" \
  https://dashboard.acpgovernance.com/api/bcp/drill/agent_lending_loan_processing_disbursement_3aacaf \
  -d '{"drill_type":"model_failure","triggered_by":"demo-prep@acme.example","trigger":"manual"}' | python -m json.tool | head -15

# d) Pre-warm the Vuln DB refresh (so you don't wait 50s mid-demo if someone clicks Refresh)
curl -sk -X POST -H "X-API-Key: $ACP_API_KEY" -H "Content-Type: application/json" \
  https://dashboard.acpgovernance.com/api/vuln/refresh -d '{}' --max-time 180 | python -m json.tool | head -20
# Expect: sources include "Curated Builtin", "OSV", "GitHub Advisory"; total_entries ~ 1859
```

### 4. Live dashboards to bookmark

- [/](https://dashboard.acpgovernance.com/) — Overview (32 controls, agent count, heartbeats)
- [/ai-policy](https://dashboard.acpgovernance.com/ai-policy) — Board-Approved AI Policy (Rec 14)
- [/grievances](https://dashboard.acpgovernance.com/grievances) — Consumer grievance register (Rec 18)
- [/bcp-drills](https://dashboard.acpgovernance.com/bcp-drills) — AI BCP drills (Rec 21)
- [/mcp-trust](https://dashboard.acpgovernance.com/mcp-trust) — MCP Server Trust (Q36, v45)
- [/vulnops](https://dashboard.acpgovernance.com/vulnops) — Vuln scanner + in-process refresh
- [/guide.html](https://dashboard.acpgovernance.com/guide.html) — Control reference (hard-refresh Ctrl+Shift+R if stale)

### 5. Rollback lever if v49 hiccups mid-demo

The `scope-d-v48` image is still cached on vm-mirofish. Swap in 25s:

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript --scripts "bash -c '
  docker stop acp-google && docker rm acp-google &&
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:scope-d-v48 &&
  docker network connect loan-origination-agents_loan-network acp-google
'"
```

v48 lacks the VulnOps in-dashboard refresh but has everything else (Q36 MCP Trust, full RBI FREE-AI gap-fill, board-approved AI policy).

---

## Quick Start

```bash
git clone https://github.com/mahi80/AgentControl.git
cd AgentControl/deploy/one-click
./setup.sh
```

Dashboard at `https://your-domain:3000` — 50 agents, 32 active controls, no license needed.

---

## What It Does

ACP wraps any AI agent with runtime governance. The SDK intercepts every tool call and enforces 32 active controls — budget limits, PII scanning, approval gates, bias detection, hallucination checks, and more.

**Supported frameworks:** LangGraph, CrewAI, Azure AI, AWS Bedrock, Databricks, MCP, A2A, OpenAI Agents, Copilot Studio

**Compliance:** EU AI Act, GDPR, RBI FREE-AI (77 sub-controls), OWASP LLM Top 10, NIST AI RMF, UK AI Framework

## Architecture

![ACP Architecture](docs/images/acp-complete-architecture.png)

```
  Your Code                          ACP SDK                              Dashboard
  ─────────                          ───────                              ─────────
                                                                     
  from acp import govern      ┌─ pre_check (before tool call) ──┐   
  agent = govern(agent, ...)  │  Q1  Loop Guard                 │   ┌─────────────────┐
       │                      │  Q6  Autonomy Gate               │   │ React 32 pages  │
       │                      │  Q8  Security Scanner            │   │ PostgreSQL      │
       ▼                      │  Q29 Injection Firewall          │   │ Redis           │
  agent.invoke(query)         │  Q30 Tool Permissions            │   └────────┬────────┘
       │                      │  Q33 Rate Limiter                │            │
       │                      │  Q35 Data Flow Control           │            │
       ▼                      └──────────────────────────────────┘            │
  Tool executes                                                              │
       │                      ┌─ post_check (after tool call) ──┐            │
       │                      │  Q11 Cost Budget                 │   ┌───────┴────────┐
       ▼                      │  Q4  Tracing → Langfuse          │   │ Langfuse       │
  Result returned             │  Q7  Quality Metrics             │   │ Prometheus     │
       │                      │  Q28 Hallucination Guard         │   │ Grafana        │
       │                      │  Q32 AI Provenance               │   │ Alertmanager   │
       ▼                      │  Q34 Confidentiality             │   └────────────────┘
  Response to user            │  Q31 Memory Governance           │
                              └──────────────────────────────────┘
```

See [architecture.md](docs/architecture.md) and [architecture-diagrams.md](docs/architecture-diagrams.md) for detailed diagrams.

### System topology (v18)

Higher-level view of the deployed dashboard container, the managed data services behind it, and what the customer agent sends inbound.

```mermaid
flowchart TB
    subgraph CUSTOMER["CUSTOMER AGENT — customer repo, any framework"]
        AGENT["LangGraph / CrewAI / MCP / A2A / Azure / Bedrock / Databricks / Copilot / OpenAI<br/><br/><b>acp-sdk.govern()</b> wraps the compiled graph<br/>32 runtime controls applied in-process<br/>outbound heartbeats every 10s (HTTPS)<br/>batch audit + trace flushes"]
    end

    subgraph DASHBOARD["ACP DASHBOARD CONTAINER — acpgovernance/acp:scope-d-v18"]
        subgraph FASTAPI["FastAPI · app.py"]
            ALEMBIC["Alembic migrations on boot<br/>(head = 022)"]
            SCHED["APScheduler<br/>6h canary rotation<br/><b>NEW in v18</b> (replaces host cron)"]
            SIGN["report_signer<br/>RSA-PSS-SHA512<br/><b>NEW in v18</b> (uses license-server key)"]
            REVIEW["_maybe_open_review()<br/>auto-populate Review Queue<br/><b>NEW in v18</b> (blocked / PII / bias / injection)"]
            NOTIFY["_send_notification()<br/>Slack · Teams · Telegram · SMTP<br/>(SMTP <b>NEW in v18</b>)"]
        end

        subgraph UI["React SPA · 33 pages"]
            PAGES["Overview · Agents · Controls · Audit · Traces · Cost · Drift<br/>Compliance · RedTeam · Evaluations<br/>Reports (signed + verify v18) · DPIA (full backend v18)<br/>Onboard · OnboardingApprovals · GovernanceMap<br/>Simulation3D (click-to-reprobe v18) · FrameworkConformance<br/>VulnOps · DLP · AIRegistry · ActivityLog<br/>Approvals (agent_id filter v18) · ReviewQueue<br/>Sessions · Memory · Policies · Notifications<br/>License · ClientView · RegisterOrganization"]
        end

        WS["WebSocket /ws — real-time<br/>control_toggled · sandbox_run_* · heartbeat · approval-needed"]
    end

    subgraph AZURE["Azure managed services"]
        PG[("<b>Azure PostgreSQL Flexible</b> · acp-postgres-db (B1ms)<br/><br/>audit_log · trace_spans · agents<br/>(+ canary_enabled, last_canary_at — v18)<br/>onboarding_requests · sandbox_test_runs · canary_runs<br/><b>report_log</b> (v18) · <b>dpia_reports</b> (v18)<br/>alembic_version = 022")]
        REDIS[("<b>Azure Cache for Redis</b> · acp-redis-cache (Basic C0)<br/><br/>heartbeat buffer · session tokens · rate-limit counters<br/><i>ephemeral — nothing persistent here</i>")]
    end

    AGENT -->|outbound HTTPS only<br/>no inbound from ACP| FASTAPI
    FASTAPI <-->|sslmode=require| PG
    FASTAPI <-->|TLS rediss://:6380| REDIS
    FASTAPI --> UI
    FASTAPI --> WS
    UI -.subscribes.-> WS

    classDef newv18 fill:#ede9fe,stroke:#6366f1,stroke-width:2px
    class SCHED,SIGN,REVIEW newv18
```

### Onboarding flow (after CIO approval)

```mermaid
flowchart LR
    A["CIO approves<br/>onboarding"]
    B["1. AEGIS scans<br/>customer repo<br/>(acp-sdk/scanners/<br/>acp_scanner.py +<br/>scan_terraform.py)"]
    C["2. acp_apply.py<br/>injects govern()<br/>at integration points"]
    D["3. Opens branch<br/>acp/govern-{code}<br/>on customer GitHub<br/>— customer merges<br/>when ready"]
    E["4. sandbox_runner<br/>fires 30 probes (Q1…Q35)<br/>against live agent's<br/>audit_log"]
    F["5. Results on<br/>Integration Tests tab;<br/>click-to-reprobe<br/>per sub-agent (v18)"]

    A --> B --> C --> D --> E --> F
```

---

## The 35 Controls

| # | Control | What It Does | Category |
|---|---------|-------------|----------|
| Q1 | Loop Prevention | Iteration caps, circuit breakers, dead-man switch | Safety |
| Q2 | Policy Engine | Business rules enforced in code | Safety |
| Q3 | Version Control | Prompt registry, shadow deploy, rollback | Operations |
| Q4 | Tracing | Full trace capture, deterministic replay | Observability |
| Q5 | Saga Pattern | Partial failure handling, compensating transactions | Reliability |
| Q6 | Autonomy Tiers | Read-only / Supervised / Autonomous | Access Control |
| Q7 | Decision Quality | Business-impact scoring, override rate tracking | Metrics |
| Q8 | Data Security | Zero credential injection, PII detection, BU isolation | Security |
| Q9 | Determinism | Rules for safety decisions, LLM for analytics | Safety |
| Q10 | Drift Detection | Baseline comparison, retraining triggers | Monitoring |
| Q11 | Cost Optimization | Per-agent budgets, 3-tier enforcement, model routing | Finance |
| Q12 | Human Feedback | RLHF data capture, active learning | Learning |
| Q13 | Compliance | 6 regulatory frameworks with gap analysis | Legal |
| Q14 | Bias Detection | Fairness metrics across protected attributes | Ethics |
| Q15 | Explainability | CoT logging, decision rationale, disclosure | Transparency |
| Q16 | Dependency Mgmt | Circuit breakers for upstream services | Reliability |
| Q17 | A/B Testing | Variant assignment, outcome recording | Optimization |
| Q18 | Multi-Tenancy | Business unit isolation, data access control | Isolation |
| Q19 | User Consent | Granular permissions, GDPR-compliant | Privacy |
| Q20 | Agent Auth | Cryptographic identity, intent signing | Security |
| Q21 | Disaster Recovery | State checkpoints, failover | Reliability |
| Q22 | SLA Monitoring | Latency tracking, availability metrics | Operations |
| Q23 | Red Teaming | OWASP LLM Top 10 adversarial testing | Security |
| Q24 | Orchestration | Multi-agent deadlock detection | Coordination |
| Q25 | PII/DLP Scanner | Aadhaar, PAN, credit card, SSN detection | Privacy |
| Q26 | Data Residency | Cross-border data flow blocking | Compliance |
| Q27 | Incident Escalation | P1-P4 severity, SLA timers, auto-escalation | Operations |
| Q28 | Hallucination Guard | Fabricated facts detection, grounding scores | Safety |
| Q29 | Injection Firewall | Semantic prompt injection detection (MCP/A2A) | Security |
| Q30 | Tool Permissions | Per-agent MCP tool allowlist/blocklist | Access Control |
| Q31 | Memory Governance | GDPR Article 17, retention, PII mode, BU isolation | Privacy |
| Q32 | AI Provenance | EU AI Act Article 50 watermark, chain of custody | Transparency |
| Q33 | Rate Limiter | Per-tool/per-agent rate limits, burst detection | Operations |
| Q34 | Confidentiality | AUTO classify PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED | Security |
| Q35 | Data Flow Control | Cross-agent A2A lineage, taint tracking, consent | Compliance |

---

## Dashboard (32 Pages)

| Section | Pages |
|---------|-------|
| **Overview** | Home dashboard with agent stats, cost, tool calls |
| **Agent Management** | All Agents (lifecycle control), Processes (workflow view) |
| **Governance** | Approvals (human-in-the-loop), Review Queue |
| **Onboarding** | 4-step wizard, Onboarding Approvals (BU → CIO) |
| **Monitoring** | 35 Controls, Audit Log, Traces, Cost Center, Drift Monitor, Compliance, Red Team, Activity Log |
| **Security** | DLP/PII Scanner, Incidents, AI Registry, VulnOps |
| **Regulatory** | Reports (Word export, 6 frameworks), DPIA (GDPR Article 35) |
| **Analytics** | Sessions, Evaluations, Memory |
| **Admin** | Organization, Global Policies, Notifications, License, Client View |

---

## Onboarding Flow — Full End-to-End

Complete agent lifecycle from first click to live runtime governance.

### Stage 1 — Onboarding (Dashboard UI)

User opens `/onboard` and completes the 4-step wizard.

| Step | What | API call |
|---|---|---|
| **1. Organization** | BU → Process → Sub-Process → Risk Level | `GET /api/enterprise/config` |
| **2. Agent Details** | Git token → repo → branch → subdirectory | `GET /api/git/repos`, `POST /api/onboarding/detect-framework` |
| **3. Governance** | Criticality + 30+ control params + checkbox grid to enable/disable specific controls | *(client-side until submit)* |
| **4. Review** | Confirm all fields → submit | `POST /api/onboarding` |

Live feedback during Step 3:
- Risk Score gauge updates as sliders change
- Monthly cost estimator recalculates
- Inline pipeline preview animates with new config
- "Preview Governance" button opens `/simulation` with current config

On submit:
- Creates `OnboardingRequest` row with status `pending`
- Triggers AEGIS vulnerability scanner on the repo (async, 30-60 sec)
- Triggers ACP integration-point scanner (framework auto-detect + sentinel fallback)
- Returns `{ request_id, status: "pending" }`

#### Framework auto-detection vs `# acp:inject` sentinel

The ACP scanner pattern-matches on known compile-point shapes. Auto-detected frameworks:

| Framework | Pattern |
|---|---|
| LangGraph | `.compile()` on var named graph/builder/workflow/chain/supervisor/app |
| CrewAI | `Crew(...)` instantiation |
| OpenAI Agents | `Agent(...)` / `Runner(...)` |
| FastMCP / MCP | `FastMCP(...)` / `MCPServer(...)` |
| Azure AI Foundry | `create_agent(...)` on `AIProjectClient` |
| AWS Bedrock (Strands) | `Agent(...)` |
| Databricks | classes inheriting `ChatAgent` / `ResponsesAgent` |
| Copilot Studio | classes inheriting `ActivityHandler` |
| Google A2A | `A2AClient` / `A2AServer` / `InMemoryRunner` |
| EvoAgentX | workflow graph build |

**If your framework isn't in the table** (custom orchestrator, in-house DSL, exotic pattern), add a `# acp:inject` comment one line above the assignment you want governance wrapped around:

```python
# acp:inject
supervisor = MyCustomOrchestrator.from_spec(tools=tools, policy="react")
```

The scanner treats the next `Assign` / `AnnAssign` node as an integration point (`framework=custom, method=sentinel`). Additive to framework detection — a LangGraph repo with a sentinel gets both the auto-detected `.compile()` point AND the sentinel-declared one.

Rules:
- Case-insensitive (`# ACP:inject` works)
- Comment must be on its own line
- Trailing text after the keyword is ignored
- Works at module level or inside functions/methods
- Multiple sentinels per file = multiple integration points

### Stage 2 — Approval Workflow

| Role | Page | Action | API call |
|---|---|---|---|
| **BU Head** | `/onboarding` | Reviews AEGIS scan + governance config → Approve | `POST /api/onboarding/{id}/bu-approve` |
| **CIO** | `/onboarding` | Final sign-off (required for HIGH/CRITICAL risk) | `POST /api/onboarding/{id}/cio-approve` |

#### Scan-quality guardrail

Before any human approval, the Approvals detail view renders every
`scan_warnings` entry from the scanner in a prominent Alert banner.
If `NO_INTEGRATION_POINTS` is present (scanner found neither a
recognized framework pattern nor a `# acp:inject` sentinel), **both
approve buttons are disabled** with a tooltip explaining the fix.
Prevents pushing an empty govern() branch that would leave the agent
ungoverned in production.

To unblock: dev adds a `# acp:inject` comment (see Stage 1 above) and
re-submits the onboarding. Other warnings (FRAMEWORK_NOT_DETECTED,
UNKNOWN_FRAMEWORK, NO_EDGES, FALSE_POSITIVE) render in the banner as
informational — they don't block approval.

On CIO approval, backend inserts an `AgentModel` row:
```sql
INSERT INTO agents (
  id, agent_code, name, bu, framework,
  max_iterations, cost_budget, autonomy_tier,
  governance_config_json,     -- full 30+ control config
  status                      -- 'idle' until first heartbeat
) VALUES (...);
```

Agent is now registered and ready to receive heartbeats.

### Stage 3 — Agent Runtime (On client's machine)

After CIO approval, ACP Apply has already pushed a branch
`acp/govern-<agent-code>` to the customer's repo with govern()
injected at every integration point, the full approved governance
config baked into each call, and a pip-installable acp-sdk entry in
`requirements.txt`. The dev just pulls and runs:

```bash
git pull origin acp/govern-len-loa-01
pip install -r requirements.txt        # includes acp-sdk @ git+https://github.com/mahi80/rbi.git#subdirectory=acp-sdk
```

Set environment variables:
```bash
export ACP_DASHBOARD_URL=https://dashboard.yourcompany.com
export ACP_API_KEY=<api_key>
export ACP_AGENT_CODE=LEN-LOA-01             # must match onboarding agent_code
export ACP_AGENT_NAME=lending-loan-processing-disbursement   # optional, uses onboarding name
export ACP_BU=Lending
export ACP_BUDGET=5.0                        # optional, uses onboarding budget
# Plus your own LLM provider keys (ANTHROPIC_API_KEY / OPENAI_API_KEY / Azure / etc.)
```

Run the agent — the injected `govern(..., governance_config={...})`
call wraps it automatically:

```bash
python my_agent.py
```

Air-gapped / private PyPI mirror? Override the SDK install spec at
apply time with `ACP_SDK_INSTALL_SPEC=acp-sdk==0.2.0` (or any pip
spec) — the scanner writes that into `requirements.txt` instead of
the default git URL.

On first invocation, the SDK:
1. Reads env vars + merges them with the baked-in `governance_config`
2. Creates `ACPGuard` with all 30 toggleable + 2 always-on controls
3. Calls `POST /api/agents/register` — idempotent, attaches to the
   pre-created row if agent_code already exists from onboarding
4. Calls `GET /api/agents/{id}/governance-config` to pick up any
   wizard changes since the branch was pushed
5. Spawns background heartbeat thread (every 10s)
6. Wraps every tool call with pre/post checks
7. Emits structured logs with `extra={"event", "acp_control_q", ...}`
   so Splunk/Datadog/Loki can query by Q-number without regex

### Stage 4 — Runtime Governance

Every 10 seconds (heartbeat):
```
POST /api/agents/{id}/heartbeat  →  Redis buffer  →  PostgreSQL (via 30s flush)
                                                  →  WebSocket broadcast  →  Mascot reacts
```

Every tool call (before execution):
```
guard.pre_tool_call(args)
  Q1  Loop Guard       → iterations <= max?
  Q8  Data Security    → scan args for PII
  Q29 Injection        → detect prompt injection
  Q30 Permissions      → tool in allowlist?
  ... 30 controls in priority order (CRITICAL first)
```

Tool executes, then:
```
guard.post_tool_call(cost, tokens, success)
  Q11 Cost             → soft limit 80% / approval 100% / hard block 200%
  Q4  Tracing          → record span to Langfuse
  Q14 Fairness         → track by demographic group
  Q28 Hallucination    → grounding check vs source docs
```

Live dashboard updates:
- `/agents` — status, cost, iterations tick up in real-time
- `/governance-map` — live pipeline stage of each agent
- `/audit` — every tool call logged as ALLOWED / BLOCKED
- `/traces` — full span with tokens + cost breakdown
- `/cost` — BU cost totals
- Mascot (bottom-right) — changes color on alerts/blocks, click navigates to the violating agent

### Smoke test

Run the demo script to verify the full pipeline end-to-end:
```bash
python scripts/demo_agent.py
```

The script registers a mock credit-card-underwriting agent, executes 7 pipeline stages with heartbeats every 3s, and intentionally crosses budget to trigger the mascot. Zero dependencies — pure HTTP.

---

## Live Deployments

| Service | URL |
|---------|-----|
| **ACP Dashboard** | https://dashboard.acpgovernance.com |
| **Grafana** | https://monitor.acpgovernance.com |
| **Langfuse** | https://langfuse.acpgovernance.com |
| **Prometheus** | https://monitor.acpgovernance.com/prometheus/ |
| **Alertmanager** | https://monitor.acpgovernance.com/alertmanager/ |
| **License Server** | https://license.acpgovernance.com |
| **NiveshAI Demo** | https://niveshai.itcdirect.net |

### Infrastructure

| Component | Type | Location |
|-----------|------|----------|
| **PostgreSQL** | Azure Flexible Server (Standard_B1ms, 32GB, auto-backup) | CentralIndia |
| **Redis** | Docker (Redis 7) | CentralIndia VM |
| **Dashboard VM** | Azure Standard_B4ms (4 vCPU, 16GB) | CentralIndia |
| **Monitoring VM** | Azure Standard_B2s (2 vCPU, 4GB) | East US |
| **License Server** | AWS EC2 t2.micro | US East |
| **SSL** | Let's Encrypt (certbot, auto-renew) | All domains |

### Restart after VM auto-shutdown (ops)

`vm-mirofish` auto-shuts down at 9pm IST daily (test-mode cost savings). To bring everything back up:

```bash
# 1. Wake the VM
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish

# 2. SSH in
ssh azureuser@20.219.134.205

# 3. Dashboard (acp-google) auto-restarts via Docker `unless-stopped`.
#    If unhealthy, recreate on the acp-net user-defined network:
docker ps --filter name=acp-google

# 4. Start the loan-agent stack (no restart policy — must start manually)
cd ~/loan-agent/Loan-origination-Agents && docker compose up -d

# 5. Verify
curl -I https://dashboard.acpgovernance.com   # expect 200/307
curl -I https://loan.acpgovernance.com        # expect 200
```

To make the loan stack auto-recover on reboot, add `restart: unless-stopped` to each service in `~/loan-agent/Loan-origination-Agents/docker-compose.yml`.

### Pre-flight deploy check

Before bringing the dashboard up in a **new environment**, run:

```bash
python scripts/deploy_check.py                           # from repo root
# or inside the running dashboard container:
docker cp scripts/deploy_check.py <container>:/tmp/
docker exec -w /app <container> python /tmp/deploy_check.py
```

What it verifies:

| Check | Catches |
|---|---|
| python version ≥ 3.12 | host drift |
| required packages | missing SQLAlchemy / alembic / psycopg2 / docker / redis |
| alembic chain intact | **duplicate revision IDs** (bit us once with `005_placeholder`) and branches |
| PostgreSQL reachable | bad `ACP_DATABASE_URL`, firewall, down DB |
| `alembic_version` populated | schema seeded by `create_all` but never stamped — v9 crash-looped on this |
| Redis reachable | bad `ACP_REDIS_URL`, down container |
| Docker daemon reachable | `docker.sock` missing — blocks `SANDBOX_MODE=docker` |
| Terraform CLI | IaC scanner dependency (WARN if missing) |

Flags: `--strict` (WARN fails exit), `--json` (machine-readable), `--no-db` (skip PG/Redis when credentials aren't available locally).

---

## Deployment Options

### Docker Compose (Recommended)
```bash
cd deploy/one-click && ./setup.sh
```

### Terraform (Azure)
```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply
```

### Terraform (AWS)
```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply
```

### Helm (Kubernetes)
```bash
helm install acp infra/helm/acp-dashboard -f infra/helm/values/values-azure.yaml
```

See [Enterprise Installation Guide](docs/enterprise-deployment/01-installation.md) for full details including SSL, SSO/SAML, monitoring, and sizing.

---

## SDK Integration

```bash
pip install acp-sdk
acp-scan /path/to/your/agent -o report.json
acp-apply report.json --bu lending --budget 5.0 --tier TIER_2
```

Auto-detects 9 frameworks and injects `govern()` at the right location:

| Framework | Detected Pattern |
|-----------|-----------------|
| LangGraph | `.compile()`, `create_react_agent`, `create_supervisor` |
| CrewAI | `Crew`, `.kickoff()` |
| Azure AI | `AgentsClient`, `.create_agent()` |
| AWS Bedrock | `strands.Agent`, `.run()` |
| Databricks | `mlflow.sklearn.load_model()`, `.save_model()` |
| MCP | `FastMCP`, `ClientSession`, `.call_tool()` |
| A2A | `A2AClient`, `.send_task()` |
| OpenAI Agents | `agents.Agent` |
| Copilot Studio | Topic JSON definitions |

---

## Project Structure

```
├── acp-sdk/              # Python SDK (32 active controls, scanner, apply)
├── acp-dashboard/        # FastAPI backend + React 19 frontend (32 pages)
├── acp-license-server/   # License generation (RSA-4096 + AES-256-GCM)
├── clients/niveshai/     # Sample app (LangGraph + Ollama)
├── deploy/
│   ├── one-click/        # Docker Compose + setup.sh
│   ├── terraform/        # Azure + AWS
│   └── monitoring/       # Prometheus + Grafana + Langfuse
├── infra/
│   ├── helm/             # Kubernetes charts
│   ├── docker-compose/   # Full stack config
│   └── air-gapped/       # Offline deployment bundle
└── docs/
    └── enterprise-deployment/  # Installation, config, SSO, operations
```

---

## License

**Embedded PRO** (default): 50 agents, 32 active controls, works offline — no key needed.

**Enterprise**: Unlimited agents. Contact msb80@gmail.com.

---

## Roadmap

### Completed
- [x] 32 active controls integrated into SDK runtime (Q1-Q35)
- [x] All 9 framework adapters with scanner auto-detection
- [x] Multi-line function call handling in govern() injection
- [x] Fernet encryption, RBAC middleware, rate limiting
- [x] RBI report with 9 sections (inventory, 77 checklist, vulns, complaints, DLP, performance, controls, incidents)
- [x] Customer complaints API (webhook + manual, RBI Rec 18)
- [x] BU/Process/Agent scoping in report generation
- [x] Embedded PRO license (50 agents, offline)
- [x] One-click deployment (Docker Compose + setup.sh)
- [x] Azure managed PostgreSQL (auto-backup)
- [x] Monitoring stack (Prometheus, Grafana, Langfuse, Alertmanager)
- [x] SSL via certbot (auto-renew)
- [x] Enterprise installation guide (Terraform, Docker, Helm, SSO)
- [x] NiveshAI sample app with Ollama (qwen2.5:1.5b)
- [x] Docker build verified end-to-end
- [x] License E2E tested (generate → validate → heartbeat → revoke)

### In Progress
- [ ] Complaints dashboard page (frontend)
- [ ] Helm umbrella chart
- [ ] SDK binary obfuscation (Nuitka + integrity manifest)

### Planned
- [ ] CI/CD pipeline (GitHub Actions)
- [ ] Q28-Q35 dedicated dashboard pages
- [ ] DPIA export to PDF
- [ ] Quarterly comparison in reports
- [ ] Agent memory viewer (Q31)
- [ ] Data flow graph visualization (Q35)
- [ ] Multi-tenant K8s deployment
- [ ] Load testing (k6)

---

## Blocked / Deferred

### Waiting on customer-provided agents

Real canary runs for the 8 non-LangGraph frameworks skip gracefully today
and auto-flip to live once a customer registers an agent on that framework
and the corresponding `{FRAMEWORK}_CANARY_TARGET_URL` env var is set.

| Framework | Status | Unblocks when |
|---|---|---|
| CrewAI | skip-only | Customer runs a CrewAI agent, sets `CREWAI_CANARY_TARGET_URL` |
| Copilot | skip-only | Customer runs a Copilot agent, sets `COPILOT_CANARY_TARGET_URL` |
| Databricks (incl. Mosaic AI) | skip-only | Customer runs a Databricks agent, sets `DATABRICKS_CANARY_TARGET_URL` |
| Azure Agent | skip-only | Customer runs an Azure Agent, sets `AZURE_CANARY_TARGET_URL` |
| Bedrock | skip-only | Customer runs a Bedrock agent, sets `BEDROCK_CANARY_TARGET_URL` |
| MCP | skip-only | Customer runs an MCP server, sets `MCP_CANARY_TARGET_URL` |
| A2A | skip-only | Customer runs an A2A agent, sets `A2A_CANARY_TARGET_URL` |
| OpenAI | skip-only | Customer runs an OpenAI agent, sets `OPENAI_CANARY_TARGET_URL` |

No code change needed when an agent arrives — set the env var in
`/root/acp-google.env` on vm-mirofish and restart the `acp-google`
container.

### Deferred infra-dependent work

- **Semantic-embedding policy classification** — the `PolicyLLM` regex path
  in `acp-sdk/acp/controls/policy_llm.py` matches on substrings; intent-level
  matching needs a vector DB. Path forward: enable the `pgvector` extension
  on `acp-postgres-db` (Azure Flexible PG has 32 GB headroom) and add an
  `embedding_classify()` method alongside the current regex. Effort ~1-2
  days once pgvector is live.

---

## Scalability Roadmap

Current setup (PostgreSQL B1ms + single dashboard VM) handles **~1,000 agents**.
Each agent heartbeats every 10s + emits audit/trace events per tool call.

### Option A — Redis write buffer **[IMPLEMENTED on `feat/redis-heartbeat-buffer` branch]**
- Redis container buffers heartbeats (30s flush window)
- Reduces DB writes ~3x per agent
- Enable with `ACP_ENABLE_HEARTBEAT_BUFFER=true`
- **Capacity: ~3,000 agents**

### Option B — TimescaleDB for audit/traces **[TODO]**
- [ ] Install TimescaleDB extension on PostgreSQL
- [ ] Convert `audit_log` and `trace_spans` to hypertables (partition by day)
- [ ] Add retention policy (drop audit > 90 days, traces > 30 days)
- [ ] Upgrade DB SKU to `Standard_D2ds_v5` (+$120/mo, 8 vCPU)
- [ ] Add PostgreSQL read replica for dashboard queries
- **Capacity: ~8,000 agents**
- **Effort: 3 days**

### Option C — Event-driven architecture **[TODO]**
- [ ] Kafka / Azure Event Hubs between agents and dashboard
- [ ] ClickHouse for audit/traces (analytical workload)
- [ ] Cassandra or DynamoDB for heartbeats (write-optimized)
- [ ] PostgreSQL stays for control plane only (agents, approvals, licenses)
- [ ] Horizontal scaling: 3+ dashboard replicas behind load balancer
- [ ] Redis Cluster for session + rate limiting
- **Capacity: 100,000+ agents**
- **Effort: 2 weeks**
- **Cost: +$800/mo**

### Other scalability TODOs
- [ ] Batch-insert syntax for `/api/audit/batch` (single INSERT ... VALUES(...), (...))
- [ ] Connection pooling tuning (currently 20 base + 10 overflow)
- [ ] gRPC between SDK and dashboard (vs HTTP) for lower latency
- [ ] Compress heartbeat payloads (gzip)
- [ ] Move WebSocket to dedicated service (currently same process as API)

---

## Support

Enterprise licenses and deployment: msb80@gmail.com

Built by Mahendra Bhandari | [acpgovernance.com](https://acpgovernance.com)
