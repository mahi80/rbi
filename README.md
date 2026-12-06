# ACP — AI governance and an autonomous SOC for regulated industries

https://github.com/user-attachments/assets/a8e31d14-5e75-404f-9d8c-ffbeb1785d49

*A narrated overview in two and a half minutes: why agents that can act need runtime control, what
RBI's FREE-AI report expects of a regulated entity, the one-line `govern()` wrap and its 37
in-process controls, the checks around every tool call and the hash-chained audit log, Q and the
423 pause, human approvals and onboarding, the FREE-AI mapping, and deployment inside your own
perimeter. The dashboard and data shown in the video are illustrative.*

ACP is two products on one platform, built for Indian banks and other regulated entities that
cannot send customer data out of their perimeter:

- **ACP Governance** — runtime governance for the bank's *own* AI agents. One line wraps an agent;
  37 controls (Q1–Q37) then fire inside every tool call: budgets, PII, injection, tool permissions,
  data residency, infrastructure guard, approvals. The dashboard watches every agent, and **Q**,
  its built-in analyst, raises and can pause on rogue behaviour.
- **AEGIS (Agent Q SOC)** — an autonomous security-operations agent that reads the bank's existing
  alerts (SIEM, WAF, EDR, identity, core banking), triages them with a fine-tuned model,
  investigates, plans the smallest containment, and puts it on an approval card for a human.
  Now its own repo: **[`mahi80/BlueDefence`](https://github.com/mahi80/BlueDefence)** (governed by this platform).
  It can be bought on its own: nothing of ours goes into the customer's code.

```python
from acp import govern
agent = govern(agent, "loan-originator", bu="lending", budget=5.0)   # all 37 controls active
```

| | |
|---|---|
| Controls | 37 (Q1–Q37), enforced in-process, sub-100 ms |
| Frameworks | LangGraph, CrewAI, OpenAI Agents, MCP, A2A, Azure AI, AWS Bedrock, Databricks, Copilot Studio |
| Compliance | RBI FREE-AI (all RE-facing recommendations), EU AI Act, GDPR / DPDP, OWASP LLM Top 10, NIST AI RMF, UK AI |
| Deployment | your VPC or on-prem: Docker Compose, Helm, Azure Container Apps, AWS App Runner, GCP Cloud Run; local models supported, no data egress required |

---

## Contents

1. [How ACP governs an agent](#how-acp-governs-an-agent)
2. [The 37 controls](#the-37-controls)
3. [Q — the dashboard's analyst](#q--the-dashboards-analyst)
4. [Onboarding an agent](#onboarding-an-agent)
5. [AEGIS — the autonomous SOC](#aegis--the-autonomous-soc)
6. [Products and editions](#products-and-editions)
7. [RBI FREE-AI](#rbi-free-ai)
8. [Deploy](#deploy)
9. [Repository layout](#repository-layout)
10. [Tech stack](#tech-stack)
11. [Documentation map](#documentation-map)
12. [License and contact](#license-and-contact)

---

## How ACP governs an agent

```
  Customer code                    acp-sdk (in-process)                       ACP dashboard
  ─────────────                    ────────────────────                       ─────────────
  agent = govern(agent, ...)   ┌─ pre_tool_call ─────────────────┐
       │                       │ Q1 loop · Q6 autonomy · Q8 data  │   heartbeat every 10 s (outbound
       ▼                       │ Q20 intent · Q29 injection       │   HTTPS only) ─────────────────►  agents, audit, traces,
  agent.invoke(...)            │ Q30 tools · Q33 rate · Q35 flow  │   audit + trace batches ───────►  approvals, incidents,
       │                       │ Q37 infrastructure guard         │                                   reports, Q
       ▼                       └──────────────────────────────────┘   ◄── 423 Locked when paused:
  tool runs                    ┌─ post_tool_call ────────────────┐       the agent stops
       │                       │ Q11 cost · Q4 tracing · Q7 quality│
       ▼                       │ Q28 hallucination · Q32 provenance│
  result                       │ Q34 confidentiality · Q31 memory  │
                               └──────────────────────────────────┘
```

- Controls run **inside** the agent process — no proxy, no inbound connection to the customer.
- Every block writes an `allowed=False` audit row; the dashboard's rogue detectors read those rows,
  and a CRITICAL verdict (or a Q37 infrastructure attack) can pause the agent: the next heartbeat
  returns 423 and the SDK stops calling the model.
- Approval-gated actions wait on the dashboard's Approvals page; the decider, role and rationale are
  audited.

Architecture detail: [`docs/architecture.md`](docs/architecture.md),
[`docs/architecture-diagrams.md`](docs/architecture-diagrams.md).

---

## The 37 controls

| # | Control | What it does | Category |
|---|---|---|---|
| Q1 | Loop Prevention | iteration caps, circuit breakers, dead-man switch | Safety |
| Q2 | Policy Engine | business rules enforced in code | Safety |
| Q3 | Version Control | prompt registry, shadow deploy, rollback | Operations |
| Q4 | Tracing | full trace capture, deterministic replay | Observability |
| Q5 | Saga Pattern | partial-failure handling, compensating transactions | Reliability |
| Q6 | Autonomy Tiers | read-only / supervised / autonomous | Access control |
| Q7 | Decision Quality | business-impact scoring, override rate | Metrics |
| Q8 | Data Security | no credential injection, PII detection, BU isolation | Security |
| Q9 | Determinism | rules for safety decisions, LLM for analytics | Safety |
| Q10 | Drift Detection | baseline comparison, retraining triggers | Monitoring |
| Q11 | Cost Budget | per-agent budgets, 3-tier enforcement, model routing | Finance |
| Q12 | Human Feedback | feedback capture, active learning | Learning |
| Q13 | Compliance | 6 regulatory frameworks with gap analysis | Legal |
| Q14 | Bias Detection | fairness metrics across protected attributes | Ethics |
| Q15 | Explainability | rationale logging, disclosure | Transparency |
| Q16 | Dependency Management | circuit breakers for upstream services | Reliability |
| Q17 | A/B Testing | variant assignment, outcome recording | Optimisation |
| Q18 | Multi-Tenancy | business-unit isolation | Isolation |
| Q19 | User Consent | granular permissions | Privacy |
| Q20 | Agent Auth | cryptographic identity, intent signing | Security |
| Q21 | Disaster Recovery | state checkpoints, failover | Reliability |
| Q22 | SLA Monitoring | latency and availability | Operations |
| Q23 | Red Teaming | OWASP LLM Top 10 adversarial tests | Security |
| Q24 | Orchestration | multi-agent deadlock detection | Coordination |
| Q25 | PII / DLP | Aadhaar, PAN, card, SSN detection | Privacy |
| Q26 | Data Residency | cross-border flow blocking (host-based) | Compliance |
| Q27 | Incident Escalation | P1–P4 severity, SLA timers | Operations |
| Q28 | Hallucination Guard | grounding checks | Safety |
| Q29 | Injection Firewall | prompt-injection detection incl. MCP / A2A | Security |
| Q30 | Tool Permissions | per-agent tool allowlist / blocklist | Access control |
| Q31 | Memory Governance | retention, erasure, PII mode | Privacy |
| Q32 | AI Provenance | EU AI Act Art. 50 marking, chain of custody | Transparency |
| Q33 | Rate Limiter | per-tool / per-agent limits (`ACP_RATE_LIMIT`) | Operations |
| Q34 | Confidentiality | automatic PUBLIC → RESTRICTED classification | Security |
| Q35 | Data Flow Control | cross-agent lineage, taint tracking | Compliance |
| Q36 | MCP Server Trust | TOFU pinning, manifest drift, MCP CVE feed | Security |
| Q37 | Infrastructure Guard | cloud-metadata / link-local deny, destination allowlist, outbound-attack and scan-burst detection | Security |

Registry: `acp-sdk/acp/controls/_meta.py::CONTROL_REGISTRY`.

---

## Q — the dashboard's analyst

Q watches every governed agent on a 30-second cycle and narrates locally on a small model (Gemma via
Ollama, Groq optional) — no customer data leaves the VM for it. Its detectors cover heartbeat
silence, incident bursts, control spikes, budget runaway, undeclared sub-agents, open threat
detections, cyber-risk score level and jumps, threat-intel matches to an agent's framework,
Q20/Q25/Q26/Q27/Q36 signals, audit-chain breaks, license and scheduler health, approval-queue
health, tier escalation, vendor and supply-chain signals, OAuth grants, infostealer indicators,
EU AI Act compliance drops, and **infrastructure attacks by an agent (Q37)**. Correlated detectors
raise a meta-alert (e.g. *agent compromised suspect* = control spike + budget runaway).

Q learns from operator decisions (pause / kill / dismiss) through a guarded genetic search over
detector thresholds, recalls similar past alerts from semantic memory, and after 30 calm days can
*propose* relaxing non-sacred controls — never PII, injection, hallucination, compliance or
fairness, and never applied without approval.

What Q sees is also fed to AEGIS in the full edition, so a paused agent becomes a SOC incident with a
blast radius and a containment plan (see below). CISO-facing brief:
[`docs/q-ciso-brief.md`](docs/q-ciso-brief.md).

---

## Onboarding an agent

1. **Wizard** (`/onboard`) — organisation (BU → process → risk), repository, governance settings
   with live risk and cost estimates, review. Q's onboarding advisor warns in real time and blocks
   onboarding until the board-approved AI policy exists (RBI Rec 14).
2. **Scan** — the AEGIS vulnerability scanner and the integration-point scanner run on the repo.
   Frameworks are auto-detected (`.compile()`, `Crew(...)`, `FastMCP(...)`, `create_agent(...)`,
   `ChatAgent` subclasses, `A2AClient`, …); for anything else, put `# acp:inject` on the line above
   the assignment to wrap. If no integration point is found, both approval buttons stay disabled.
3. **Approve** — BU head, then CIO for high / critical risk.
4. **Apply** — ACP pushes a branch `acp/govern-<code>` with `govern()` injected at every integration
   point and the approved config baked in. The developer merges it and sets:

   ```bash
   export ACP_DASHBOARD_URL=https://dashboard.<bank>   ACP_API_KEY=…   ACP_AGENT_CODE=LEN-LOA-01   ACP_BU=Lending
   ```

5. **Run** — on first call the SDK registers, pulls any config changes, starts heartbeats and wraps
   every tool call. Smoke test: `python scripts/demo_agent.py`.

Without the portal:

```bash
pip install -e acp-sdk
acp-scan /path/to/agent -o report.json
acp-apply report.json --bu lending --budget 5.0 --tier TIER_2
```

8-framework end-to-end verifier: `python scripts/verify_acp_integration.py`
([`docs/scope-d-audit.md`](docs/scope-d-audit.md)).

---

## AEGIS — the autonomous SOC

AEGIS — the Agent Q autonomous-SOC brain and its Next.js + D3 analyst console — **now lives in its
own repository, [`mahi80/BlueDefence`](https://github.com/mahi80/BlueDefence)** (carved out
2026-10-31). It consumes `acp-sdk` from this repo as a pinned package, and talks to this dashboard
over HTTP: its persistence and HITL run through the `/api/soc/*` and `/api/approvals` endpoints,
which stay here as the contract between the two repos. See the BlueDefence README for the SOC
architecture, how to run it, and its roadmap.

Everything about AEGIS — the five-minute offline run, the sandbox that mirrors bank onboarding,
connecting a bank, every gate and setting — is in **[`mahi80/BlueDefence`](https://github.com/mahi80/BlueDefence)**.

---

## Products and editions

| | AEGIS `external` | AEGIS `soc` | ACP `full` |
|---|---|---|---|
| Who it's for | a company that wants the SOC agent only | SOC + the ACP console | a bank governing its own AI agents, with the SOC |
| Customer code changes | none | none | `govern()` in each agent |
| Approvals | ServiceNow or file queue | dashboard | dashboard |
| Agent governance (SDK, 37 controls, Q) | — | — | ✅ |
| Q ↔ AEGIS bridge | — | — | ✅ |

Chosen with `AEGIS_EDITION`; contradictory configuration is refused at start-up.

---

## RBI FREE-AI

ACP covers the RE-facing recommendations of RBI's *Framework for Responsible and Ethical Enablement
of AI* (August 2025): board AI policy (Rec 14), AI inventory (23), consumer grievances (18), BCP
drills (21, partial), threat and incident handling (19, 22), and the rest — each mapped to code,
tests and a verification command in [`docs/rbi-free-ai-conformance.md`](docs/rbi-free-ai-conformance.md).
The recommendations addressed to regulators and industry bodies are outside any regulated entity's
platform.

---

## Deploy

The same monolith image runs everywhere:

| Path | Where | Source |
|---|---|---|
| Docker Compose | on-prem / air-gapped | `deploy/one-click/setup.sh`, `deploy/docker-compose.yml` |
| Helm | AKS / EKS / GKE / OpenShift / k3s | `charts/acp/`, `infra/helm/acp-dashboard` |
| Azure Container Apps | Azure | `deploy/azure/aca.bicep` |
| AWS App Runner | AWS | `deploy/aws/apprunner.yaml` |
| GCP Cloud Run | GCP | `deploy/gcp/cloudrun.tf` |
| Terraform (VM-based) | Azure / AWS | `deploy/terraform/azure`, `deploy/terraform/aws` |

```bash
git clone https://github.com/mahi80/rbi.git && cd rbi/deploy/one-click && ./setup.sh
```

Guides: [`docs/deploy-enterprise.md`](docs/deploy-enterprise.md) (smoke tests, hardening, migration
between targets) and [`docs/enterprise-deployment/`](docs/enterprise-deployment/) (SSL, SSO / SAML,
monitoring, sizing). Pre-flight for a new environment: `python scripts/deploy_check.py`.

The hosted instance (dashboard, license server, demo) and how to operate it:
[`docs/operations.md`](docs/operations.md).

---

## Repository layout

```
acp-sdk/              Python SDK: 37 controls, 9 framework adapters, scanner, apply, IaC scanners
acp-dashboard/        FastAPI backend + React 19 frontend; alembic migrations; Q (rogue detectors, chat)
acp-license-server/   license issuance (RSA-4096) — not shipped to customers
acp-evolve/           genetic-algorithm evolution of detector thresholds
scripts/              integration verifier, deploy check, demo agent
                      (AEGIS / Agent Q SOC + its console moved to mahi80/BlueDefence)
deploy/, charts/, infra/   Compose, Helm, Terraform, per-cloud templates, air-gapped bundle, DR
docs/                 architecture, conformance, deployment, operations, roadmaps, plans
clients/              sample governed apps
```

---

## Tech stack

| Layer | Built with |
|---|---|
| SDK (`acp-sdk`) | Python 3.10+, Pydantic 2, OpenTelemetry, httpx; optional extras for LangGraph, CrewAI, Langfuse, mem0 and Azure AI Inference; optional Cython build for binary distribution; CLIs `acp-scan`, `acp-apply`, `acp-scan-skills` |
| Dashboard backend | FastAPI on Uvicorn, SQLAlchemy 2.0 and Alembic on PostgreSQL 16, Redis 7, APScheduler for Q's detectors and scans, Authlib (OAuth) and python3-saml (SSO), `cryptography` for the RSA-signed audit chain and signed reports, ReportLab and python-docx for regulator packs, PyGithub for the `acp/govern-<code>` pull requests, Docker SDK for sandbox runs |
| Dashboard frontend | React 19, TypeScript, Vite, Ant Design 6 and Ant Design Charts, TanStack Query, Zustand, React Router 7, React Flow (`@xyflow/react`) with dagre for the governance map, three.js through react-three-fiber for the 3D simulation |
| Q (analyst) | Gemma served by Ollama on the same host, Groq optional; detector thresholds tuned by `acp-evolve` (genetic search); embeddings for recalling similar past alerts |
| License server | FastAPI, RSA-4096 signatures, SQLAlchemy on PostgreSQL |
| Observability | Prometheus metrics and alert rules, Alertmanager, Grafana dashboards, Langfuse traces |
| Packaging and deploy | One image (Node 20 build stage, Python 3.12 runtime, supervisord); Docker Compose, Helm, Terraform (Azure, AWS, GCP, Databricks, on-prem), Bicep for Azure Container Apps, App Runner and Cloud Run templates, air-gapped image bundle |
| CI | GitHub Actions: the `acp-sdk` test suite plus one end-to-end verifier job per agent framework |

Exact versions: [`acp-sdk/pyproject.toml`](acp-sdk/pyproject.toml),
[`acp-dashboard/requirements.txt`](acp-dashboard/requirements.txt),
[`acp-dashboard/frontend/package.json`](acp-dashboard/frontend/package.json) and the
[`Dockerfile`](Dockerfile).

---

## Documentation map

| Need | Read |
|---|---|
| AEGIS (autonomous SOC) — end to end, roadmap, on-prem deploy, feed wiring | moved to [`mahi80/BlueDefence`](https://github.com/mahi80/BlueDefence) |
| Platform, SDK and scale roadmap | [`docs/roadmap.md`](docs/roadmap.md) |
| Operating the hosted system | [`docs/operations.md`](docs/operations.md) |
| Current deploy state / session handoff | [`NEXT_SESSION.md`](NEXT_SESSION.md) |
| SDK reference | [`acp-sdk/README.md`](acp-sdk/README.md) |
| RBI FREE-AI mapping | [`docs/rbi-free-ai-conformance.md`](docs/rbi-free-ai-conformance.md) |
| CISO brief (attacks → controls) | [`docs/q-ciso-brief.md`](docs/q-ciso-brief.md) |
| Q37 design | [`docs/plans/q37-agent-infrastructure-guard.md`](docs/plans/q37-agent-infrastructure-guard.md) |

---

## License and contact

The code in this repository is licensed under the [Apache License, Version 2.0](LICENSE); see
[`NOTICE`](NOTICE) for the copyright notice.

Product editions (a license key is separate from the code license above):

**Embedded PRO** (default): 50 agents, all 37 controls, works offline, no key needed.
**Enterprise**: unlimited agents, signed license from the license server.

Enterprise licenses and deployment: msb80@gmail.com · [acpgovernance.com](https://acpgovernance.com) · built by Mahendra Bhandari
