# AgentControl — AI Governance Platform

Govern any AI agent with 35 runtime controls. One line of code. One-click deploy.

```python
from acp import govern
agent = govern(agent, "my-agent", bu="lending", budget=5.0)
# All 32 active controls now active
```

## Quick Start

```bash
git clone https://github.com/mahi80/AgentControl.git
cd AgentControl/deploy/one-click
chmod +x setup.sh
./setup.sh
```

Dashboard runs at `http://localhost:3000`

## What You Get

| Component | Description |
|-----------|-------------|
| **Dashboard** | 30-page React UI for monitoring, approvals, audit |
| **35 Controls** | Loop guard, cost budget, PII scanner, injection firewall, hallucination detection, and more |
| **Scanner** | Auto-detects LangGraph, CrewAI, Azure AI, Bedrock, Databricks, MCP, A2A |
| **6 Compliance Frameworks** | EU AI Act, GDPR, RBI FREE-AI, OWASP LLM Top 10, NIST AI RMF, UK AI |

---

## Step 1: Set Up Your Organization

After login, go to **Organization** in the sidebar.

1. Create a **Business Unit** (e.g., `lending`, `wealth-management`)
2. Create a **Process** under that BU (e.g., `credit-scoring`, `investment-advisory`)
3. Set the **Risk Level** (Low / Medium / High / Critical)

This is where your agents will be grouped.

## Step 2: Onboard an Agent

Go to **Onboard Agent** in the sidebar. The 4-step wizard:

### Step 1 — Organization
- Select your **Business Unit** and **Process**
- Set **Risk Level** and provide justification

### Step 2 — Agent Details
- **Agent Code**: unique identifier (e.g., `LEND-BOT-01`)
- **Agent Name**: descriptive name
- **Git Repo URL**: where your agent code lives (GitHub/GitLab/Azure DevOps)
- **Git Token**: personal access token for repo access (encrypted with AES)

### Step 3 — Governance
- **Criticality**: STANDARD / HIGH / CRITICAL / SUPER_CRITICAL
- **Control Parameters**: max iterations, token budget, cost budget, autonomy tier
- **Compliance Frameworks**: check which regulations apply
- **Advanced Controls (Q28-Q35)**: hallucination threshold, injection sensitivity, PII mode, rate limits, data classification

Default values are pre-filled. Adjust based on your risk profile.

### Step 4 — Review & Submit
- Review all settings
- Click **Submit for BU Head Approval**

## Step 3: Approval Flow

After submission, the agent goes through a 2-level approval:

```
Developer submits
    |
    v
[PENDING_BU_REVIEW] ← ACP Scanner runs automatically
    |                  ← AEGIS Vulnerability Scanner runs
    |                  ← PDF report generated
    v
BU Head reviews scan results → Approve / Reject
    |
    v
[PENDING_CIO_APPROVAL]
    |
    v
CIO reviews everything → Approve / Reject
    |
    v
[ACTIVE] ← govern() code auto-pushed to repo
          ← Agent registered in dashboard
          ← 32 active controls enforced at runtime
```

## Step 4: See It in the Dashboard

Once approved, your agent appears across multiple pages:

| Page | What You See |
|------|-------------|
| **All Agents** | Agent status, tier, cost, tool calls, play/pause/kill |
| **35 Controls** | Which controls are active/warning/inactive per agent |
| **Audit Log** | Every tool call with allow/deny reason and cost |
| **Approvals** | Pending human-in-the-loop decisions |
| **Processes** | Workflow view — click sub-agent for runtime monitor |
| **DLP / PII Scanner** | Detected PII with mask/block/log actions |
| **Compliance** | Framework scores (EU AI Act, GDPR, RBI, etc.) |
| **Incidents** | P1-P4 severity with SLA timers |

## Step 5: Integrate Your Agent (SDK)

```bash
pip install acp-sdk
```

### Scan your codebase
```bash
acp-scan /path/to/your/agent -o report.json
```

### Apply governance
```bash
acp-apply report.json --bu lending --budget 5.0 --tier TIER_2
```

This adds `from acp import govern` and wraps your agent automatically.

### Supported Frameworks

| Framework | Auto-Detected Pattern |
|-----------|----------------------|
| LangGraph | `StateGraph`, `.compile()`, `create_react_agent` |
| CrewAI | `Crew`, `.kickoff()` |
| Azure AI | `AgentsClient`, `.create_agent()` |
| AWS Bedrock | `strands.Agent`, `.run()` |
| Databricks | `mlflow.sklearn.load_model()`, `.save_model()` |
| MCP | `FastMCP`, `ClientSession`, `.call_tool()` |
| A2A | `A2AClient`, `.send_task()` |
| OpenAI Agents | `agents.Agent` |
| Copilot Studio | Topic JSON definitions |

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
helm install acp infra/helm/acp-dashboard
```

---

## License

**Embedded PRO** (default): 50 agents, 32 active controls, works offline.

**ENTERPRISE**: Unlimited agents. Set `ACP_LICENSE_KEY` in `.env`.
Contact msb80@gmail.com for an enterprise key.

---

## Contributing

1. Fork the repo
2. Create a feature branch
3. Submit a PR

Report bugs: https://github.com/mahi80/AgentControl/issues

---

Built by [Mahendra Bhandari](mailto:msb80@gmail.com) | [acpgovernance.com](https://acpgovernance.com)
