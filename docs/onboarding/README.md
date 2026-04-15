# ACP Governance — Complete Onboarding Guide

## Architecture: License → BU → Process → Agent

```
License: ACP-ENT-ACME-a7f2d9c1
│  Tier: ENTERPRISE | Max Agents: Unlimited | BUs: 3
│
├── BU: lending
│   └── Process: credit-scoring
│       ├── Agent: credit-bot    → Strict preset (own config)
│       ├── Agent: fraud-detect  → Strict preset (own config)
│       └── Agent: kyc-check     → Strict preset (own config)
│
├── BU: wealth-management
│   └── Process: investment-advisory
│       ├── Agent: nivesh-advisor → Moderate preset (own config)
│       └── Agent: risk-gate     → Strict preset (own config)
│
└── BU: ops
    └── Process: doc-extraction
        └── Agent: ocr-agent     → Minimal preset (own config)
```

### Key rule: Each agent has its OWN governance config

The "Add Agent" form registers **ONE agent** with **ONE governance config**.
It does NOT inject config into all agents in a process.

**If a process has 4 agents, you register each one separately:**
```
Register agent: profile-analyzer  → Strict preset, TIER_1, $0.50 budget
Register agent: fund-scout        → Moderate preset, TIER_1, $1.00 budget
Register agent: risk-gate         → Strict preset, TIER_2, $0.50 budget
Register agent: advisor-judge     → Moderate preset, TIER_2, $1.00 budget
```

All 4 share `process_name="investment-advisory"` which links them together
in the dashboard, but each has independent governance settings.

**Why per-agent config matters:**
- `profile-analyzer` only reads data → TIER_1 (read-only), small budget
- `risk-gate` makes risk decisions → TIER_2 (supervised), strict bias threshold
- `advisor-judge` generates customer-facing output → needs compliance + explainability ON
- A read-only bot doesn't need the same controls as a trading agent

### How agents link to processes

```python
# Agent 1 — registers with process_name
agent1 = govern(graph1, "profile-analyzer",
    bu="wealth-management",
    process_name="investment-advisory",   # ← Links to process
    budget=0.50, tier="TIER_1",
    governance_config=GOVERNANCE_PRESETS["strict"])

# Agent 2 — SAME process_name, DIFFERENT governance
agent2 = govern(graph2, "risk-gate",
    bu="wealth-management",
    process_name="investment-advisory",   # ← Same process
    budget=0.50, tier="TIER_2",
    governance_config={
        "redteam": {"enable_pre_deploy": True},
        "fairness": {"bias_threshold": 0.05},
    })
```

The dashboard auto-creates the process record when the first agent
registers with that `process_name`. Subsequent agents with the same
process_name are grouped under it.

### How licensing limits apply

```
License (ceiling)
  └── Controls which BUs are allowed
       └── Controls max agent count across ALL BUs
            └── Controls which features/controls are available

Per-agent config (floor)
  └── Controls how strict THIS agent is governed
       └── Each agent can be stricter than the license requires
            └── But cannot exceed the license tier's features
```

| Level | What it controls | Example |
|-------|-----------------|---------|
| **License** | Max agents, BUs, available features | PRO: 50 agents, 3 BUs, all 32 active controls |
| **BU** | Groups agents by department | `wealth-management` has 5 agents |
| **Process** | Groups agents by workflow | `investment-advisory` has 4 agents |
| **Agent** | Individual governance (32 active controls) | `risk-gate`: TIER_2, $0.50, CVSS 5.0 |

**License can't be bypassed:**
- FREE license → agent can't enable red team (Q23) even if config says so
- PRO license → 51st agent registration is blocked
- Revoked license → all agents stop immediately

**Agent config can be stricter than license requires:**
- ENTERPRISE license allows TIER_3, but agent config sets TIER_1 → agent is read-only
- License allows $50 budget, but agent config sets $1 → agent capped at $1

### Workflow vs Individual agents

**Individual agent** — standalone, no sub-agents:
```python
agent = govern(graph, "credit-bot", bu="lending", process_name="credit-scoring")
```

**Workflow** — one parent agent with sub-agents:
```python
agent = govern(graph, "nivesh-advisor", bu="wealth-management",
    process_name="investment-advisory",
    governance_config=GOVERNANCE_PRESETS["moderate"])

# Sub-agents registered as part of the workflow:
# POST /api/agents/register with is_workflow=True, sub_agents=[...]
# Each sub-agent gets: name, tier, budget, role
# Sub-agents inherit the PARENT's governance config but can have
# their own tier and budget overrides
```

**When to use workflow vs individual:**
- **Workflow**: agents are tightly coupled, run in sequence/parallel within one invocation
- **Individual**: agents are independent, run separately, different schedules

---

## Complete Architecture

```
Developer                                    ACP Dashboard
─────────                                    ─────────────
1. Builds AI agent (LangGraph/CrewAI/etc.)
2. Opens dashboard → "Onboard Agent"
3. Fills 5-step wizard:
   - Organization (BU, process, risk, criticality)
   - Agent (code, name, framework, repo URL + git token)
   - Sub-agents (inherit parent, override tier/budget)
   - Governance (template or custom 32 active controls + budget)
   - Review & Submit
                                        4. Repo cloned (GitHub/GitLab/Azure DevOps/CodeCommit)
                                        5. ACP Scanner runs → framework + integration points
                                        6. AEGIS Vuln Scanner runs → CRITICAL/HIGH/MEDIUM/LOW
                                        7. PDF vulnerability report generated
                                        8. Status: PENDING_BU_REVIEW

BU Head                                      
─────────                                    
9. Reviews: scan report + vuln report + config
10. Downloads PDF for compliance
11. Approves with comments
                                        12. Status: PENDING_CIO_APPROVAL

CIO                                          
───                                          
13. Reviews: BU approval + all reports
14. Approves → agent auto-registered
                                        15. govern() code snippet generated
                                        16. Agent appears in Agent Repository
                                        17. Audit trail: SUBMITTED→SCANNED→VULN_SCANNED→
                                            BU_APPROVED→CIO_APPROVED→REGISTERED

Developer applies govern() → agent goes live → 32 active controls enforced
```

## How It All Works Together

```
Your Agent Code → acp-scan → acp-apply → govern() wraps agent → License validates → Dashboard monitors
```

---

## Step 1: Scan Your Existing Agent Code

You already have an AI agent (LangGraph, CrewAI, OpenAI, Azure AI, AWS Bedrock, etc.). ACP scans your code to find where to inject governance.

```bash
# Install the SDK
pip install acp-sdk

# Scan your project
acp-scan /path/to/your/agent/code -o report.json
```

**What the scanner does:**
- Parses all `.py` files using Python AST (no execution needed)
- Detects which AI framework you're using (LangGraph, CrewAI, Azure AI, etc.)
- Finds the exact line where your agent is compiled (`.compile()`, `.create_agent()`, etc.)
- Recommends governance settings based on your code complexity

**Example scan output:**
```
Frameworks detected: langgraph
Python files scanned: 42
Integration points found: 1
  → src/graph.py:185 — graph.compile() — add govern() after this line
Recommended config: max_iterations=21, budget=$3.0, tier=TIER_2
```

**Supported frameworks:**

| Framework | What scanner detects |
|-----------|---------------------|
| LangGraph | `StateGraph`, `.compile()`, `ToolNode` |
| CrewAI | `Agent`, `Crew`, `Task` |
| OpenAI Agents SDK | `agents.Agent`, tool definitions |
| Azure AI Foundry | `AIProjectClient`, `AgentsClient` |
| AWS Bedrock / Strands | `strands.Agent`, tool decorators |
| Databricks Mosaic AI | `mlflow.pyfunc`, model serving |
| Microsoft Copilot Studio | Topic definition JSON files |
| MCP Protocol | `mcp.Server`, `FastMCP`, `ClientSession` |
| A2A Protocol | `a2a.TaskServer`, `google.adk.a2a` |

---

## Step 2: Apply Governance to Your Code

```bash
# Preview changes (dry-run)
acp-apply report.json --bu wealth-management --budget 2.0 --tier TIER_2 --dry-run

# Apply changes
acp-apply report.json --bu wealth-management --budget 2.0 --tier TIER_2
```

**What acp-apply does:**

1. Reads the scan report
2. Inserts `from acp import govern` at the top of your file
3. Adds `govern()` call right after your agent's `.compile()` line
4. Creates a `.env.acp` file with recommended configuration

**Before (your code):**
```python
from langgraph.graph import StateGraph

builder = StateGraph(MyState)
builder.add_node("analyzer", analyze)
builder.add_node("scorer", score)
builder.add_edge("analyzer", "scorer")

graph = builder.compile(checkpointer=memory)   # ← Scanner finds this line
result = graph.invoke({"query": "..."})
```

**After (acp-apply modifies your code):**
```python
from langgraph.graph import StateGraph
from acp import govern                          # ← Added by acp-apply

builder = StateGraph(MyState)
builder.add_node("analyzer", analyze)
builder.add_node("scorer", score)
builder.add_edge("analyzer", "scorer")

graph = builder.compile(checkpointer=memory)
graph = govern(graph, "my-agent", bu="wealth-management", budget=2.0)  # ← Added by acp-apply
result = graph.invoke({"query": "..."})
```

**That's it.** One line added. All 32 active controls are now active.

---

## Step 3: Register Agent on Dashboard

### Option A: Automatic (via SDK)

When your governed agent runs for the first time, it **automatically registers** with the ACP Dashboard. The SDK's Reporter:
- Sends agent details to `POST /api/agents/register`
- Includes governance config (all 32 active control settings)
- Starts sending heartbeats every 30 seconds

Just set these environment variables:
```bash
export ACP_DASHBOARD_URL=http://20-219-134-205.nip.io:3000
export ACP_API_KEY=sk-sbi-acp-2026
export ACP_BU=wealth-management
export ACP_TIER=TIER_2
export ACP_BUDGET=2.0
```

### Option B: Manual (via Dashboard UI)

Go to `http://20-219-134-205.nip.io:3000` → Click **"+ Add Agent"**

**How to fill the registration form:**

#### Agent Identity
| Field | What to enter | Example |
|-------|---------------|---------|
| **Agent Name** | Short, descriptive name for your agent | `nivesh-advisor` |
| **Business Unit** | Your team/department | `wealth-management` |
| **Framework** | Which AI framework you're using | `LangGraph` |
| **Endpoint URL** | Where your agent is hosted (optional) | `http://20.116.221.81:8000` |

#### Governance Profile (Preset)
Choose a preset to auto-fill all controls, or select "Custom" to configure individually:

| Preset | Best For | What It Sets |
|--------|----------|-------------|
| **Strict** | Banking, insurance, healthcare | 15 iterations, $1 budget, TIER_2, red team ON, all 6 compliance frameworks, CVSS 5.0 |
| **Moderate** | General enterprise apps | 25 iterations, $5 budget, TIER_2, 3 compliance frameworks |
| **Minimal** | Dev/testing environments | 100 iterations, $50 budget, TIER_3 (autonomous), minimal compliance |

#### Safety Controls
| Field | What it means | When to change |
|-------|---------------|----------------|
| **Max Iterations (Q1)** | How many loops before kill switch fires | Increase for complex multi-step agents |
| **Token Budget (Q1)** | Max tokens per task before cutoff | Increase for long-context tasks |
| **Dead-Man Switch (Q1)** | Auto-escalate to human after N steps | Lower for critical agents |
| **Autonomy Tier (Q6)** | TIER_1=read-only, TIER_2=supervised, TIER_3=autonomous | TIER_1 for info-only bots, TIER_2 for most, TIER_3 for trusted agents |
| **Data Classification (Q8)** | PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED | CONFIDENTIAL for customer data |
| **Determinism Mode (Q9)** | RULES=fully deterministic, FLEXIBLE=creative | RULES for safety, FLEXIBLE for content |

#### Cost & Quality
| Field | What it means | When to change |
|-------|---------------|----------------|
| **Budget per Task (Q11)** | Max USD per agent invocation | $0.50 for simple, $5+ for complex |
| **Soft Limit % (Q11)** | Warn at this % of budget | 75-80% typical |
| **Hard Block % (Q11)** | Kill agent at this % of budget | 150-200% typical |
| **Budget Mode (Q11)** | approval_required / hard_limit / unlimited | approval_required for production |
| **Accuracy Target (Q22)** | Expected accuracy % | 85% for most, 95% for critical |
| **Latency Target (Q22)** | P95 response time in seconds | 5s for real-time, 30s for batch |

#### Compliance & Fairness
| Field | What it means | When to change |
|-------|---------------|----------------|
| **Bias Threshold (Q14)** | Max acceptable disparity across groups | 5% for regulated, 10% for general |
| **Drift Accuracy Drop (Q10)** | Retrain if accuracy drops by this % | 5% for critical, 10% for general |
| **Drift Check Interval (Q10)** | How often to check for drift (hours) | 24h for critical, 168h (weekly) for general |
| **Trace Retention (Q4)** | How long to keep audit trails (days) | 365 for regulated, 90 for general |
| **Compliance Frameworks (Q13)** | Which regulations to map against | Check all that apply to your jurisdiction |

#### Security & Red Team
| Field | What it means | When to change |
|-------|---------------|----------------|
| **Pre-deploy Red Team (Q23)** | Run adversarial attacks before deployment | ON for production agents |
| **CVSS Block Threshold (Q23)** | Block deploy if vulnerability score > this | 5.0 for strict, 7.0 for moderate |
| **Max Concurrent Agents (Q24)** | Max parallel agents in orchestration | 5-10 typical |
| **Deadlock Detection (Q24)** | Detect circular dependencies in multi-agent | ON for multi-agent workflows |

#### Human-in-the-Loop
| Field | What it means | When to change |
|-------|---------------|----------------|
| **Require Approval** | Human must approve write/delete actions | ON for production, OFF for dev |
| **Webhook URL** | Slack/Teams webhook for notifications | Your team's channel |
| **Approval Timeout** | Auto-approve after N hours if no response | 24h typical, 1h for urgent |

#### Advanced Security Controls (Q28-Q35)

These fields appear under the "Advanced Security Controls (Q28-Q35)" divider in Step 3:

| Field | Control | What it means | When to change |
|-------|---------|---------------|----------------|
| **Hallucination Threshold (Q28)** | Hallucination Guard | Grounding confidence (0.0-1.0). Output below this is flagged/blocked | 0.8 for banking, 0.7 for enterprise, 0.5 for dev |
| **Injection Sensitivity (Q29)** | Injection Firewall | Prompt injection detection sensitivity. Lower = more aggressive | 0.6 for banking, 0.7 for enterprise, 0.8 for dev |
| **Default Deny Tools (Q30)** | Tool Permission Matrix | If ON, agent can ONLY use explicitly allowed MCP tools | ON for regulated BUs, OFF for dev |
| **PII Mode (Q31)** | Memory Governance | How agent handles PII in memory: block/redact/allow | block for banking, redact for enterprise, allow for dev |
| **Retention Days (Q31)** | Memory Governance | Days before agent memory auto-expires (GDPR) | 90 for banking, 180 for enterprise, 365 for dev |
| **AI Watermark (Q32)** | AI Provenance | Embed EU AI Act Article 50 provenance markers in outputs | ON for all production agents |
| **Global Rate Limit (Q33)** | Semantic Rate Limiter | Max tool calls per 60-second window | 50 for banking, 100 for enterprise, 500 for dev |
| **Classification Level (Q34)** | Confidentiality Classifier | Default data classification for agent outputs | CONFIDENTIAL for banking, INTERNAL for enterprise, PUBLIC for dev |
| **Cross-BU Consent (Q35)** | Data Flow Control | Require consent for data to flow between business units | ON for regulated BUs, OFF for dev |

### Recommended Test Values (All 35 Controls Active)

Use these values to test the full governance stack with all controls activated:

#### Control Parameters
| Field | Value | Why |
|-------|-------|-----|
| Criticality | `CRITICAL` | Triggers strictest recommendations |
| Max Iterations | `15` | Q1 Loop Guard — tight limit |
| Token Budget | `50000` | Q1 token enforcement |
| Cost Budget ($) | `1.0` | Q11 Cost Gate — strict |
| Autonomy Tier | `TIER_2 (Supervised)` | Q6 — requires human approvals |
| Bias Threshold | `0.05` | Q14 Fairness — banking grade |
| Latency Target (ms) | `5000` | Q22 SLA monitoring |
| CVSS Block Threshold | `5.0` | Q23 Red Team — blocks MEDIUM+ |
| Pre-deploy Red Team | `ON` | Q23 — runs OWASP Top 10 tests |

#### Budget
| Field | Value |
|-------|-------|
| Total Budget ($) | `10` |
| Per Million Tokens ($) | `3` |
| Extension Limit ($) | `5` |
| Extendable? | `ON` |

#### Compliance Frameworks
Check **ALL 6**: EU AI Act, GDPR, OWASP LLM Top 10, RBI FREE-AI, NIST AI RMF, UK AI Framework

#### Advanced Security Controls (Q28-Q35)
| Field | Value | Control |
|-------|-------|---------|
| Hallucination Threshold | `0.8` | Q28 — strict grounding |
| Injection Sensitivity | `0.6` | Q29 — aggressive detection |
| Default Deny Tools | `ON` | Q30 — only allowed tools |
| PII Mode | `Block` | Q31 — no PII storage |
| Retention Days | `90` | Q31 — GDPR minimum |
| AI Watermark | `ON` | Q32 — EU AI Act Art. 50 |
| Global Rate Limit | `50` | Q33 — tight rate limit |
| Classification Level | `CONFIDENTIAL` | Q34 — need-to-know default |
| Cross-BU Consent | `ON` | Q35 — require consent |

---

## Step 4: How Governance Applies at Runtime

Once `govern()` wraps your agent, here's what happens on every invocation:

```
User sends query
    ↓
govern() intercepts
    ↓
Q1 Loop Guard — checks iteration count against limit
Q6 Autonomy — checks if user's role allows this action
Q8 Security — scans input for PII/credentials
Q2 Policy — checks business rules
Q29 Injection Firewall — scans for prompt injection
Q30 Tool Permissions — checks agent has access to tool
Q33 Rate Limiter — checks rate within window
Q35 Data Flow — checks cross-BU consent if needed
    ↓ (if all pass)
Your agent executes (LangGraph node runs)
    ↓
Q4 Tracing — logs prompt, response, tokens, cost
Q8 Security — scans output for data leaks
Q11 Cost — tracks spend against budget
Q7 Quality — records accuracy metrics
Q28 Hallucination Guard — checks output grounding
Q32 Provenance — tags output with AI origin metadata
Q34 Confidentiality — classifies output sensitivity
Q31 Memory Governance — checks retention/PII rules
    ↓
Q10 Drift — compares metrics to baseline (periodic)
Q13 Compliance — maps to regulatory frameworks
Q14 Fairness — checks for bias (periodic)
    ↓
Dashboard receives data via Reporter heartbeat
```

**If any control is violated:**
- `LoopViolation` → agent is immediately killed
- `BudgetExceeded` → agent paused, approval requested
- `AutonomyViolation` → action blocked, logged to audit
- `CredentialInjection` → input/output blocked
- `PolicyViolation` → tool call blocked with reason

---

## Step 5: Licensing

### How Licenses Work

```
Customer gets license key → SDK validates on startup → Daily heartbeat → Dashboard enforces limits
```

### License Tiers

| Feature | FREE | PRO | ENTERPRISE |
|---------|------|-----|------------|
| **Max Agents** | 5 | 50 | Unlimited |
| **Business Units** | 1 | 3 | Unlimited |
| **Controls Enabled** | 10 (basic) | 24 (all) | 24 (all) |
| **Red Team** | - | Yes | Yes |
| **Evolution Engine** | - | Yes | Yes |
| **MCP Gateway** | - | Yes | Yes |
| **On-Premise Deploy** | - | - | Yes |
| **White Label** | - | - | Yes |
| **Custom Adapters** | - | - | Yes |

### How to Get a License

**Contact:** kmsb80@gmail.com or visit https://acpgovernance.com

**Admin generates:**
```bash
curl -X POST https://license.acpgovernance.com/api/v1/licenses/generate \
  -H "Authorization: Bearer $ADMIN_KEY" \
  -d '{
    "customer": "ACME Corp",
    "tier": "PRO",
    "max_agents": 50,
    "contact_email": "admin@acme.com",
    "expiry_days": 365
  }'
```

### How to Use a License

```bash
# Set in environment
export ACP_LICENSE_KEY=eyJ2IjoxLCJuIjoiZm5IV2RqM...

# Or pass to govern()
agent = govern(agent, "my-agent", license_key="eyJ2IjoxLCJu...")
```

### License Security

- **RSA-4096 signed** — keys cannot be forged
- **AES-256-GCM encrypted** — payload cannot be read without server secret
- **HMAC-SHA512 integrity** — tampering detected instantly
- **Org fingerprint binding** — license locked to first machine (anti-sharing)
- **Daily revalidation** — license checked every 24 hours
- **3-day grace period** — works offline for 3 days, then degrades to FREE
- **Revocable** — admin can revoke remotely at any time

### What Happens Without a License

| Scenario | Behavior |
|----------|----------|
| No license key set | FREE tier: 5 agents, 10 controls |
| Invalid/expired key | Blocked with error message |
| Server unreachable (<3 days) | Uses cached license |
| Server unreachable (>3 days) | Degrades to FREE tier |
| License revoked | Blocked immediately on next validation |

---

## Complete Example: NiveshAI Integration

This is how NiveshAI (the investment advisory agent) was integrated:

**1. Scanner detected LangGraph:**
```
$ acp-scan /home/azureuser/NiveshAI/
Frameworks detected: langgraph
Integration point: src/agent/graph.py:185 — graph.compile()
```

**2. acp-apply injected governance:**
```python
graph = builder.compile(checkpointer=memory)
graph = govern(graph, "nivesh-advisor", bu="wealth-management", budget=5.0, tier="TIER_2")
```

**3. Environment configured:**
```bash
ACP_ENABLED=true
ACP_DASHBOARD_URL=http://20.219.134.205:3000
ACP_API_KEY=sk-sbi-acp-2026
ACP_BU=wealth-management
ACP_TIER=TIER_2
ACP_BUDGET=5.0
ACP_LICENSE_KEY=eyJ2IjoxLCJu...
```

**4. Agent automatically registered on dashboard:**
- Shows in "All Agents" with 7 registered agents
- 32 active controls active, heartbeat every 30s
- Audit log captures every query and response
- Compliance mapped to 6 frameworks

**5. License validated:**
- License ID: `ACP-ENT-SBI-939cc34f`
- Tier: ENTERPRISE
- Max agents: unlimited
- Org fingerprint bound to Azure VM

---

## Dashboard URLs

| Service | URL |
|---------|-----|
| ACP Dashboard | http://20-219-134-205.nip.io:3000 |
| ACP Public Site | https://acpgovernance.com |
| ACP Admin | https://admin.acpgovernance.com |
| License Server | https://license.acpgovernance.com |
| NiveshAI Frontend | https://niveshai.itcdirect.net |
