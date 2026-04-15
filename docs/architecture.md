# ACP Architecture

## System Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                  ACP Assessment Dashboard (UI + CLI)             │
│  Compliance scoring, real-time health, drift alerts, WebSocket  │
├──────────────────────────────────────────────────────────────────┤
│                  ACP Gateway / Proxy (MCP-Native)                │
│       Policy interceptor, loop detector, cost gate, audit log    │
├──────────────────────────────────────────────────────────────────┤
│                  ACP Evolution Engine                             │
│    DSPy optimizer + evolveRL genetic algo + RLHF feedback loop   │
├──────────────────────────────────────────────────────────────────┤
│                  ACP Core SDK (Python)                            │
│    32 active governance modules + Mem0 memory + Rogue red team          │
├────────┬────────┬────────┬────────┬────────┬─────────┬──────────┤
│  Lang  │ Crew   │ Azure  │  AWS   │Copilot │Databricks│         │
│  Graph │  AI    │Foundry │AgentCore│Studio │  Agent  │ +more   │
└────────┴────────┴────────┴────────┴────────┴─────────┴──────────┘
│                  Observability Layer                              │
│         Langfuse (LLM traces) + OpenTelemetry + Grafana          │
└──────────────────────────────────────────────────────────────────┘
```

## Design Principles

1. **Framework-agnostic**: Works with any agent framework through adapters
2. **Defense in depth**: 32 active controls covering safety, security, compliance, operations
3. **Code over prompts**: Business rules enforced in code, not LLM prompts (Q2)
4. **Self-evolving**: Agents improve through evolution with hard safety boundaries
5. **Deploy anywhere**: Same code on AWS, Azure, GCP, on-prem, air-gapped
6. **Observable**: Every tool call, decision, and override is traced

## Components

### ACP Core SDK (`acp-sdk/`)
The Python library that implements all 32 active governance controls. This is the foundation — everything else depends on it.

- `acp/config.py` — Central configuration (ACPConfig with 24 sub-configs)
- `acp/guard.py` — Main orchestrator (ACPGuard with event system)
- `acp/controls/` — Individual control modules (Q1-Q35)
- `acp/adapters/` — Framework adapters (6 supported)
- `acp/observability/` — Langfuse + OTel integration
- `acp/memory/` — Mem0 wrapper with governance
- `acp/env.py` — Environment variable loader

### ACP Evolution Engine (`acp-evolve/`)
Self-improving agents through genetic algorithms + RLHF, with hard safety boundaries.

- `genetic.py` — evolveRL-inspired genetic algorithm
- `rlhf.py` — Reward model trained on human feedback
- `fitness.py` — ACP-aware fitness functions
- `safety_constraints.py` — Boundaries evolution cannot cross

### ACP Dashboard (`acp-dashboard/`)
HTMX-powered governance command center with real-time monitoring.

- `app.py` — FastAPI app with OAuth, HTMX routes, WebSocket, REST API
- `db.py` — SQLAlchemy ORM (SQLite dev / PostgreSQL production)
- `templates/` — Jinja2 templates with 11 tabs, approval cards, review queue
- `static/style.css` — Dark theme CSS
- WebSocket for live push events (heartbeat, approvals, alerts)
- Human-in-the-loop approvals and RLHF feedback collection

### ACP Gateway (`acp-gateway/`)
MCP-native FastAPI proxy that intercepts all agent-tool interactions.

- `app/main.py` — FastAPI app with governance endpoints
- Pre/post flight checks on every tool call
- Audit logging, session management, metrics

### AEGIS Vulnerability Scanner (external: `mahi80/antivirus`)
Integrated into the self-service agent onboarding flow. When a repo URL is submitted, AEGIS runs 4 scan modules automatically:

- **Custom AST** — Detects hardcoded keys, shell execution, eval/exec usage
- **Agent Intent** — Identifies prompt injection, data exfiltration, SQL injection patterns
- **Compromised Packages** — Checks dependencies against `vuln_db.json` (1594 CVE entries from OSV, GitHub Advisory, NVD, PyPI)
- **Token Exfiltration** — Detects secrets being sent to external endpoints

Generates a PDF vulnerability report attached to the onboarding request for CIO compliance review.

### Infrastructure (`infra/`)
Deploy-anywhere infrastructure.

- `docker-compose/` — Dev + small on-prem deployment
- `helm/` — Production Kubernetes (planned)
- `terraform/` — Cloud IaC modules (planned)
- `air-gapped/` — Offline deployment kit (planned)

## Data Flow

```
1. User sends request to Agent
2. Agent decides to call a tool
3. ACP Guard.pre_tool_call() runs:
   ├── Loop check (Q1): under iteration limit?
   ├── Autonomy check (Q6): user has permission?
   └── Policy check (Q2): business rules pass?
4. Tool executes
5. ACP Guard.post_tool_call() runs:
   ├── Cost tracking (Q11): within budget?
   ├── Trace capture (Q4): log to Langfuse
   └── Quality metrics (Q7): update scores
6. Agent continues or stops based on guard.should_continue()
7. Human feedback captured (Q12) → feeds evolution engine
```

## Supported Frameworks

| Framework | Adapter | ACP Control Mapping |
|-----------|---------|-------------------|
| LangGraph | `adapters/langgraph.py` | recursion_limit, interrupt_before, guarded nodes |
| CrewAI | `adapters/crewai.py` | max_iter, human_input, output_pydantic |
| Azure AI Foundry | `adapters/azure_ai.py` | max_turns, Purview, versioning, evaluation |
| AWS Bedrock AgentCore | `adapters/bedrock_agentcore.py` | microVM isolation, gateway interceptors, IAM |
| Microsoft Copilot Studio | `adapters/copilot_studio.py` | DLP policies, Teams approval, AAD groups |
| Databricks | `adapters/databricks.py` | MLflow, Unity Catalog, Lakehouse Monitoring |
