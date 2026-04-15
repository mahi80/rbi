# Testing ACP — Complete Guide

Five ways to test ACP, from simplest to live cloud.

---

## 1. Run the Test Suite (30 seconds)

```bash
cd acp-platform/acp-sdk
pip install -e ".[dev]"
python -m pytest tests/ -v        # 128 SDK tests
cd ../acp-evolve
python -m pytest tests/ -v        # 13 evolution tests
# Total: 141 tests passing
```

---

## 2. Run the Interactive Demo (2 minutes)

```bash
cd acp-platform
python examples/demo_procurement_agent.py
```

Shows all 32 active controls + memory + evolution in action. No API keys needed.

---

## 3. Run the Dashboard (5 minutes)

```bash
cd acp-dashboard
pip install -r requirements.txt
python app.py
# Open http://localhost:3000
```

Shows: agents, approvals, review queue, cost, drift, compliance, red team. All interactive.

---

## 4. Run Framework Demos (10 minutes)

Each framework has a complete end-to-end demo:

```bash
python examples/langgraph/02_complete_e2e_demo.py
python examples/crewai/02_complete_e2e_demo.py
python examples/azure_foundry/02_complete_e2e_demo.py
python examples/bedrock_agentcore/02_complete_e2e_demo.py
python examples/copilot_studio/02_complete_e2e_demo.py
python examples/autogen/02_complete_e2e_demo.py
python examples/databricks/04_complete_e2e_demo.py
```

Plus specialty demos:

```bash
python examples/swarm/01_200_agent_swarm.py                          # 200-agent swarm
python examples/self_evolving/01_self_evolving_agent.py               # Self-evolution lifecycle
python examples/rlhf_loop/01_full_rlhf_demo.py                       # RLHF feedback loop
python examples/mcp_gateway/01_full_mcp_demo.py                      # MCP gateway governance
python examples/dspy_optimization/01_full_dspy_demo.py                # DSPy prompt optimization
python examples/orchestrator_planner/01_planner_orchestrator_workers.py  # Planner + workers
python acp-demo/agent/procurement_agent.py                            # Reference procurement agent
```

All run locally with zero API keys. Total: 22 demos, 565 OKs, 0 errors.

---

## 5. Live Cloud Tests (Real APIs, Real Money)

### AWS Bedrock + Cost Explorer ($0.02)

```bash
# Needs: aws configure with valid credentials
python examples/finops_agent_aws/test_live_aws.py
```

**Tested April 4, 2026:**
- Claude Haiku responded in 2.3s (59 tokens, $0.000057)
- Real Cost Explorer: $1,963.41 for the account
- Top services: Tax $732, Support $328, SageMaker $192, EC2 $119
- Viewer create_budget: BLOCKED (Q6 autonomy)
- AWS key in query: BLOCKED (Q8 security)

### Databricks Notebook ($0.00)

```bash
# Paste examples/databricks/06_databricks_notebook_cells.py into Databricks notebook
# Works on Express/Premium with serverless compute
```

**Tested April 4, 2026** on workspace `dbc-2458b442-52fa`:
- ACP SDK loaded inline (zero pip install)
- Viewer read: ALLOWED
- Viewer write: BLOCKED (Q6 TIER_1)
- Analyst budget $5K: ALLOWED
- Analyst budget $15K: BLOCKED (Q2 policy)
- Admin delete budget: BLOCKED (Q2 — too dangerous for AI)
- All 5 governance tests passed

### Microsoft Agent Framework 1.0 + GPT-4.1 ($0.003)

```bash
# Needs: Azure OpenAI with GPT-4.1 deployed
python examples/ms_agent_framework/01_live_azure_test.py
```

**Tested April 4, 2026** on Azure OpenAI `itc-ai-agent-openai-dev`:
- GPT-4.1 responded in 4.7s via FoundryChatClient
- ACP cost tracked: $0.003
- Viewer delete: BLOCKED
- Credential injection: BLOCKED

### Copilot-Style Agent + GPT-4.1 ($0.049)

```bash
# Needs: Azure OpenAI with GPT-4.1 deployed
python examples/ms_agent_framework/02_copilot_style_agent.py
```

**Tested April 4, 2026** on Azure OpenAI:
- Turn 1: Supplier query — 4.1s, 355 tokens, $0.01
- Turn 2: Follow-up with context — 2.5s, 527 tokens, $0.016
- Turn 3: Create PO action — 2.8s, 756 tokens, $0.023
- Multi-turn context maintained across all turns
- Viewer blocked, credit limit enforced, CPCB required, credential injection caught
- Copilot Studio artifacts generated (topic, DLP, approval flow, environment)

### Universal Agent (Any Platform)

```bash
# Auto-detects platform from environment variables
python examples/finops_agent_aws/agent_universal.py

# Switch platform by changing env var:
# DATABRICKS_HOST=...           → Databricks
# AWS_REGION=...                → Bedrock
# AZURE_AI_FOUNDRY_ENDPOINT=... → Azure Foundry
# COPILOT_STUDIO_BOT_ID=...    → Copilot Studio
# ANTHROPIC_API_KEY=...         → Claude direct
# OPENAI_API_KEY=...            → OpenAI
# Nothing set                   → Mock (for testing)
```

---

## Live Services Running

| Service | URL | What |
|---------|-----|------|
| License Server | `https://license.acpgovernance.com/health` | RSA-4096 encrypted license API |
| Admin Dashboard | `https://admin.acpgovernance.com` | Customer management (Google OAuth) |

---

## Summary: What Was Tested Live

| Platform | Model | Cost | Status |
|----------|-------|------|--------|
| AWS Bedrock | Claude Haiku | $0.02 | All governance passed |
| Databricks | Serverless | $0.00 | All governance passed |
| MS Agent Framework 1.0 | GPT-4.1 | $0.003 | All governance passed |
| Copilot-style agent | GPT-4.1 | $0.049 | All governance passed |
| License server | — | — | Running on AWS (static IP) |
| Total live test cost | — | **$0.072** | — |

**Same ACP governance code on every platform. Same policies. Same results.**
