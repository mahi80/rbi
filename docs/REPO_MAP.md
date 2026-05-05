# ACP Platform — Repository Map

This repo (`mahi80/rbi`) is the **ACP Governance Platform** — SDK + dashboard + license server + IaC. Use this map for navigation and onboarding. For deep architectural context see [`CLAUDE.md`](../CLAUDE.md) at the repo root.

> **Loan demo content lives in a separate repo.** As of 2026-05-06, the loan-origination agent code, the demo runbook, and the underwriting controls flow PDF live at [`mahi80/loanapp`](https://github.com/mahi80/loanapp). Nothing loan-app-specific is in this repo anymore — references like `LEN-LOA-01` in tests, sandbox runner, mascot threat-intel fixtures, and DR config are platform code that uses the loan agent as the canonical real-world example under governance.

---

## Top-level layout

| Path | Files | What's there |
|------|-------|--------------|
| `acp-sdk/` | 153 | Core Python SDK — 33 active controls (Q1–Q36 with reservations), 10 framework adapters, IaC generators, scanners |
| `acp-dashboard/` | 355 | FastAPI backend (171 .py) + React 19 / TypeScript frontend (149 .ts/.tsx) — operator UI, Q mascot, audit + cyber-risk + compliance |
| `acp-license-server/` | 8 | RSA-4096 license generator — separate AWS deployment (`license.acpgovernance.com`) |
| `acp-evolve/` | 9 | Skeleton for the genetic-algorithm self-evolution engine; full implementation is on branch `feat/evolution-ui`, not yet merged |
| `docs/` | 88 | 80 markdown guides — RBI / EU AI Act / GDPR / OWASP / NIST mappings, deployment, architecture, framework integrations |
| `deploy/` | 53 | docker-compose + per-cloud deployment templates (AWS / Azure / GCP / DR / one-click / give2client) |
| `infra/` | 48 | Terraform modules (16 .tf), Helm charts (19 .yml), air-gapped bundle |
| `scripts/` | 28 | 19 .py — demo agents, deploy-check, sanity-check, IaC demos, e2e healthcheck, DR scripts |
| `charts/` | 7 | Helm chart for ACP (current canonical) |
| `markets/` | 9 | Per-market operator playbooks: India, EU, UK, US |
| `clients/` | 9 | Per-client material (currently NiveshAI) |
| `.github/` | 6 | CI workflow (ACP verifier gate), issue + PR templates, CODEOWNERS |

**Loose top-level files:** `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`, `Q_SMART_INTERVIEW_PLAN.md`, `Dockerfile`, `docker-entrypoint.sh`, `supervisord.conf`, `config.py`, `generate_pdf.py`, `LICENSE`.

**Tests:** 34 in `acp-sdk/tests/`, 42 in `acp-dashboard/tests/`.

**Total:** 785 tracked files, ~176k LOC.

---

## `acp-sdk/` — the SDK that gets installed in customer agents

```
acp-sdk/
├── pyproject.toml          # hatchling package config
├── setup_cython.py         # Cython hardening for binary builds
├── CHANGELOG.md            # SDK release notes
└── acp/
    ├── govern.py           # Public 1-line entry: govern(workflow, "name", bu="...", budget=...)
    ├── guard.py            # ACPGuard — orchestrates all 33 controls per tool call
    ├── config.py           # ACPConfig dataclasses
    ├── auto_wrap.py        # Auto-detects framework and wraps tools
    ├── reporter.py         # Heartbeat reporter to dashboard
    ├── licensing.py        # License client (server + cache + 7-day grace)
    ├── integrity.py        # SHA-256 tamper detection
    ├── agent_registry.py
    ├── cost_tracker.py
    ├── request_context.py
    │
    ├── controls/           # ~40 .py — all 33 active controls + supporting primitives
    │                       # (Q1 loop_guard, Q2 policy_engine, … Q35 data_flow, Q36 mcp_trust)
    │                       # Plus: content_scanner, notifier, swarm, tool_permissions, provenance,
    │                       # rate_limiter, redteam, saga, security
    │
    ├── adapters/           # 10 framework adapters
    │                       # langgraph, crewai, mcp, a2a, azure_ai, bedrock_agentcore, databricks,
    │                       # copilot_studio, microsoft_agent_framework, evoagentx
    │
    ├── iac/                # Admin-API CLI generators per framework
    │                       # bedrock.py, copilot.py, databricks.py
    │
    ├── memory/             # BU-isolated agent memory store
    ├── observability/      # Langfuse callback handler
    ├── q_knowledge/        # ai_guide.md bundled in SDK
    ├── hitl/               # Human-in-the-loop primitives
    ├── plugins/            # Plugin registry
    ├── keys/               # License-server public key bundle
    ├── env.py              # Env-var helpers
    └── errors.py           # ACPViolation hierarchy
└── scanners/               # acp_scanner.py + scan_mcp.py
└── tests/                  # 34 test files (test_guard, test_adapters, test_p2_controls, IaC tests, …)
```

---

## `acp-dashboard/` — operator UI + governance backend

```
acp-dashboard/
├── app.py                  # FastAPI backend (large monolith, all REST routes)
├── db.py                   # SQLAlchemy ORM
├── alembic/versions/       # 50 migrations (head: 050)
├── requirements.txt
├── Dockerfile  Dockerfile.scanner
├── alembic.ini
├── ai_guide.md             # Q's runtime knowledge base
├── ai_schema.yaml          # Q's prompt schema
│
├── frontend/               # React 19 + TypeScript + Vite
│   └── src/pages/          # 48 pages (Agents, Monitor, Audit, Cyber-Risk, Compliance, Mascot, …)
│
├── tests/                  # 42 pytest files
├── alembic/                # DB migrations
├── seed/                   # Seed data (ai_threat_intel.json, sample agents)
├── static/                 # guide.html (Q onboarding walkthrough), images
├── scripts/                # run_canary.py, agent_id_match_diagnose.py, etc.
├── cli/                    # Internal CLI tooling
└── backend/                # Reserved for backend-only modules
│
├── default_policies.py     # 30+ pre-loaded safety policies
├── license_gate.py         # License enforcement on every API call
├── activity_logger.py      # Operator action audit
│
├── audit_chain.py          # Hash-chained audit log
├── audit_signer.py         # RSA-PSS signing of audit batches
│
├── q_*.py                  # Q mascot brain (5 files):
│                           # q_journey.py, q_onboarding_advisor.py, q_smart_interview.py,
│                           # q_smart_synthesizer.py
├── mascot_*.py             # Q's detectors (9 files):
│                           # mascot_control_advisor, mascot_correlator, mascot_evolver,
│                           # mascot_feedback, mascot_genome, mascot_memory,
│                           # mascot_threat_intel(_fetcher / _news_fetcher), mascot_vendor_reputation
├── ai_assistant.py  ai_monitor.py  ai_rogue_detector.py  # Rogue detector + Q chat backend
│
├── cyber_*.py              # Cyber risk + threat impact (4 files)
├── threat_detection.py     # ATLAS-pattern rules engine
├── vuln_ops.py             # AEGIS vuln-scanner integration
├── vuln_scanner/           # Vendored AEGIS scanner
│
├── eu_ai_act.py + eu_ai_act_pack/  # EU AI Act conformance pack generator
├── rbi_free_ai_pack/       # RBI FREE-AI quarterly conformance pack
├── rbi_policy_generator.py # AI-policy doc generator
├── kfs_generator.py        # Key Facts Statement generator
├── dpia_generator.py       # GDPR Article 35 DPIA
├── cert_in_reporter.py     # CERT-In auto-reporting
├── report_generator.py + report_signer.py  # Cross-framework PDF reports
│
├── onboarding_pipeline.py  # Sandbox-verify-then-PR pipeline
├── sandbox_runner.py       # Docker-in-Docker sandbox + 30-probe library
├── patch_bundle.py         # govern() patch generation as PR
├── github_pr.py            # GitHub API helper for PR workflow
│
├── control_names.py        # Q1–Q36 canonical name registry
├── events.py  metrics.py   # Prometheus metrics + WS event bus
└── _pii_redact.py          # PII redaction helper for logs
```

---

## `deploy/` — environment-specific deployment templates

```
deploy/
├── docker-compose.yml      # Reference local stack
├── .env.example
├── README.md
├── aws/                    # AWS App Runner template (apprunner.yaml)
├── azure/                  # Azure Container Apps bicep (aca.bicep)
├── gcp/                    # Cloud Run terraform (cloudrun.tf)
├── dr/                     # DR (cold-Azure) — cloud-init.yaml, azure-dr.tf, runbook.md
├── docker/                 # docker-compose.client.yml (per-customer)
├── give2client/            # Customer-handoff stack
├── one-click/              # Single-command setup script
├── monitoring/             # Grafana + Prometheus stack
├── scanner/                # AEGIS scanner deployment
├── sdk/                    # SDK distribution
└── terraform/              # Generic terraform modules (rarely used directly)
```

---

## `infra/` — reusable infrastructure modules

```
infra/
├── terraform/              # Modular Terraform — databricks/, modules/ (database, cache, networking, kubernetes)
├── helm/                   # Helm chart (legacy — current canonical is /charts/acp/)
├── docker-compose/         # Reference local-dev stacks
└── air-gapped/             # Offline deployment bundle (image-list.txt, package.sh, load.sh)
```

---

## `docs/` — 80+ markdown guides

Notable subdirs:

- `compliance/` — per-framework regulatory mappings (eu-ai-act, gdpr, owasp-llm, nist-ai-rmf, rbi-free-ai)
- `controls/` — control-specific deep-dives
- `framework-guides/` — per-framework integration guides (langgraph, crewai, bedrock, databricks, copilot-studio, azure-ai, ms-agent-framework)
- `enterprise-deployment/` — 8-part deployment playbook (installation → SSO)
- `client-install/` — per-cloud install docs (aws, azure, gcp, on-prem, env-vars, troubleshooting)
- `database/` — schema notes
- `deployment/` — docker, gateway-specific
- `runbooks/` `plans/` `proposals/` `samples/` `images/` `onboarding/`

Top-level highlights: `ACP_Complete_Guide.md`, `architecture.md`, `architecture-diagrams.md`, `acp-35-controls.md`, `how-to-use-q.md`, `dashboard-guide.md`, `getting-started.md`, `production-deployment.md`, `client-onboarding-guide.md`, `scope-d-audit.md`.

DOCX deliverables: `ACP_AEGIS_Platform_Overview`, `ACP_Agent_Integration_Guide`, `ACP_Deployment_Guide_AWS_Azure`, `RBI_FREE-AI_Conformance_Report`.

---

## `scripts/` — demo + ops + verification

| Script | Purpose |
|--------|---------|
| `demo_agent.py` | Credit-card-underwriting demo simulator |
| `banking_demo_agent.py` | 9-agent multi-framework banking fleet |
| `demo_sanity_check.py` | Pre-flight: dashboard /health + license + audit schema + loan-agent up |
| `deploy_check.py` | Pre-deploy: alembic chain + DB + Redis + Docker + Terraform CLI |
| `verify_acp_integration.py` | Scope D verifier — 8-framework end-to-end |
| `e2e_healthcheck.py` | Live e2e verification |
| `bedrock_iac_demo.py`, `copilot_iac_demo.py`, `databricks_iac_demo.py` | Per-framework IaC generation demos |
| `bedrock_agentcore_demo.py`, `copilot_studio_demo.py`, `databricks_mosaic_demo.py`, `msaf_demo_agent.py` | Live framework integration demos |
| `dr-activate.sh`, `dr-backup.sh`, `dr-seed.sh`, `dr-sync-image.sh` | DR operations |
| `cloudflare-flip.sh` | DNS failover |
| `setup-github-protection.sh` | One-shot main-branch protection setup |
| `make_market_playbooks.js`, `md_to_docx.js` | DOCX generation |
| `check_frontend_api.py`, `check_model_schema.py`, `check_probe_paths.py` | Repo consistency checks |
| `build_control_matrix.py` | Generate control × framework × jurisdiction matrix |
| `api_connectivity_check.py` | Network preflight |

---

## Demo content elsewhere

- **`demo/credit-card-copilot/`** — Copilot Studio demo kit, lives on the open feature branch backing PR #29 (not merged to `main` yet). Pattern: `demo/<demo-name>/` for any new demo kits.
- **Loan demo** — entirely in [`mahi80/loanapp`](https://github.com/mahi80/loanapp) (RUNBOOK.md, ACP_Loan_Underwriting_Controls_Flow.pdf, plus the loan-origination agent source).

---

## Quick reference — key file by task

| Task | Key file(s) |
|------|-------------|
| Add governance to any agent | `acp-sdk/acp/govern.py` |
| Understand the per-call governance pipeline | `acp-sdk/acp/guard.py` |
| Configure controls | `acp-sdk/acp/config.py` |
| Add a new framework adapter | `acp-sdk/acp/adapters/` |
| Add a new governance control | `acp-sdk/acp/controls/` (and register Q-number in `acp-dashboard/control_names.py`) |
| Generate IaC for a framework | `acp-sdk/acp/iac/{bedrock,copilot,databricks}.py` |
| Modify dashboard backend | `acp-dashboard/app.py` |
| Modify dashboard frontend | `acp-dashboard/frontend/src/pages/` |
| Change DB schema | `acp-dashboard/db.py` + `acp-dashboard/alembic/versions/` |
| Tune Q's behavior | `acp-dashboard/q_*.py` + `acp-dashboard/mascot_*.py` |
| Edit Q's runtime knowledge | `acp-dashboard/ai_guide.md` |
| Ship a new conformance report | `acp-dashboard/{eu_ai_act_pack,rbi_free_ai_pack}/` + `report_generator.py` |
| Manage licenses | `acp-license-server/app.py` |
| Deploy to AWS / Azure / GCP | `deploy/{aws,azure,gcp}/` |
| Stand up DR | `deploy/dr/` (azure-dr.tf, cloud-init.yaml, runbook.md) |
| Deploy locally | `deploy/docker-compose.yml` or `deploy/one-click/setup.sh` |
| Run pre-flight before a demo | `scripts/demo_sanity_check.py` |
| Run pre-deploy verifier | `scripts/deploy_check.py` |
| Run Scope D verifier | `scripts/verify_acp_integration.py` |
| Run all SDK tests | `cd acp-sdk && pytest` |
| Run dashboard tests | `cd acp-dashboard && pytest` |

---

*Last refreshed: 2026-05-06 (post mahi80/loanapp migration).*
