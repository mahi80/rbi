# ACP — AI Governance for RBI FREE-AI Compliance

**Enterprise AI Agent Governance Platform**

24 controls | 6 regulatory frameworks | Scanner + Auto-Apply | Deploy anywhere

---

## What is ACP?

ACP is a governance framework that enforces **24 runtime controls** on AI agents. It wraps any LangGraph, CrewAI, Azure AI, Bedrock, Databricks, or Copilot Studio agent with compliance, security, and cost controls — with **1 line of code**.

## 6 Regulatory Frameworks

| Framework | Region | Requirements | Controls Mapped |
|-----------|--------|-------------|-----------------|
| **RBI FREE-AI** | India | 9 recommendations (77 sub-controls) | Q1-Q24 |
| **EU AI Act** | Europe | 7 articles (Art 9-15) | Q1-Q24 |
| **GDPR** | Europe | 7 articles (Art 5-30) | Q8, Q19, Q4, Q6, Q15, Q18, Q20 |
| **OWASP LLM Top 10** | Global | 7 risks (LLM01-LLM10) | Q2, Q6, Q8, Q9, Q15, Q16, Q20, Q23 |
| **US NIST AI RMF** | United States | 7 requirements (GOVERN/MAP/MEASURE/MANAGE) | Q1-Q16, Q23 |
| **UK AI Framework** | United Kingdom | 5 principles | Q1-Q15, Q19, Q23 |

## Key Features

- **1-Line Integration** — `govern(agent, "name", bu="team", budget=2.0)` enables all 24 controls
- **Scanner + Auto-Apply** — Scans any codebase, detects framework, auto-inserts governance
- **RBI 77 Sub-Control Checklist** — Interactive tracker with evidence, owner assignment, auditor export
- **Pre-Deployment Approval Gate** — 10-item risk assessment checklist before any AI goes live
- **Consumer Protection** — AI disclosure, complaint tracking, opt-out mechanism
- **SQL Injection Blocking** — DROP, DELETE, TRUNCATE, ALTER, GRANT blocked in real-time
- **Content Scanner** — 40 built-in patterns (SQL, shell, code injection, PII, credentials)
- **3-Tier Budget Enforcement** — 80% warning, 100% approval pause, 200% hard block
- **Autonomy Tiers** — TIER_1 (read-only), TIER_2 (supervised), TIER_3 (autonomous)
- **Red Teaming** — OWASP LLM Top 10 attack suite with CVSS scoring
- **Bias Detection** — Fairness monitoring across protected groups in real-time
- **85 Tests** — 40 SDK control tests + 45 E2E tests (SQL injection, RBI compliance, consumer protection, red team)

---

## Quick Start

### Step 1: Install

```bash
pip install -e ./acp-sdk
```

### Step 2: Govern Your Agent

```python
from acp import govern

# Any LangGraph agent
compiled = graph.compile()
compiled = govern(compiled, "my-agent", bu="wealth-mgmt", budget=2.0)
```

That's it. All 24 controls active. Zero config needed.

### Step 3: Scan & Auto-Apply (for existing codebases)

```bash
# Scan your agent code — detects framework, finds integration points
acp-scan /path/to/your/agent/ -o report.json

# Preview what will change (safe — no files modified)
acp-apply report.json --dry-run --bu my-team --budget 2.0

# Apply governance automatically
acp-apply report.json --bu my-team --budget 2.0 \
  --dashboard-url http://your-dashboard:3000 \
  --api-key your-api-key
```

**What `acp-apply` does automatically:**
1. Inserts `from acp import govern` import
2. Wraps `govern(compiled, ...)` around your agent
3. Generates `.env.acp` with all config
4. Adds `acp-sdk` to your dependencies

---

## The 24 Controls

| # | Control | What it does | Category |
|---|---------|-------------|----------|
| Q1 | Loop Prevention | Iteration caps, circuit breakers, dead-man switch | Safety |
| Q2 | Policy Engine | Business rules enforced in code, not LLM prompts | Safety |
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
| Q15 | Explainability | CoT logging, decision rationale, disclosure generation | Transparency |
| Q16 | Dependency Mgmt | Circuit breakers for upstream services | Reliability |
| Q17 | A/B Testing | Variant assignment, outcome recording | Optimization |
| Q18 | Multi-Tenancy | Business unit isolation, data access control | Isolation |
| Q19 | User Consent | Granular permissions, GDPR-compliant | Privacy |
| Q20 | Agent Auth | Cryptographic identity, intent signing | Security |
| Q21 | Disaster Recovery | State checkpoints, failover | Reliability |
| Q22 | SLA Monitoring | Latency tracking, availability metrics | Operations |
| Q23 | Red Teaming | OWASP LLM Top 10 adversarial testing | Security |
| Q24 | Orchestration | Multi-agent deadlock detection | Coordination |

---

## RBI FREE-AI Compliance

### 77 Sub-Control Checklist

The dashboard includes an interactive checklist covering all 9 RBI recommendations:

| Recommendation | Sub-Controls | ACP Controls | Coverage |
|---|---|---|---|
| Rec 16 — AI System Governance | 11 | Q1, Q2, Q3, Q6, Q14 | 73% |
| Rec 17 — Product Approval | 10 | Q7, Q8, Q14 | 40% + pre-deploy gate |
| Rec 18 — Consumer Protection | 7 | Q8, Q19 + consumer module | 29% + gap features |
| Rec 19 — Cybersecurity | 9 | Q1, Q8, Q10, Q23 | 67% |
| Rec 21 — BCP for AI | 6 | Q1, Q12, Q16, Q24 | 83% |
| Rec 22 — Incident Reporting | 9 | Q4 + report generator | 33% + gap features |
| Rec 23 — AI Inventory | 8 | Q3, Q16, Q18 | 50% |
| Rec 24 — AI Audit | 11 | Q4, Q13, Q23 | 36% |
| Rec 25 — Disclosures | 6 | Q15 + disclosure generator | 33% + gap features |

### RBI API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/compliance/rbi/checklist` | GET | All 77 sub-controls with status |
| `/api/compliance/rbi/checklist/{id}` | PUT | Update status + evidence |
| `/api/compliance/rbi/checklist/export` | GET | JSON export for auditors |
| `/api/compliance/rbi/report` | GET | Full compliance report (inventory, incidents, audit) |
| `/api/compliance/rbi/complaints` | POST/GET | Consumer complaint tracking |
| `/api/agents/{id}/pre-deploy-review` | POST/GET | Pre-deployment approval gate |

### Process Templates

8 ready-to-use templates in `docs/compliance/rbi-templates/`:
- Board Oversight Charter (Rec 16.2)
- Ethics Committee Terms of Reference (Rec 16.3)
- AI Training Plan (Rec 16.8)
- Product Approval Checklist (Rec 17.1/17.4)
- RBI Notification Template (Rec 17.10)
- Grievance Redressal Policy (Rec 18.2-18.3)
- Fair Treatment Policy (Rec 18.5-18.7)
- BCP Test Plan (Rec 21.5)

---

## Deployment

### Option A: Docker Compose (Recommended)

```bash
cd clients/niveshai
cp .env.example .env
# Edit .env: set ACP_LICENSE_KEY, ACP_API_KEY

docker compose up -d --build
```

Services started:
- **Agent API** (port 5001) — Your governed AI agent
- **ACP Dashboard** (port 3000) — Governance monitoring
- **PostgreSQL** (port 5432) — Audit logs, compliance data
- **Redis** (port 6379) — Session state

### Option B: Azure (Terraform)

```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
# Edit: client_name, db_password, acp_license_key

terraform init && terraform plan && terraform apply
```

Creates: Resource Group, PostgreSQL Flexible Server (or CosmosDB), Container App, Key Vault, Log Analytics.

Estimated cost: ~$26/month

### Option C: AWS (Terraform)

```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
# Edit: client_name, db_password, acp_license_key

terraform init && terraform plan && terraform apply
```

Creates: VPC, RDS PostgreSQL, ECS Fargate, ALB, ECR.

Estimated cost: ~$43/month

### Database Migration

```bash
cd acp-dashboard
alembic upgrade head
# Creates all 17 tables (3 migrations)
```

---

## Project Structure

```
rbi/
├── acp-sdk/              # Core Python SDK (24 controls + 6 framework adapters)
│   ├── acp/              # Control modules (compliance, consent, fairness, etc.)
│   ├── scanners/         # Framework scanner + auto-applier
│   └── tests/            # 40 unit tests
├── acp-dashboard/        # Governance dashboard (FastAPI + React)
│   ├── frontend/         # React 19 + Ant Design + Vite
│   ├── alembic/          # Database migrations (17 tables)
│   └── app.py            # API endpoints
├── clients/
│   └── niveshai/         # NiveshJAI investment advisory agent (reference implementation)
│       ├── src/          # LangGraph agent + 6 investment tools
│       ├── test_e2e.py   # 45 E2E tests
│       ├── Dockerfile    # Container build
│       └── DEMO_SCRIPT.md # RBI presentation walkthrough
├── deploy/               # Deployment assets
│   ├── terraform/azure/  # Azure Container App + PostgreSQL
│   ├── terraform/aws/    # AWS ECS Fargate + RDS
│   ├── docker/           # Docker Compose for client deployment
│   ├── scanner/          # One-shot scan + apply script
│   └── give2client/      # Client onboarding package
├── docs/
│   ├── compliance/       # 6 framework mapping documents
│   └── compliance/rbi-templates/  # 8 RBI process templates
└── infra/                # Production infrastructure (Helm, monitoring)
```

---

## Configuration

### Environment Variables

```bash
# Required
ACP_LICENSE_KEY=<your-license-key>     # Provided by ACP team
ACP_API_KEY=<your-api-key>             # For agent authentication
ACP_DATABASE_URL=postgresql://user:pass@host:5432/acp

# Agent Config
ACP_AGENT_NAME=my-agent
ACP_BU=my-business-unit
ACP_BUDGET=2.0                         # USD per task
ACP_TIER=TIER_2                        # TIER_1/TIER_2/TIER_3

# Optional
ACP_DASHBOARD_URL=http://dashboard:3000
ACP_REDIS_URL=redis://redis:6379/0
ACP_ENABLED=true
```

### License

Contact the ACP team to obtain your license key:
- **FREE**: 5 agents, 10 controls
- **PRO**: 50 agents, 24 controls, red teaming
- **ENTERPRISE**: Unlimited agents, all features, on-prem, custom adapters

---

## Running Tests

```bash
# SDK control tests (40 tests)
python -m pytest acp-sdk/tests/test_all_controls.py -v

# NiveshJAI E2E tests (45 tests — SQL injection, RBI, consumer protection, red team)
python -m pytest clients/niveshai/test_e2e.py -v

# All tests
python -m pytest acp-sdk/tests/ clients/niveshai/test_e2e.py -v
```

---

## Support

For license keys, deployment assistance, or custom integrations:
- Email: support@acpgovernance.com
- Dashboard: https://dashboard.acpgovernance.com
- Admin: https://admin.acpgovernance.com
