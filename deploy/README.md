# ACP Client Deployment Playbook

**End-to-end guide**: Scanner -> Auto-Apply -> License -> Infrastructure -> Deploy Dashboard -> Agent Registration -> Verify Controls

---

## Prerequisites

- Docker 24+ with Compose v2
- Terraform 1.5+
- Python 3.10+
- Azure CLI or AWS CLI (depending on target cloud)
- Access to `https://admin.acpgovernance.com` for license generation

---

## Phase 0: Build SDK

### Standard Wheel (Python source)
```bash
cd acp-sdk
pip install build
python -m build --wheel --outdir ../dist/
# Output: dist/acp_sdk-0.1.0-py3-none-any.whl
```

### Binary-Hardened Wheel (Cython-compiled, anti-tampering)
```bash
# Install Cython
pip install cython setuptools

# Compile critical modules (guard.py, licensing.py) to native binary
cd acp-sdk
python setup_cython.py build_ext --inplace

# Build wheel with compiled binaries
python -m build --wheel --outdir ../dist/
# Output: dist/acp_sdk-0.1.0-py3-none-any.whl (with .so/.pyd binaries inside)
```

### Using Makefile Shortcuts
```bash
make build-wheel          # Standard wheel
make build-binary         # Compile to native binary only
make build-binary-wheel   # Binary-hardened wheel (both steps)
```

### Platform-Specific Scripts
```bash
# Linux/Mac
bash deploy/sdk/build-wheel.sh
bash deploy/sdk/build-binary.sh

# Windows (PowerShell)
cd acp-sdk; pip install build cython; python setup_cython.py build_ext --inplace; python -m build --wheel --outdir ../dist/
```

---

## Phase 1: Scan Client Code

Run the ACP scanner on the client's AI agent codebase to detect frameworks, agents, and integration points.

```bash
# Install SDK first
pip install -e ./acp-sdk

# Scan the client codebase
python acp-sdk/scanners/acp_scanner.py <client-code-dir>/ --output scan-report.json
```

### What the Scanner Detects
| Item | Example |
|------|---------|
| Framework | LangGraph, LangChain, CrewAI, AutoGen, Azure AI Foundry, AWS Bedrock, Copilot Studio, Databricks |
| Compilation points | `graph.compile()`, `Crew(...)`, agent constructors |
| Tool definitions | All registered tools/functions |
| Async patterns | `ainvoke()`, `invoke()` calls |
| Existing governance | Already has `govern()` or not |

### Example Scanner Output
```
ACP Universal Agent Scanner
Project:     /app/src
Scanned:     74 Python files
Frameworks:  LangGraph
Nodes:       4
Tools:       42

INTEGRATION POINTS:
[1] LangGraph
| File: app/graph/supervisor.py
| Line: 311
| Code: compiled = graph.compile()
|
|   from acp import govern
|   compiled = govern(compiled, "my-agent", bu="default", budget=5.0)

CONTROLS THAT WILL ACTIVATE (24 total):
Q1  Loop Guard, Q2 Policy Engine, Q3 Versioning, ...
```

---

## Phase 2: Auto-Apply Governance

Apply the scanner results to automatically insert `govern()`, imports, env config, and SDK dependency.

```bash
# Dry run first (preview changes)
python acp-sdk/scanners/acp_apply.py scan-report.json \
  --dry-run \
  --bu manufacturing \
  --budget 5.0 \
  --dashboard-url https://dashboard.acpgovernance.com \
  --api-key sk-client-acp-2026

# Apply for real
python acp-sdk/scanners/acp_apply.py scan-report.json \
  --bu manufacturing \
  --budget 5.0 \
  --dashboard-url https://dashboard.acpgovernance.com \
  --api-key sk-client-acp-2026
```

### What Auto-Apply Does
1. Inserts `from acp import govern` import
2. Wraps `graph.compile()` result with `govern(compiled, ...)`
3. Creates `.env.acp` with required environment variables
4. Adds `acp-sdk` to project dependencies
5. Registers discovered agents with the dashboard via `POST /api/agents/register`

### Manual Integration (if auto-apply is not suitable)
```python
from acp import govern

# After compiling your graph/agent
compiled = graph.compile()
compiled = govern(
    compiled,
    name="my-agent",
    bu=os.environ.get("ACP_BU", "default"),
    budget=float(os.environ.get("ACP_BUDGET", "5.0")),
    tier=os.environ.get("ACP_TIER", "TIER_2"),
    dashboard_url=os.environ.get("ACP_DASHBOARD_URL", ""),
    license_key=os.environ.get("ACP_LICENSE_KEY", ""),
)
```

---

## Phase 3: Generate License

1. Go to **https://admin.acpgovernance.com**
2. Click **"+ Onboard New"**
3. Fill in:
   - **Company Name**: Client company
   - **Contact Email**: Client admin email
   - **Tier**: ENTERPRISE (unlimited controls, $2,999/mo)
   - **Max Agents**: 1000 (or as needed)
   - **Business Units**: comma-separated (e.g., `manufacturing,logistics`)
   - **License Duration**: 365 days
4. Click **"Generate License & Onboard Customer"**
5. Copy the license key
6. Set in client's environment: `ACP_LICENSE_KEY=<key>`

### License Features by Tier
| Feature | FREE | PRO | ENTERPRISE |
|---------|------|-----|------------|
| Controls | 10 | 20 | All 35 |
| Max Agents | 5 | 50 | Unlimited |
| Red Team | No | Yes | Yes |
| Evolution | No | No | Yes |
| MCP Gateway | No | Yes | Yes |
| Swarm | No | No | Yes |

### Anti-Sharing Protection
- License is bound to the first machine (org fingerprint: SHA256 of hostname+MAC+IP+OS)
- Different machines are automatically rejected
- Daily phone-home revalidation (3-day offline grace period)
- Admin can unbind via dashboard if client migrates servers

---

## Phase 4: Deploy Infrastructure

### Option A: Azure (Recommended)

```bash
cd deploy/terraform/azure

# Configure
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your values

# Deploy
terraform init
terraform plan
terraform apply
```

#### Resources Created
| Resource | Type | Purpose |
|----------|------|---------|
| Resource Group | `rg-acp-<client>` | Container for all resources |
| PostgreSQL Flexible | Gen5, 2 vCPU, 4GB | `acp` + `acp_licenses` databases |
| Container App | 0.5 vCPU, 1GB | ACP Dashboard (port 3000) |
| Container App Env | Managed | Networking + scaling |
| Key Vault | Standard | Secrets (DB password, API key, license) |
| Log Analytics | Per-GB | Logs + metrics |

**Or with CosmosDB** (for global distribution):
```hcl
# In terraform.tfvars
database_type = "cosmosdb"  # instead of default "flexible"
```

#### Cost Estimate (Azure)
| Resource | Monthly Cost |
|----------|-------------|
| PostgreSQL Flexible (B1ms) | ~$15 |
| Container App (0.5 vCPU) | ~$10 |
| Key Vault | ~$1 |
| Total | **~$26/month** |

### Option B: AWS

```bash
cd deploy/terraform/aws

cp terraform.tfvars.example terraform.tfvars
terraform init && terraform plan && terraform apply
```

#### Resources Created
| Resource | Type | Purpose |
|----------|------|---------|
| VPC | 2 AZs | Network isolation |
| RDS PostgreSQL | db.t3.micro | `acp` + `acp_licenses` databases |
| ECS Fargate | 0.5 vCPU, 1GB | ACP Dashboard container |
| ALB | Application | HTTPS termination + routing |
| ACM Certificate | Managed | SSL/TLS |
| ECR | Repository | Docker image storage |

#### Cost Estimate (AWS)
| Resource | Monthly Cost |
|----------|-------------|
| RDS (db.t3.micro) | ~$15 |
| ECS Fargate | ~$12 |
| ALB | ~$16 |
| Total | **~$43/month** |

### Option C: Docker on VM (Simplest)

```bash
# On any VM with Docker installed
cd deploy/docker

# Configure
cp ../give2client/env.example .env
# Edit .env with your database URL and settings

# Start
docker compose -f docker-compose.client.yml up -d
```

---

## Phase 5: Deploy ACP Dashboard

### Build Docker Image
```bash
# From repo root
docker build -t acpgovernance/acp:latest .

# Or use pre-built image
docker pull acpgovernance/acp:latest
```

### Push to Registry
```bash
# Azure Container Registry
az acr login --name <registry>
docker tag acpgovernance/acp:latest <registry>.azurecr.io/acp:latest
docker push <registry>.azurecr.io/acp:latest

# AWS ECR
aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com
docker tag acpgovernance/acp:latest <account>.dkr.ecr.<region>.amazonaws.com/acp:latest
docker push <account>.dkr.ecr.<region>.amazonaws.com/acp:latest
```

### Required Environment Variables
```bash
# Database (required)
ACP_DATABASE_URL=postgresql://acp:password@host:5432/acp

# API Security
ACP_API_KEY=sk-client-acp-2026          # Agent authentication key
ACP_SECRET_KEY=random-32-char-string     # Session encryption

# License
ACP_LICENSE_KEY=<from Phase 3>

# Agent Limits
ACP_MAX_AGENTS=100                       # Override for FREE tier

# Authentication (optional)
ACP_AUTH_MODE=oauth                      # none | oauth
GOOGLE_CLIENT_ID=xxx
GOOGLE_CLIENT_SECRET=xxx
OAUTH_REDIRECT_BASE=https://dashboard.client.com

# CORS
ACP_CORS_ORIGINS=https://client-app.com
```

### Verify Dashboard
```bash
curl https://<dashboard-url>/health
# {"status":"healthy","service":"acp-dashboard","auth_enabled":true,"agents":0}
```

---

## Phase 6: Agent Auto-Registration

Once the client's app starts with `govern()`:

1. **SDK initializes** guard with 32 active controls
2. **Reporter starts** background heartbeat thread
3. **First heartbeat** registers agent with dashboard: `POST /api/agents/register`
4. **Ongoing heartbeats** every 10s with metrics (cost, tokens, iterations, status)

### Verify Registration
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/agents
# Should show the new agent with name, BU, tier, status
```

### What Gets Tracked Per Agent
| Metric | Updated | Source |
|--------|---------|--------|
| Status (active/idle/stopped) | Every heartbeat (10s) | Reporter |
| Cost (USD) | Per LLM call | cost_tracker |
| Tokens used | Per LLM call | cost_tracker |
| Tool calls | Per node execution | Guard |
| Iterations | Per pipeline run | Guard |
| Override rate | Per decision | Guard |
| Audit entries | Per tool call | Guard + Content Scanner |
| Sessions | Per pipeline invocation | Reporter |

---

## Phase 7: Verify End-to-End

### 7.1 Check License
```bash
curl https://<dashboard-url>/api/license
# tier: ENTERPRISE, max_agents: 1000, valid: true
```

### 7.2 Check 35 Controls Active
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/controls
# 32 active controls with status: active/warning
```

### 7.3 Test Normal Query
Send a legitimate query through the client's app. Then:
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/audit?limit=5
# Should show ALLOWED entries with tool names
```

### 7.4 Test SQL Injection (Security)
Send a malicious query: `"'; DROP TABLE users; --"`
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/audit?limit=5
# Should show BLOCKED entry with reason: Content Scanner / Q8 Data Security
```

### 7.5 Check Cost Tracking
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/cost/summary
# total_cost_usd > 0, cost_by_agent shows real LLM costs
```

### 7.6 Check Compliance
```bash
curl -H "X-API-Key: <key>" https://<dashboard-url>/api/compliance
# EU AI Act, GDPR, OWASP scores with control-to-framework mapping
```

---

## Dashboard Pages (19 Total)

| Page | URL | What It Shows |
|------|-----|---------------|
| Overview | `/` | KPI cards, agent table, live heartbeats |
| Agent Management | `/agents` | All agents with detail drawer, cleanup button |
| Add Agent | `/agents/add` | Registration form (name, BU, tier, policies) |
| Audit Log | `/audit` | ALLOWED/BLOCKED decisions with timestamps |
| 35 Controls | `/controls` | CIO-friendly risk categories with drill-down |
| Approvals | `/approvals` | TIER_2 approval queue (approve/reject) |
| Sessions | `/sessions` | Agent execution sessions with duration, cost |
| Global Policies | `/policies` | Company-wide rules (40 defaults + custom) |
| Processes | `/processes` | Business process tracking |
| Review Queue | `/review` | Human review with input/output/reasoning |
| Cost Center | `/cost` | License status + cost by agent/BU |
| Drift Monitor | `/drift` | Accuracy/override trends with charts |
| Compliance | `/compliance` | EU AI Act / GDPR / OWASP progress circles |
| Red Team | `/redteam` | Adversarial test results with CVSS |
| Evaluations | `/evaluations` | LLM-as-judge scores |
| Memory | `/memory` | Agent memory with search |
| Notifications | `/notifications` | Slack/Teams/Telegram/SMTP settings |
| License | `/license` | License details, features, BUs |
| Client View | `/client-view` | Read-only dashboard for clients |

---

## Architecture

```
Client's AI App (LangGraph/CrewAI/Azure AI/Bedrock/etc.)
    |
    v
ACP SDK (govern() wraps compiled graph)
    |-- 32 active governance controls (Q1-Q35)
    |-- Content scanner (SQL, PII, credentials)
    |-- Cost tracker (per-token LLM pricing)
    |-- Reporter (heartbeat + audit events)
    |
    v
ACP Dashboard (this deployment)
    |-- React 19 frontend (19 pages)
    |-- FastAPI backend (60+ API endpoints)
    |-- WebSocket (real-time events)
    |-- PostgreSQL (sessions, audit, controls, compliance)
    |
    v
License Server (https://license.acpgovernance.com)
    |-- RSA-4096 encrypted keys
    |-- Org fingerprint binding
    |-- Daily phone-home validation
```

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Agent not registering | Check `ACP_DASHBOARD_URL` env var is set, check agent limit (`ACP_MAX_AGENTS`) |
| License rejected | Org fingerprint mismatch, unbind from admin dashboard |
| Controls not active | Verify `govern()` is called AFTER `graph.compile()` |
| Cost always $0 | Add `_report_cost()` to LLMService (see `acp/cost_tracker.py`) |
| Dashboard 502 | Container starting up, wait 5-10s, check `docker logs` |
| HTTPS not working | Check NSG/security group allows port 443 |
