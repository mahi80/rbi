# ACP Documentation Index

> 60+ documents organized by audience and purpose. Start with your role below.

---

## Quick Navigation by Role

| You are a... | Start here |
|---|---|
| **New user / evaluator** | [Getting Started](getting-started.md) |
| **Client deploying ACP** | [Client Installation Guide](client-installation-guide.md) |
| **Enterprise IT team** | [Enterprise Deployment](enterprise-deployment/README.md) |
| **Developer integrating agents** | [Agent Integration Guide](ACP_Agent_Integration_Guide.docx) |
| **Compliance / audit** | [Scope D Audit](scope-d-audit.md) + [Compliance Mappings](compliance/) |
| **Architecture review** | [Architecture](architecture.md) + [SDK-Dashboard Flow](sdk-dashboard-architecture.md) |

---

## Documentation Hierarchy

### 1. Platform Overview
Start here to understand what ACP is and what it does.

```
docs/
  ACP_Complete_Guide.md          -- Full platform guide (start-to-finish)
  ACP_AEGIS_Platform_Overview.docx  -- Executive overview (Word)
  architecture.md                -- System architecture & design principles
  architecture-diagrams.md       -- Visual architecture diagrams
  sdk-dashboard-architecture.md  -- SDK <-> Dashboard communication flow
  REPO_MAP.md                    -- Complete file tree with annotations
```

### 2. Getting Started & Installation
How to install and run the platform.

```
docs/
  getting-started.md             -- Quick start (pip install + govern())
  client-installation-guide.md   -- Full client-site deployment (Docker)
  environment-setup.md           -- All environment variables explained
  production-deployment.md       -- Production hardening checklist
  oauth-setup.md                 -- Google/Microsoft/OIDC/SAML auth setup
  langfuse-setup.md              -- Observability with Langfuse
  databricks-production-setup.md -- Databricks-specific deployment
```

### 3. Governance Controls (32 Active)
The core of ACP -- what each control does and how they work.

```
docs/
  acp-35-controls.md             -- Reference: all 32 active controls (Q1-Q35)
  controls/README.md             -- Control categories and risk mappings
  dashboard-guide.md             -- Dashboard UI walkthrough (all 35 pages)
```

### 4. Agent Management
How to onboard, monitor, and manage governed agents.

```
docs/
  agent-management-guide.md      -- Agent lifecycle (register -> monitor -> retire)
  client-onboarding-guide.md     -- 4-step onboarding wizard walkthrough
  scanner-integration-guide.md   -- AST scanner: auto-detect frameworks + inject govern()
  ACP_Agent_Integration_Guide.docx  -- Integration guide (Word)
  onboarding/README.md           -- Onboarding flow details
```

### 5. Framework Guides (8 Verified)
Per-framework integration instructions.

```
docs/framework-guides/
  langgraph.md                   -- LangGraph / LangGraph Supervisor
  crewai.md                      -- CrewAI (Crew, Agent, Task)
  azure-ai.md                    -- Azure AI Agent Service
  bedrock.md                     -- AWS Bedrock / Strands
  copilot-studio.md              -- Microsoft Copilot Studio / Bot Framework
  databricks.md                  -- Databricks Mosaic / MLflow
  ms-agent-framework.md          -- Microsoft Agent Framework
```

### 6. Compliance & Regulatory (6 Frameworks)
How ACP maps to regulatory requirements.

```
docs/compliance/
  eu-ai-act-mapping.md           -- EU AI Act (Article 50, Annex III)
  gdpr-mapping.md                -- GDPR (data protection, right to erasure)
  owasp-llm-mapping.md           -- OWASP LLM Top 10
  rbi-free-ai-mapping.md         -- RBI FREE-AI (Indian banking regulation)
  nist-ai-rmf-mapping.md         -- NIST AI Risk Management Framework
  uk-ai-framework-mapping.md     -- UK AI Framework

docs/compliance/rbi-templates/   -- 8 ready-to-use RBI regulatory templates
  board-oversight-charter.md
  ethics-committee-tor.md
  ai-training-plan.md
  bcp-test-plan.md
  fair-treatment-policy.md
  grievance-redressal-policy.md
  product-approval-checklist.md
  regulatory-notification.md
```

### 7. Enterprise Deployment (8-Part Series)
Complete enterprise rollout playbook.

```
docs/enterprise-deployment/
  README.md                      -- Overview & prerequisites
  01-installation.md             -- Infrastructure setup
  02-configuration.md            -- Environment & config
  03-agent-onboarding.md         -- Onboarding workflow
  04-operations.md               -- Day-2 operations
  05-licensing.md                -- License tiers & activation
  06-security.md                 -- Security hardening
  07-binary-distribution.md      -- Cython binary builds
  08-sso-integration.md          -- SSO / SAML / OIDC setup
```

### 8. Deployment & Infrastructure
Docker, Kubernetes, and cloud deployment.

```
docs/deployment/
  docker.md                      -- Docker deployment guide
  gateway.md                     -- MCP Gateway setup

docs/
  ACP_Deployment_Guide_AWS_Azure.docx  -- AWS + Azure deployment (Word)
  testing-guide.md               -- Running tests (187 pytest + 8 framework verifier)
  database/README.md             -- Database schema & migrations
```

### 9. Operations & Monitoring
Day-2 operations, runbooks, and evolution.

```
docs/
  evolution-guide.md             -- Genetic algorithm evolution engine
  scope-d-audit.md               -- Final audit report (8/8 frameworks, 187 tests)
  runbooks/                      -- Operational runbooks
```

### 10. Proposals & Business
Client-facing documents.

```
docs/proposals/
  ACP_BFSI_Market_Problem_Statement.docx  -- BFSI market analysis
  HDFC_Securities_ACP_Proposal.docx       -- HDFC Securities proposal
```

---

## Key Directories Outside docs/

| Directory | Purpose |
|---|---|
| `acp-sdk/` | Python SDK -- 32 controls, govern(), 8 framework adapters, AST scanner |
| `acp-dashboard/` | Full-stack dashboard -- FastAPI backend + React 19 frontend (35 pages) |
| `acp-license-server/` | License server -- RSA-4096 encryption, tier management, admin UI |
| `acp-evolve/` | Genetic algorithm evolution engine |
| `deploy/` | Docker Compose stacks: `one-click/`, `docker/`, `give2client/`, `monitoring/` |
| `scripts/` | Verification tools: framework verifier, E2E healthcheck, banking demo |
| `infra/` | Infrastructure configs: Prometheus, Grafana, docker-compose for dev |

---

## Document Freshness

All documents were audited April 17, 2026. Authoritative sources:
- **Controls**: `acp-sdk/acp/guard.py` (32 active classes)
- **Frameworks**: `acp-sdk/scanners/acp_scanner.py` (8 verified)
- **Tests**: `acp-sdk/tests/` (187 pytest)
- **Audit report**: `docs/scope-d-audit.md`
