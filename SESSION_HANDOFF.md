# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-13 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status | What's on it |
|--------|--------|-------------|
| **`main`** | Stable, deployed | 22 tables, 31 pages, 85 tests, 6 frameworks, full onboarding + apply |
| **`feat/evolution-ui`** | Synced with main | main + evolution engine (genetic algorithm, A/B testing) |

**Latest commit**: `b7d7bb5` — post-apply notifications + applied code visibility + README docs

---

## Architecture Overview

```
mahi80/rbi/
├── acp-sdk/                    # 27 governance controls + 9 protocol adapters
│   ├── acp/controls/           # Q1-Q27 (loop_guard, content_scanner, pii_scanner, data_residency, incident_manager, etc.)
│   ├── acp/adapters/           # LangGraph, CrewAI, MCP, A2A, Azure AI, Bedrock, Databricks, Copilot, OpenAI
│   └── tests/                  # 40 SDK tests
├── acp-dashboard/              # FastAPI backend + React 19 frontend
│   ├── app.py                  # ~4650 lines — ALL API endpoints, OAuth, onboarding, git APIs, reports
│   ├── db.py                   # 22 SQLAlchemy models
│   ├── activity_logger.py      # Immutable PostgreSQL activity log
│   ├── report_generator.py     # Word doc generation (6 regulatory frameworks)
│   ├── vuln_ops.py             # Continuous vulnerability management
│   ├── vuln_scanner/           # Behavioral sandbox, quarantine, package monitor
│   ├── frontend/src/           # React 19 SPA
│   │   ├── App.tsx             # 31 routes, lazy-loaded
│   │   ├── layouts/DashboardLayout.tsx  # Sidebar + top bar + org logo
│   │   ├── pages/              # 31 page components
│   │   ├── store/              # Zustand WebSocket store
│   │   └── api/                # TanStack Query hooks + Axios client
│   └── alembic/                # 12 DB migrations (latest: 012_activity_log)
├── acp-license-server/         # RSA-4096 license generation (NOT shared with clients)
├── acp-evolve/                 # Genetic algorithm evolution (feat/evolution-ui branch)
├── clients/niveshai/           # Reference implementation (NiveshJAI investment advisor)
├── Dockerfile                  # Multi-stage: node:20-alpine + python:3.12-slim
└── docker-compose.yml          # Dashboard + PostgreSQL + Redis
```

---

## Deployments

| Service | Host | URL |
|---------|------|-----|
| ACP Dashboard | `azureuser@20.219.134.205` | `http://20-219-134-205.nip.io:3000` |
| NiveshAI App | `azureuser@20.116.221.81` | `https://niveshai.itcdirect.net` |
| License Server | AWS | `https://license.acpgovernance.com` |
| Admin Dashboard | AWS | `https://admin.acpgovernance.com` |
| AEGIS Vuln DB | S3 | `https://aegis-vuln-db.s3.amazonaws.com/vuln_db.json` |

---

## What Was Built (Session 3 — April 12-13, 2026)

### A. React 19 SPA — Complete HTMX Replacement
- 31 pages, Ant Design 6, TanStack React Query, Zustand WebSocket, React Router v7
- OAuth (Google/Microsoft) with session auth + API key fallback
- Docker multi-stage build, SPA catch-all route for client-side routing

### B. Enterprise Onboarding Wizard (`/onboard`)
- 4-step: Organization → Agent Details + GitHub Repo Browser → Governance → Review
- GitHub integration: enter token → browse repos → select branch → browse folders
- Auto-generates agent code (`BU_PREFIX-PROC_PREFIX-SEQ`) and agent name
- Framework auto-detected by scanner (no manual dropdown needed)
- Vuln scan runs on submit, ACP apply runs on CIO approve

### C. Onboarding Approvals (`/onboarding`)
- Filter tabs: All / Pending BU / Pending CIO / Approved / Rejected
- Detail drawer: agent info, scan report, AEGIS vuln report (severity boxes + PDF), audit trail timeline
- "ACP Governance Applied" collapsible section: branch name, injected govern() code, files modified, GitHub link
- CIO approve success modal: branch name + "View on GitHub" button

### D. Organization Management (`/organization`)
- Org profile with logo upload (base64), BU CRUD (cost center, budget, currency, data region)
- Process CRUD per BU (owner email, default risk, budget per agent, sub-processes)
- Activate/Deactivate toggle (soft delete), only active items in onboarding dropdowns

### E. AEGIS Vulnerability Scanner
- 1594 CVEs, 7 scan modules, 3-layer threat engine
- S3 auto-update every 4 hours via GitHub Actions
- Typosquat detection, package integrity, auto-quarantine

### F. CISO Security Controls (Q25-Q27)
- Q25 PII/DLP: Multi-jurisdiction (Aadhaar, PAN, SSN, UK NI, IBAN, credit card Luhn)
- Q26 Data Residency: RBI/GDPR/UK DPA region enforcement
- Q27 Incident Escalation: P1-P4, SLA timers, Slack/Teams/email webhooks

### G. Regulatory Reports
- Word doc export for 6 frameworks (RBI FREE-AI, EU AI Act, GDPR, OWASP, NIST, UK AI)
- Agent-wise compliance sections, sign-off page

### H. ACP Apply (verified E2E)
- CIO approve → clone repo → scan integration points → inject govern() → push branch
- Tested on `mahi80/vidya-wtw-09-04-26`: branch `acp/govern-sal-job-01` created

---

## All 31 Pages

| # | Route | Page | Section |
|---|-------|------|---------|
| 1 | `/` | Overview | Overview |
| 2 | `/organization` | Register Organization | Administration |
| 3 | `/policies` | Global Policies | Administration |
| 4 | `/notifications` | Notifications | Administration |
| 5 | `/license` | License Activation | Administration |
| 6 | `/client-view` | Client View | Administration |
| 7 | `/agents` | Agent Management | Agent Management |
| 8 | `/agents/add` | Add Agent | Agent Management |
| 9 | `/processes` | Processes | Agent Management |
| 10 | `/approvals` | Approvals | Governance |
| 11 | `/review` | Review Queue | Governance |
| 12 | `/onboard` | Onboard Agent (4-step wizard) | Onboarding |
| 13 | `/onboarding` | Onboarding Approvals | Onboarding |
| 14 | `/controls` | 27 Controls | Monitoring |
| 15 | `/audit` | Audit Log | Monitoring |
| 16 | `/traces` | Traces | Monitoring |
| 17 | `/cost` | Cost Center | Monitoring |
| 18 | `/drift` | Drift Monitor | Monitoring |
| 19 | `/compliance` | Compliance | Monitoring |
| 20 | `/redteam` | Red Team | Monitoring |
| 21 | `/activity-log` | Activity Log | Monitoring |
| 22 | `/dlp` | DLP / PII Scanner | Security |
| 23 | `/incidents` | Incidents | Security |
| 24 | `/ai-registry` | AI Registry | Security |
| 25 | `/vulnops` | VulnOps | Security |
| 26 | `/reports` | Regulatory Reports | Regulatory |
| 27 | `/dpia` | DPIA Wizard | Regulatory |
| 28 | `/sessions` | Sessions | Analytics |
| 29 | `/evaluations` | Evaluations | Analytics |
| 30 | `/memory` | Memory | Analytics |
| 31 | `/login` | Login (OAuth) | — |

---

## Database — 22 Tables

`AgentModel`, `GovernanceTemplateModel`, `OnboardingRequestModel`, `OnboardingAuditTrailModel`, `ApprovalModel`, `AuditModel`, `ApiAccessModel`, `ActivityLogModel`, `ReviewModel`, `SessionModel`, `EvaluationModel`, `GlobalPolicyModel`, `ContentViolationModel`, `NotificationConfigModel`, `ProcessModel`, `ControlStatusModel`, `ComplianceScoreModel`, `RBIComplianceItemModel`, `DriftSnapshotModel`, `MemoryModel`, `RedTeamRunModel`, `TraceSpanModel`

---

## Key API Endpoints (app.py)

| Endpoint | Method | What |
|----------|--------|------|
| `/api/agents` | GET/POST | Agent CRUD |
| `/api/agents/{id}/control` | POST | Play/pause/stop/kill |
| `/api/onboarding/submit` | POST | Submit onboarding (triggers AEGIS scan) |
| `/api/onboarding/requests` | GET | List onboarding requests |
| `/api/onboarding/{id}/approve` | POST | BU/CIO approve (CIO triggers ACP apply) |
| `/api/onboarding/{id}/reject` | POST | Reject request |
| `/api/onboarding/suggest-code` | POST | Auto-generate agent code |
| `/api/enterprise/config` | GET/POST | Org config (BU, processes, logo) |
| `/api/git/repos` | POST | List GitHub repos (token auth) |
| `/api/git/branches` | POST | List branches for repo |
| `/api/git/dirs` | POST | Browse directory tree |
| `/api/vulnops/scan` | POST | Trigger vuln scan |
| `/api/reports/generate` | POST | Generate Word report |
| `/api/activity-log` | GET | Query activity log |
| `/api/license/activate` | POST | Activate enterprise license |

---

## Bugs Fixed (This Session)

1. Blank onboarding page — stale dist cache with duplicate JS chunks
2. DriftMonitor crash — @ant-design/charts v2 Line component incompatible (React error #310)
3. Agent drawer not opening — rowSelection blocks onRow click
4. Pending CIO filter empty — status mismatch (BU_APPROVED vs PENDING_CIO_APPROVAL)
5. Audit trail empty — field name mismatch (.trail vs .audit_trail, actor vs actor_email)
6. `e.map is not a function` — useAuditTrail returned object not array on error
7. suggest-code route collision — FastAPI matched as `{req_id}`, moved route before param
8. Browse Repositories button not showing — form.getFieldValue timing (used state instead)
9. Folder browser not auto-navigating — added loadDirs() function on folder click
10. HTMX/React 401 redirect loop — session auth fallback in require_api_key
11. Vuln scan failed for tree URLs — normalize clone URL + subdir extraction

---

## Pending / Next Steps

### Priority 1 — Security Hardening
- [ ] **RBAC middleware** — Role-based endpoint access (admin / bu-head / cio / developer roles)
- [ ] **Session security** — Rate limiting, session timeout, CSRF protection, IP whitelist
- [ ] **Encryption upgrade** — Replace XOR cipher with Fernet/AES-256 for stored API keys

### Priority 2 — Testing
- [ ] **Fresh E2E test** — Submit onboarding → BU approve → CIO approve → verify GitHub branch
- [ ] **License activation** — Generate fresh license from admin.acpgovernance.com for dashboard VM
- [ ] **Button-by-button UI test** — All 31 pages, every drawer, every filter tab

### Priority 3 — Enhancements
- [ ] **Email notifications** — SMTP integration for approval workflows
- [ ] **Audit CSV export** — Download for compliance officers / regulators
- [ ] **Dashboard KPI cards** — Real-time metrics on Overview page (agents governed, threats blocked)
- [ ] **Multi-tenant isolation** — Org-level data separation for SaaS mode
- [ ] **SSO/SAML** — Enterprise SSO beyond Google/Microsoft OAuth

### Priority 4 — Evolution Engine (feat/evolution-ui)
- [ ] **Genetic algorithm** — Control parameter optimization via fitness evaluation
- [ ] **A/B testing** — Compare control configurations across agent cohorts
- [ ] **Evolution dashboard page** — Already scaffolded on feat/evolution-ui branch

---

## Credentials Reference

See memory file: `C:\Users\msb80\.claude\projects\C--Users-msb80-Documents-itc-project-rbi\memory\reference_credentials.md`

---

## How to Deploy

```bash
# Dashboard VM
ssh azureuser@20.219.134.205
cd /home/azureuser/rbi && git pull origin main
docker compose up --build -d

# Local dev
cd acp-dashboard
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
python app.py
```

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP Governance Platform | Last session: April 13, 2026*
