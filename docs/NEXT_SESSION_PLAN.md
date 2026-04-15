# Next Session: License → Dashboard E2E + Agent Auto-Population

## What Was Done (Previous Session)

| Area | What |
|------|------|
| **guard.py** | Wired ALL 32 active controls into pipeline. Added try/except safety around control loops |
| **config.py** | Changed 6 optional control defaults to False (safe defaults for govern()) |
| **app.py** | Removed ALL mock data (DemoData, AgentStore, ACP_SEED_DEMO, 20+ fallbacks). DB-only |
| **app.py** | Replaced mock LLM judge with real _call_llm_judge (Claude/Bedrock/Azure/Databricks) |
| **app.py** | Replaced in-memory _memory_store with DB-backed MemoryModel |
| **app.py** | Added startup validation — FATAL if DB unreachable, safe template defaults |
| **db.py** | PostgreSQL only — SQLite blocked, ACP_DATABASE_URL required |
| **db.py** | Added MemoryModel for persistent agent memories |
| **migration** | 002: control_status, compliance_scores, drift_snapshots, memories tables |
| **examples** | real_governed_agent.py — production agent with license + 32 active controls |
| **tests** | 124 pass, 4 pre-existing cost failures |

## Priority 1: License → Agent → Dashboard E2E Audit

Step-by-step audit and fix:

### 1. License Server → SDK Validation
- Verify `LicenseClient` connects to https://license.acpgovernance.com
- Validate enterprise license: `ACP-ENT-ABG-34c7eccc`
- Confirm tier=ENTERPRISE, max_agents=200, features=all
- Test offline grace period (7-day cache)

### 2. License → Agent Registration
- When an agent starts with `govern()`, it should:
  1. Validate license
  2. Check agent count against `max_agents`
  3. Register with dashboard automatically
  4. Start heartbeat thread
- Verify this flow works end-to-end

### 3. Agent Auto-Population in Dashboard
- Every governed agent should appear in the dashboard automatically
- Dashboard should show: name, BU, version, tier, risk, status (as in screenshot)
- Agents should register via `POST /api/agents/register` on startup
- Heartbeat should update metrics every 10s

### 4. Dashboard Data — All Tabs Working
From the screenshot, verify each section:
- **Metrics cards** — tool calls, cost, blocked, accuracy, sessions (WORKING ✓)
- **Compliance Status** — EU_AI_ACT, GDPR, OWASP_LLM scores (WORKING ✓)
- **Red Team Status** — passed/failed, attacks, vulns, CVSS (WORKING ✓)
- **Active Agents** — auto-populated with real agents (WORKING ✓)
- **35 Controls** — all controls showing status
- **Audit Log** — real audit entries from pre/post checks
- **Cost Center** — daily cost chart from real data
- **Drift Monitor** — drift snapshots from real data
- **Approvals** — real TIER_2 approval cards
- **Review Queue** — real evaluation reviews
- **Sessions** — grouped traces by session
- **Evaluations** — LLM-as-judge results
- **Memory** — DB-backed agent memories
- **Global Policies** — admin-defined rules
- **Processes** — business process definitions

### 5. Multi-Framework Agent Registration
Build real agents for each framework that auto-register:
- LangGraph agent with StateGraph + LangGraphAdapter
- Bedrock AgentCore agent
- Databricks agent
- Azure AI Foundry agent
- CrewAI agent

## Priority 2: LangGraph Supervisor with Real LLM

- Wire `real_governed_agent.py` to use actual StateGraph
- Connect to live Claude/Bedrock for real tool execution
- Use LangGraphAdapter for native integration

## Live URLs

| Service | URL |
|---------|-----|
| Dashboard | https://acpgovernance.com |
| License Admin | https://admin.acpgovernance.com |
| License API | https://license.acpgovernance.com |
| Azure Dashboard | http://51.132.225.91:3000 |
| GitHub | https://github.com/mahi80/ACP_governance_framework- |
