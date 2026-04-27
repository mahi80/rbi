# ACP — Agentic Control Plan: Complete Guide

**Enterprise AI Agent Governance Framework**

Version: 0.5.0 | Date: April 4, 2026 | Author: Mahendra (kmsb80@gmail.com)

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Architecture Overview](#2-architecture-overview)
3. [The 32 Active Governance Controls](#3-the-32-active-governance-controls)
4. [Framework Adapters](#4-framework-adapters)
5. [ACP SDK — Core Library](#5-acp-sdk--core-library)
6. [ACP Dashboard — Monitoring & Approvals](#6-acp-dashboard--monitoring--approvals)
7. [ACP Gateway — MCP Proxy](#7-acp-gateway--mcp-proxy)
8. [Enterprise Licensing](#8-enterprise-licensing)
9. [Self-Evolving Agents](#9-self-evolving-agents)
10. [AWS Bedrock AgentCore Deployment](#10-aws-bedrock-agentcore-deployment)
11. [Databricks Mosaic AI Deployment](#11-databricks-mosaic-ai-deployment)
12. [Agent-Dashboard Connection](#12-agent-dashboard-connection)
13. [Infrastructure & Deployment](#13-infrastructure--deployment)
14. [Security & Compliance](#14-security--compliance)
15. [Live Deployment Reference](#15-live-deployment-reference)

---

## 1. Executive Summary

ACP (Agentic Control Plan) is an open-source framework that enforces governance, safety, and compliance controls on AI agents regardless of which framework they use.

**The Problem**: 73% of enterprise teams report AI agent costs exceeding projections. EU AI Act mandates compliance by August 2026. Cross-BU data leakage, silent model drift, and undetected bias are governance failures waiting to happen.

**The Solution**: ACP provides 33 active governance controls, 8 framework adapters, self-evolving agents, an MCP-native gateway, enterprise licensing, and deploy-anywhere infrastructure.

**Key Numbers**:
- 33 active governance controls (Q1-Q36, 2 reserved slots)
- 8 framework adapters (LangGraph, CrewAI, Azure AI, Bedrock, Copilot Studio, Databricks, MCP, OpenAI Agents)
- 200+ agents monitored simultaneously
- 2000+ sub-agents per workflow
- RSA-4096 + AES-256-GCM license encryption
- 187 tests passing
- 60+ documentation files
- MIT open-source license

---

## 2. Architecture Overview

```
+------------------------------------------------------------------+
|  ACP Dashboard (HTMX + FastAPI + WebSocket + OAuth)              |
|  Live metrics, approvals, RLHF review, agent management         |
+------------------------------------------------------------------+
|  ACP Gateway / Proxy (MCP-Native, FastAPI)                       |
|  Policy interceptor, license enforcement, audit logging          |
+------------------------------------------------------------------+
|  ACP Evolution Engine (DSPy + evolveRL + RLHF)                   |
|  Self-improving agents with safety boundaries                    |
+------------------------------------------------------------------+
|  ACP Core SDK (Python, 33 active controls)                              |
|  ACPGuard + ACPConfig + ACPDashboardReporter                     |
+------+------+------+------+------+------+------+-----------------+
| Lang | Crew | Azure| AWS  |Copil-|Datab-|      |                 |
| Graph|  AI  |Found-|Agent-| ot   | ricks| +more|                 |
|      |      | ry   | Core |Studio|      |      |                 |
+------+------+------+------+------+------+------+-----------------+
|  Observability: Langfuse + OpenTelemetry + MLflow + CloudWatch   |
+------------------------------------------------------------------+
```

### Data Flow

```
1. Agent starts -> ACPGuard(config) initialized
2. ACPDashboardReporter.start() -> registers with dashboard
3. Agent decides to call a tool
4. guard.pre_tool_call() runs:
   +-- Q1: Loop check (iterations < max?)
   +-- Q6: Autonomy check (user can call this tool?)
   +-- Q2: Policy engine (business rules pass?)
   +-- Q8: Security (no credentials in args?)
   +-- Q11: Cost check (within budget?)
5. Tool executes (if all checks pass)
6. guard.post_tool_call() runs:
   +-- Update iteration count, cost, tokens
   +-- Emit events (Langfuse, dashboard)
7. Reporter sends heartbeat to dashboard (every 10s)
8. guard.should_continue() -> check if budget/loop allows next step
```

---

## 3. The 32 Active Governance Controls

| # | Control | Risk | What It Does |
|---|---------|------|-------------|
| Q1 | Loop Prevention | CRITICAL | Iteration caps, circuit breakers, dead-man switch, token budgets |
| Q2 | Policy Engine + NL Policies | CRITICAL | Business rules in CODE + plain English. 30 defaults + LLM-powered generation (5 providers) |
| Q3 | Version Control | HIGH | Prompt registry, shadow deploy, A/B rollback |
| Q4 | Tracing | CRITICAL | Full trace capture via Langfuse + OpenTelemetry |
| Q5 | Saga Pattern | CRITICAL | Compensating transactions on partial failure |
| Q6 | Autonomy Tiers | CRITICAL | TIER_1 (read) / TIER_2 (supervised) / TIER_3 (autonomous) |
| Q7 | Decision Quality | HIGH | Override rate, escalation rate, confidence scoring |
| Q8 | Data Security | CRITICAL | BU-scoped access, zero credential injection, mTLS |
| Q9 | Determinism | HIGH | Rules for safety, LLM for analytics, JSON schema |
| Q10 | Drift Detection | HIGH | Accuracy baseline, retraining triggers, threshold alerts |
| Q11 | Cost Optimization (3-Tier) | CRITICAL | 3-tier budget: 80% warn → 100% approval → 200% hard block. Per-agent/session/day/BU budgets |
| Q12 | Human Feedback | HIGH | RLHF reward model, star ratings, override capture |
| Q13 | Compliance | HIGH | EU AI Act, GDPR, OWASP LLM Top 10 mapping |
| Q14 | Bias Detection | HIGH | Fairness metrics, protected attributes, disparate impact |
| Q15 | Explainability | HIGH | Chain-of-thought logging, decision rationale |
| Q16 | Dependency Mgmt | HIGH | Circuit breakers, health checks, fallbacks |
| Q17 | A/B Testing | MED-HIGH | Multi-armed bandit, canary deploys, variant tracking |
| Q18 | Multi-Tenancy | MED-HIGH | BU isolation, data access control, quota management |
| Q19 | User Consent | MED-HIGH | Granular permissions, time-limited consent, GDPR erasure |
| Q20 | Agent Auth | MED | X.509 certificates, mTLS, intent signing |
| Q21 | Disaster Recovery | MED | State checkpoints, failover, restore points |
| Q22 | SLA Monitor | MED | Error budgets, latency targets, degradation detection |
| Q23 | Red Teaming | MED | Prompt injection, jailbreak, data exfil, CVSS scoring |
| Q24 | Orchestration | MED | Deadlock detection, fan-out/fan-in, mesh topology |

---

## 4. Framework Adapters

Each adapter translates ACP controls into framework-native mechanisms:

| Framework | Adapter Class | Key Methods |
|-----------|--------------|-------------|
| LangGraph | `LangGraphAdapter` | `@guarded_node`, `should_continue_edge()`, `get_graph_config()` |
| CrewAI | `CrewAIAdapter` | `@guarded_tool`, `get_agent_config()`, `get_task_config()` |
| Azure AI Foundry | `AzureAIFoundryAdapter` | `@guarded_function`, `get_purview_config()`, `get_project_config()` |
| AWS Bedrock AgentCore | `BedrockAgentCoreAdapter` | `@guarded_tool`, `get_gateway_interceptor_policy()`, `get_a2a_config()` |
| Microsoft Copilot Studio | `CopilotStudioAdapter` | `generate_governance_topic()`, `get_dlp_policy()`, `get_approval_flow_definition()` |
| Databricks | `DatabricksAdapter` | `@guarded_tool`, `get_serving_endpoint_config()`, `get_uc_tool_config()` |

### Usage Pattern — 1 Line (same for all frameworks):

```python
from acp import govern

# Works with ANY framework — auto-detects, wraps all tools, starts dashboard
agent = govern(agent, "my-agent", bu="treasury", budget=1.0)
```

### Advanced Pattern (per-tool decorators):

```python
from acp import ACPConfig, ACPGuard
from acp.adapters.langgraph import LangGraphAdapter  # or any adapter

guard = ACPGuard(ACPConfig(agent_name="my-agent"))
adapter = LangGraphAdapter(guard)

@adapter.guarded_tool
def my_tool(args):
    return result
```

---

## 5. ACP SDK — Core Library

### Installation

```bash
pip install -e ./acp-sdk
```

### Key Classes

| Class | File | Purpose |
|-------|------|---------|
| `ACPConfig` | `config.py` | Central config with 35 sub-configs |
| `ACPGuard` | `guard.py` | Main orchestrator — pre/post checks, metrics, events |
| `ACPDashboardReporter` | `reporter.py` | Heartbeat to dashboard (auto-register, background thread) |
| `ACPViolation` | `guard.py` | Exception raised when a control blocks a tool call |
| `ACPDecision` | `guard.py` | Structured decision record for audit trail |

### SDK Structure

```
acp-sdk/acp/
+-- __init__.py          # Exports: ACPConfig, ACPGuard, ACPDashboardReporter, etc.
+-- config.py            # 35 Pydantic sub-configs
+-- guard.py             # ACPGuard orchestrator with event system
+-- reporter.py          # Dashboard heartbeat client
+-- errors.py            # Error codes (ACP-1xx to ACP-5xx)
+-- licensing.py         # License validation with 7-day grace
+-- integrity.py         # SDK tamper detection
+-- env.py               # Environment loader
+-- controls/            # 33 active control implementations
+-- adapters/            # 8 framework adapters
+-- observability/       # Langfuse callback
+-- memory/              # Mem0 wrapper with BU isolation
+-- plugins/             # Extension system
```

---

## 6. ACP Dashboard — Monitoring & Approvals

### Features

- **11 tabs**: Overview, Processes, Approvals, Review Queue, Agents, 35 Controls, Audit Log, Cost Center, Drift Monitor, Compliance, Red Team
- **Human-in-the-loop**: TIER_2 actions create approval cards (accept/reject with reason)
- **RLHF Review**: Star ratings (1-5) + override with correction
- **WebSocket**: Real-time updates, toast notifications, connection indicator
- **OAuth SSO**: Google + Microsoft login
- **Persistent DB**: SQLAlchemy ORM (SQLite dev / PostgreSQL production)
- **Agent Management**: Register, configure, monitor 200+ agents with sub-agent visualization
- **Sessions**: Auto-created on agent start, closed with metrics on stop
- **LLM-as-Judge**: 5 evaluators (groundedness, relevance, safety, policy, completeness)
- **Memory**: BU-isolated agent memory with GDPR erasure
- **Global Policy Console**: Admin defines company-wide rules enforced across ALL agents
- **Content Scanner**: 34 patterns scanning inputs AND outputs (SQL, shell, PII, creds, exfil)
- **Light Theme**: White backgrounds, Chart.js charts, responsive breakpoints

### Dashboard Tabs (20)

| Section | Tabs |
|---------|------|
| Overview | Overview |
| Agent Management | All Agents, + Add Agent |
| Governance | Approvals, Review Queue, Processes |
| Monitoring | 35 Controls, Audit Log, Cost Center, Drift Monitor, Compliance, Red Team |
| Analytics | Sessions, Evaluations, Memory |
| Administration | Global Policies, License, Client View |

### Tech Stack

- Backend: FastAPI + uvicorn
- Frontend: HTMX + Jinja2 + vanilla JS
- Database: SQLAlchemy (SQLite/PostgreSQL)
- Auth: Authlib (Google + Microsoft OAuth)
- Real-time: WebSocket with auto-reconnect

### API Endpoints

| Method | Route | Purpose |
|--------|-------|---------|
| GET | `/` | Main dashboard |
| GET | `/health` | Health check |
| POST | `/api/agents/register` | Register new agent |
| POST | `/api/agents/{id}/heartbeat` | Agent metrics update |
| POST | `/api/agents/{id}/config` | Update agent config |
| DELETE | `/api/agents/{id}` | Remove agent |
| POST | `/api/approvals/{id}/approve` | Approve TIER_2 action |
| POST | `/api/approvals/{id}/reject` | Reject with reason |
| POST | `/api/feedback/{id}` | Submit RLHF rating |
| POST | `/api/approvals/create` | Agent submits TIER_2 approval request |
| GET | `/api/approvals/{id}/status` | Agent polls approval decision |
| GET | `/api/evolution/feedback-signals` | RLHF reward signals for evolution |
| GET | `/api/evolution/should-trigger/{agent}` | Check if override rate exceeds threshold |
| POST | `/api/agents/{id}/sub-agents` | Add sub-agent to workflow |
| DELETE | `/api/agents/{id}/sub-agents/{name}` | Remove sub-agent |
| PATCH | `/api/agents/{id}/sub-agents/{name}` | Update sub-agent config |
| POST | `/api/processes` | Create business process |
| PATCH | `/api/processes/{id}` | Update process |
| DELETE | `/api/processes/{id}` | Delete process |
| GET | `/api/processes` | List all processes |
| POST | `/api/sessions` | Create agent session |
| POST | `/api/sessions/{id}/close` | Finalize session with metrics |
| GET | `/api/sessions` | List sessions (filter by bu, status) |
| POST | `/api/evaluations/run` | Run LLM-as-judge evaluation |
| GET | `/api/evaluations` | List evaluation results |
| POST | `/api/global-policies` | Create company-wide policy |
| GET | `/api/global-policies` | List policies (agents fetch on init) |
| DELETE | `/api/global-policies/{id}` | Remove policy |
| POST | `/api/content-violations` | Report content violation |
| POST | `/api/memory/add` | Store agent memory |
| GET | `/api/memory/search` | Search memories (BU-isolated) |
| DELETE | `/api/memory/user/{id}` | GDPR erasure |
| WS | `/ws` | WebSocket for real-time events |

---

## 7. ACP Gateway — MCP Proxy

The MCP Gateway sits between agents and tool servers, enforcing governance on every tool call:

```
Agent -> POST /v1/tool/check -> Gateway checks license, loop, cost, autonomy
                              -> Returns allowed/denied + reason
Agent -> executes tool
Agent -> POST /v1/tool/complete -> Gateway records cost, tokens, audit
```

### Controls Enforced (server-side)

- License validation (unhackable — runs on our server)
- Loop guard (Q1): iteration limit
- Autonomy gate (Q6): TIER_1 blocked from writes
- Cost gate (Q11): session budget
- Tenant isolation (Q18): BU-scoped resources
- Full audit logging (Q4)

---

## 8. Enterprise Licensing

### Encryption

- **RSA-4096**: Key pair for signing
- **AES-256-GCM**: Payload encryption
- **HMAC-SHA512**: Tamper detection

### License Tiers

| Tier | Max Agents | Controls | Features |
|------|-----------|----------|----------|
| FREE | 5 | 10 | basic_controls |
| PRO | 50 | 24 | all_controls, mcp_gateway |
| ENTERPRISE | 200 | 24 | all_controls, evolution, mcp_gateway, red_team, swarm, on_prem |

### Current License

```
ID:         ACP-ENT-ABG-34c7eccc
Customer:   ABG Research
Tier:       ENTERPRISE
Max Agents: 200
Expiry:     2027-04-04 (364 days)
Allowed BUs: research, treasury, manufacturing, abcl, finops, abg
```

### Centralized License Server

The license server runs **once on AWS** (license.acpgovernance.com). All agents on any cloud validate against this single server:

```
Agents (anywhere)                    AWS EC2 (acpgovernance.com)
+-- Databricks notebook  ----+      +-- License Server (:4000)
+-- Azure VM agent       ----+----> |   RSA-4096 keys
+-- AWS AgentCore agent  ----+      |   Validate/Generate/Revoke
+-- On-prem agent        ----+      +---------------------------
```

### Three Layers of Enforcement

1. **SDK client-side**: Checks on startup, 7-day offline grace if server unreachable
2. **Dashboard reporter**: Registration includes license tier
3. **MCP Gateway**: Server-side validation on every tool call (unhackable)

---

## 9. Self-Evolving Agents

### Components

- **DSPy Optimizer**: Prompt optimization within ACP constraints
- **evolveRL Genetic Algorithm**: Population of config variants, fitness-based selection
- **RLHF Reward Model**: Trained on human feedback (star ratings, overrides)
- **Safety Boundaries**: Hard limits evolution cannot cross (min accuracy, max cost, etc.)

### Flow

```
Human feedback (Review Queue) -> RewardModel trains
RewardModel -> FitnessFunction adjusted
GeneticEvolver -> Evolves better config variants
SafetyBoundary -> Blocks unsafe mutations
New config deployed -> Agent improves
```

---

## 10. AWS Bedrock AgentCore Deployment

### What We Deployed

4 agents as AgentCore runtimes with ARM64 Docker images in ECR:

| Agent | Runtime ID | ECR Image | Tier |
|-------|-----------|-----------|------|
| acp_rag_bot | UceCK4CINP | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/rag-bot:1.0.0 | TIER_1 |
| acp_scraper | YerrKO8Xib | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/scraper:1.0.0 | TIER_1 |
| acp_nlp_sql | SN20VkAS03 | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/nlp-sql:1.0.0 | TIER_2 |
| acp_analyzer | pAOui3FpGT | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/analyzer:1.0.0 | TIER_2 |

### Deployment Steps

1. Create 4 ECR repositories
2. Create IAM roles (ACP-EC2-Role, ACP-AgentCore-Role)
3. Install Docker on EC2
4. SCP code to EC2
5. Build ARM64 image with `docker buildx`
6. Push to ECR with `--push`
7. Create 4 AgentCore runtimes
8. Create 4 endpoints

### How ACP Integrates

Each agent's code follows this pattern:

```python
guard = ACPGuard(config)
adapter = BedrockAgentCoreAdapter(guard)
reporter = ACPDashboardReporter(guard, dashboard_url="https://acpgovernance.com")
reporter.start()

@adapter.guarded_tool
def my_tool(args):
    # guard.pre_tool_call() runs BEFORE
    result = execute(args)
    # guard.post_tool_call() runs AFTER
    return result
```

Full code: `examples/agentcore_4_agents/`

---

## 11. Databricks Mosaic AI Deployment

### What We Deployed

4 notebooks in Databricks workspace (dbc-2458b442-52fa):

| Notebook | Agent | Model | Data |
|----------|-------|-------|------|
| 01_setup | - | - | Install ACP SDK |
| 02_rag_bot | TIER_1 | Llama 3.3 70B | Doc search |
| 03_nlp_sql | TIER_2 | Llama 3.3 70B | Unity Catalog |
| 04_orchestrator | All 4 | Llama 3.3 70B | All sources |

### Databricks-Specific Integration

- **Foundation Model APIs**: Llama 3.3 70B, GPT-5.4 via `mlflow.deployments`
- **Unity Catalog**: `workspace.acp_metrics.agents` + `audit_log` tables
- **MLflow**: Experiment tracking with ACP governance metrics
- **DatabricksAdapter**: Maps ACP controls to UC permissions, Lakehouse Monitoring

### How to Run

1. Open https://dbc-2458b442-52fa.cloud.databricks.com
2. Navigate to `/Users/kmsb80@gmail.com/ACP_Agents/`
3. Attach a cluster
4. Run notebooks 01 through 04 in order

Full code: `examples/databricks_mosaic/`

---

## 12. Agent-Dashboard Connection

### ACPDashboardReporter

The bridge between any agent and the central dashboard:

```python
from acp.reporter import ACPDashboardReporter

reporter = ACPDashboardReporter(
    guard,
    dashboard_url="https://acpgovernance.com",
    framework="Bedrock AgentCore",  # or "Databricks Mosaic", etc.
    heartbeat_sec=10,
)
reporter.start()   # 1. POST /api/agents/register -> agent_id
                    # 2. Background thread: heartbeat every 10s

# ... agent runs ...

reporter.stop()    # Send final heartbeat with status="stopped"
```

### What the Dashboard Shows

- Agent cards with name, BU, tier, status, iterations, cost, tool calls
- Workflow visualization for orchestrator agents (sub-agent flow)
- WebSocket push for real-time updates
- Toast notifications for alerts (over-budget, degraded, new approvals)
- Approval cards for TIER_2 write actions

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `ACP_DASHBOARD_URL` | - | Dashboard URL for heartbeat |
| `ACP_LICENSE_KEY` | - | Enterprise license key |
| `ACP_AGENT_ID` | - | Pre-assigned agent ID (skip registration) |
| `ACP_HEARTBEAT_SEC` | 10 | Heartbeat interval |
| `ACP_FRAMEWORK` | custom | Framework name shown in UI |

---

## 13. Infrastructure & Deployment

### EC2 (Current Production)

All services on one EC2 (acpgovernance.com, t3.micro, Amazon Linux 2023):

| Service | Port | systemd |
|---------|------|---------|
| Dashboard | 3000 | acp-dashboard.service |
| License Server | 4000 | acp-license.service |
| Admin Dashboard | 4001 | acp-admin.service |

### Docker Compose

```bash
cd infra/docker-compose
docker compose up -d
# Dashboard :3000 + Gateway :8080 + PostgreSQL + Redis + Qdrant
```

### Helm Charts

```
infra/helm/
+-- acp-gateway/    (3 replicas, HPA 2-10, ALB)
+-- acp-dashboard/  (2 replicas, ingress, TLS)
+-- values/         (AWS, Azure, GCP, on-prem specific)
```

### Terraform

```
infra/terraform/
+-- aws/     (VPC + RDS + ElastiCache + S3)
+-- azure/   (Resource Group + Cosmos PostgreSQL)
+-- gcp/     (Project + Cloud SQL)
+-- on-prem/ (K3s + Helm for PostgreSQL + Redis)
```

### Air-Gapped

```bash
# On connected machine:
cd infra/air-gapped && ./package.sh
# Transfer acp-airgap-bundle.tar.gz via USB

# On air-gapped machine:
./load.sh  # Loads Docker images, installs SDK
```

---

## 14. Security & Compliance

### Encryption

- License: RSA-4096 + AES-256-GCM + HMAC-SHA512
- SDK tamper detection: Cython compilation + integrity self-check
- Server-side license enforcement (unhackable at gateway)

### Authentication

- Google OAuth (OpenID Connect)
- Microsoft Entra ID (OIDC)
- Session middleware with configurable secret

### Compliance Mapping

| Regulation | ACP Controls |
|-----------|-------------|
| EU AI Act | Q4, Q7, Q10, Q13, Q14, Q15 |
| GDPR | Q8, Q18, Q19 |
| OWASP LLM Top 10 | Q1, Q2, Q6, Q8, Q23 |

---

## 15. Live Deployment Reference

### URLs

| Service | URL |
|---------|-----|
| ACP Dashboard | https://acpgovernance.com |
| License Server | https://license.acpgovernance.com |
| Admin Dashboard | https://admin.acpgovernance.com |
| Databricks Workspace | https://dbc-2458b442-52fa.cloud.databricks.com |

### AWS Resources

| Resource | ID/ARN |
|----------|--------|
| EC2 Instance | i-0f6b6bf1876ea59c2 (t3.micro, us-east-1a) |
| Elastic IP | acpgovernance.com |
| Security Group | sg-08ad22faa7b9314f5 (ports: 22, 3000, 4000, 4001, 8080) |
| ECR: acp/rag-bot | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/rag-bot |
| ECR: acp/scraper | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/scraper |
| ECR: acp/nlp-sql | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/nlp-sql |
| ECR: acp/analyzer | 430006376054.dkr.ecr.us-east-1.amazonaws.com/acp/analyzer |
| AgentCore: rag_bot | acp_rag_bot-UceCK4CINP |
| AgentCore: scraper | acp_scraper-YerrKO8Xib |
| AgentCore: nlp_sql | acp_nlp_sql-SN20VkAS03 |
| AgentCore: analyzer | acp_analyzer-pAOui3FpGT |
| IAM: EC2 Role | ACP-EC2-Role |
| IAM: AgentCore Role | ACP-AgentCore-Role |
| IAM: Instance Profile | ACP-EC2-Profile |

### Azure Resources (cv_builder resource group, uksouth)

| Resource | Details |
|----------|---------|
| VM | acp-platform-vm (Standard_B2s, Ubuntu 22.04) |
| Public IP | 51.132.225.91 |
| Dashboard | http://51.132.225.91:3000 |
| License Server | https://license.acpgovernance.com (centralized on AWS) |
| NSG Ports | 22, 3000, 8080 |
| Services | acp-dashboard.service (systemd) |

### Multi-Cloud Summary

| | AWS (acpgovernance.com) | Azure (51.132.225.91) | Databricks |
|--|-----|-------|-----------|
| **Dashboard** | :3000 | :3000 | Uses AWS or Azure |
| **License** | :4000 (CENTRALIZED) | Uses AWS :4000 | Uses AWS :4000 |
| **Agents** | Bedrock AgentCore (4 runtimes) | Any Python agent | Notebooks |
| **Region** | us-east-1 | uksouth | us-west-2 |

**License server is centralized on AWS (license.acpgovernance.com)**. All agents on any cloud validate against this single server. Dashboard can run on any cloud — agents point `ACP_DASHBOARD_URL` to whichever instance.

### Git Repository

https://github.com/mahi80/ACP_governance_framework-

### Licenses

```
AWS:   ACP-ENT-ABG-34c7eccc (ENTERPRISE, 200 agents, expires 2027-04-04)
Azure: ACP-ENT-ABG-3c52f2d5 (ENTERPRISE, 200 agents, expires 2027-04-04)
```

---

## 16. 3-Tier Budget Enforcement (v1.0.0)

Replaces the binary pass/kill budget system with intelligent tiered enforcement:

| Tier | Threshold | Action | Agent State |
|------|-----------|--------|-------------|
| Soft Limit | 80% of budget | Warning notification sent | Continues running |
| Approval Trigger | 100% of budget | Approval card created | Paused (awaits admin) |
| Hard Block | 200% of budget | Immediate stop | Stopped (manual restart) |

**Configuration:**
- `CostConfig.soft_limit_pct` (default: 0.80)
- `CostConfig.approval_trigger_pct` (default: 1.00)
- `CostConfig.hard_block_pct` (default: 2.00)
- `CostConfig.budget_mode`: `approval_required` | `hard_limit` | `unlimited`
- `CostConfig.auto_approve_timeout_min` (default: 30) — auto-approve if admin doesn't respond

**Cloud Integration:**
- AWS: SNS topics + CloudWatch ACPBudgetUtilization metric
- Azure: Teams adaptive cards + Azure Monitor alert rules
- Databricks: PagerDuty + Review App + Lakehouse Monitoring alerts

---

## 17. Natural Language Policy Engine (v1.0.0)

Admin types policies in plain English, the system converts them to enforcement patterns:

**Providers:** Built-in (keywords), BitNet (local CPU), Claude API, Azure OpenAI, Databricks Foundation Models, AWS Bedrock

**3-Step Fallback:**
1. LLM generates regex patterns directly (validated with `re.compile()`)
2. LLM classifies intent into 16 categories, maps to pre-built pattern library
3. Keyword extraction from English description (always succeeds, no LLM needed)

**API:** `POST /api/global-policies/generate` with `{"description": "...", "provider": "claude", "severity": "block"}`

---

## 18. 30 Default Safety Policies (v1.0.0)

Pre-loaded on first startup. Admin can disable (toggle) but not delete.

| # | Category | Policies | Severity |
|---|----------|----------|----------|
| 1-4 | SQL Safety | Block DROP/TRUNCATE/DELETE, approval for INSERT/UPDATE | Block/Approval |
| 5-12 | Infrastructure | Block terraform destroy, kubectl delete, rm -rf, IAM, curl\|bash | Block/Approval |
| 13-16 | Credentials | Block password/API key/AWS key/Bearer token exposure | Block/Critical |
| 17-20 | PII & Data | Block SSN/credit card, bulk email, external URLs | Critical/Warning/Block |
| 21-23 | Code Safety | Block eval/exec/subprocess execution | Block/Critical |
| 24-26 | Environment | Block prod access without approval, cross-env access | Approval/Block |
| 27-30 | Business | Block competitor disparagement, unauthorized commitments | Warning/Approval/Critical |

**Total:** 30 policies with 40 regex patterns across 7 categories.

---

## 19. Real-Time Notification System (v1.0.0)

Multi-channel alerting with off-hours detection:

**Working Channels:** Dashboard (always), Slack, Microsoft Teams, Telegram
**Cloud Channels:** SNS (AWS), Azure Monitor + Sentinel (Azure), PagerDuty + SQL Alerts (Databricks)
**Placeholder Channels:** Email (SMTP), WhatsApp, SMS (Twilio)

**Off-Hours Detection:** Activity outside business hours (configurable, default 9am-6pm) is auto-escalated to CRITICAL severity with `[OFF-HOURS]` prefix.

**Dashboard Tab:** Administration > Notifications — configure webhooks, SMTP, admin contacts, business hours, per-severity channel selection.

**API:** `GET/POST /api/notification-config` for channel settings.
