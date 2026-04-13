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
| **`main`** | Stable, deployed | 22 tables, 24 pages, 85 tests, 6 frameworks, onboarding portal, SSL |
| **`feat/evolution-ui`** | Synced with main | main + evolution engine (24 tables, 25 pages, genetic algorithm) |
| **`feat/onboarding-portal`** | Merged to main | Self-service onboarding, scanners, audit trail |

---

## What Was Built — Session 2 (2026-04-12)

### Phase I: AEGIS Login Page
- AEGIS SVG logo (shield + hexagonal nodes + tagline) on login pages
- D3.js interactive controls visualization (5 frameworks, 14 control areas)
- 60/40 split layout — D3 graph left, login card right
- Light theme (#f5f5f0) matching AEGIS monochrome brand
- Dotted arrows clipped at circle edges
- Error messages for unauthorized access
- Microsoft Enterprise placeholder button
- Google OAuth configured on Azure VM (nip.io redirect)
- Email whitelist (`ALLOWED_EMAILS` env var) — only kmsb80@gmail.com
- Deployed to both acpgovernance.com (AWS) and 20.219.134.205 (Azure)

### Phase J: VM Upgrade + Static IP
- vm-mirofish resized: Standard_B2ms → Standard_B4ms (4 vCPU, 16GB RAM)
- Public IP made static: 20.219.134.205 (won't change on restart)
- All containers survived resize (postgres, redis, acp, niveshai-api)

### Phase K: NiveshAI → ACP Dashboard Live Connection
- NiveshAI agent (20.116.221.81) connected to ACP dashboard (20.219.134.205)
- Audit log jumped from 91 → 132+ entries with live governance data
- Q1 Loop Guard demonstrated blocking (iteration limit exceeded: 18 > 15)
- Tool governance events: judge, verification, supervisor_route, staged_dispatch
- Controls page: responsive CSS fixes (3-column grid, text truncation)

### Phase L: Per-Agent Governance Config (24 Controls)
- `governance_config_json` column on agents table — stores all 24 control params as JSON
- 3 built-in presets: Strict (financial), Moderate (enterprise), Minimal (dev)
- API: `GET /api/governance-presets`, `GET/POST /api/agents/{id}/governance-config`
- Registration form: preset selector + collapsible control groups (Safety, Cost, Compliance, Security)
- Agent detail page: expandable 24-control config viewer with raw JSON
- `govern()` accepts `governance_config` dict for dashboard preset overrides
- Reporter sends governance_config during registration

### Phase M: Agent Code (Unique Identifier)
- `agent_code` column — short, user-chosen, uppercase (e.g., NAV-01, RG-02)
- Unique constraint, indexed, auto-uppercase in form
- Fallback lookup: `get()` tries agent_code if agent_id not found
- Shown as prominent badge on agent detail page
- SDK `govern()` accepts `agent_code` param + `ACP_AGENT_CODE` env var

### Phase N: Agent Repository + Config Template Repository
- **governance_templates** table — reusable config templates
- 3 built-in templates auto-seeded on startup (Strict/Moderate/Minimal)
- Template CRUD API: create, get, update, delete, clone from agent
- Bulk apply: `POST /api/templates/{id}/apply` — apply to multiple agents at once
- Bulk sync: `POST /api/templates/{id}/sync` — re-sync all linked agents
- Agent link/unlink: `POST /api/agents/{id}/link-template/{tmpl_id}`
- **Agent Repository page** — table with search, filters (BU/status/template), multi-select checkboxes, bulk apply/detach
- **Config Templates page** — card grid with create form, clone from agent, view JSON, sync agents, delete
- Sidebar: "Agent Repository" + "Config Templates" under Administration
- Agent detail: template linkage badge with Re-sync and Detach buttons

### Phase O: Self-Service Onboarding Portal
- 5-step wizard: Organization → Agent → Sub-Agents → Governance → Review
- 2-level approval: Developer → BU Head → CIO
- Role-based auth: kmsb80@gmail.com = admin/CIO/BU Head, any user = developer
- Multi-provider git: GitHub, GitLab, Azure DevOps, CodeCommit, Bitbucket
- ACP Scanner auto-runs on repo URL (detects frameworks, integration points)
- AEGIS Vulnerability Scanner (vendored from mahi80/antivirus): 4 modules, 1594 CVE entries
- Vuln report shown in approval UI with severity badges + PDF download
- Criticality levels: STANDARD / HIGH / CRITICAL / SUPER_CRITICAL
- Workflow budget: per-workflow pool, per-million-token pricing, extendable without re-approval
- Immutable audit trail: every action logged (SUBMITTED → SCANNED → VULN_SCANNED → BU_APPROVED → CIO_APPROVED → REGISTERED)
- Budget extension API: `POST /api/agents/{id}/extend-budget`
- Agent Repository page: table with search, filters, multi-select, bulk apply templates
- Config Template Repository: create, clone from agent, bulk sync linked agents

### Phase P: Database Schema + Alembic Migrations 007-010
- Migration 007: governance_config_json, agent_code, linked_template_id + governance_templates
- Migration 008: onboarding_requests table (29 columns)
- Migration 009: git provider fields, scan status, criticality, budget + onboarding_audit_trail table
- Migration 010: vuln scanner fields (vuln_report_json, vuln_summary_json, vuln_pdf_path)
- docker-entrypoint.sh: runs create_all() + Alembic upgrade head
- 21 tables total (main branch)

### Phase P: Comprehensive Documentation
- `docs/controls/README.md` — all 24 controls with params, defaults, examples
- `docs/database/README.md` — pgAdmin connection + SQL queries for traces, audit, compliance
- `docs/onboarding/README.md` — complete guide: scan → apply → register → configure → license
  - License → BU → Process → Agent hierarchy
  - Per-agent vs per-process config explained
  - Scanner, auto_wrap, licensing flow documented
  - How to fill every field in registration form

---

## What Was Built — Session 3 (2026-04-12, continued)

### Phase Q: Full E2E Onboarding Testing
- Complete 5-step onboarding wizard tested with Jindal Steel repo (mahi80/acp/clients/jindal)
- ACP Scanner: 121 Python files scanned, detected LangGraph + Bedrock + MCP frameworks
- AEGIS Vulnerability Scanner: 938 findings, PDF generated and stored in PostgreSQL
- 2-level approval: BU Head → CIO → Agent registered (JSW-04, agent_jindal_steel_advisor_c23846)
- Immutable audit trail: 6 actions (SUBMITTED → SCANNED → VULN_SCANNED → BU_APPROVED → CIO_APPROVED → REGISTERED)
- Agent count: 8 → 9 (JSW-04 added)

### Phase R: Bug Fixes (7)
- getSubAgents() JS selector fix (container #onb-sub-rows matched instead of sub-agent rows)
- DetachedInstanceError fix (audit trail moved inside SQLAlchemy session scope)
- Git URL normalization (_normalize_git_url handles /tree/branch/subdir GitHub URLs)
- Admin role fix for onboarding approvals query (admin wasn't handled, only cio/bu_head)
- AEGIS PDF persistence in PostgreSQL (vuln_pdf_data BYTEA column, regenerate from DB)
- write_pdf BytesIO support (works with both file path and in-memory buffer)
- CSS overflow scroll fix (.content area overflow-y: auto)

### Phase S: Scan/Vuln Report UI
- ACP Scan Report card in approval detail (green border, "Completed" badge)
  - Python files scanned, primary framework, integration points
  - Collapsible: agents found, integration points, findings tables
- AEGIS Vulnerability Report card (severity-aware border color)
  - Severity summary boxes: Critical/High/Medium/Low/Total
  - "Download AEGIS PDF Report" button
  - Collapsible inline findings table (lazy-loaded)
- Compliance Audit Trail timeline (color-coded dots, collapsible)

### Phase T: Scanner Apply + Push
- _apply_and_push(): scans repo → runs acp_apply.py → injects govern() → pushes as branch
- New branch format: acp/govern-{agent_code}
- applied_branch column in onboarding_requests table
- Alembic migration 011 (vuln_pdf_data + applied_branch)

### Phase U: Jindal Steel Deployment
- Deployed from mahi80/acp/clients/jindal as separate Docker service on Azure VM
- Frontend: http://20-219-134-205.nip.io:5173 (login: admin/admin123)
- Backend: port 8001, 184 manufacturing tables, 14+ customers seeded
- ACP governance: 24 controls active (acp_governance_enabled agent=jindal-mfg-intel)
- govern() already integrated in src/app/graph/builder.py:193
- Azure NSG ports 5173+8001 opened

### Phase V: SSL + Custom Domain
- DNS: dashboard.acpgovernance.com → 20.219.134.205 (Route53 A record)
- SSL: Let's Encrypt cert (expires 2026-07-11, auto-renewal via certbot)
- Nginx: Docker container, port 80→301 HTTPS, 443→proxy to :3000, WebSocket support
- HSTS enabled, OAUTH_REDIRECT_BASE updated to https://dashboard.acpgovernance.com

### Phase W: Dockerfile + Scanner Container
- Root Dockerfile: added git to apt-get install
- requirements.txt: added reportlab>=4.0
- Dockerfile.scanner: lightweight image for isolated code scanning

---

## What Was Built — Session 1 (2026-04-11)

### Phase A–H (from previous session)
- RBI FREE-AI (77 sub-controls), NIST AI RMF, UK AI Framework
- NiveshJAI agent (LangGraph, 6 tools, Docker deployment)
- Trace spans + LLM logging (25 columns)
- MCP + A2A protocol governance
- Evolution engine (feat/evolution-ui branch)
- Terraform: Azure + AWS infrastructure
- 45 E2E tests, 85 unit tests, 144/144 frontend-SDK alignment

---

## Live Deployments

| Service | URL | VM |
|---------|-----|-----|
| ACP Dashboard | https://dashboard.acpgovernance.com | azureuser@20.219.134.205 (Standard_B4ms, 4 vCPU, 16GB) |
| ACP Dashboard (HTTP) | http://20-219-134-205.nip.io:3000 | same (redirects to HTTPS) |
| Jindal Steel Frontend | http://20-219-134-205.nip.io:5173 | same (admin/admin123) |
| Jindal Steel Backend | http://20-219-134-205.nip.io:8001 | same |
| NiveshAI Frontend | https://niveshai.itcdirect.net | azureuser@20.116.221.81 |
| NiveshAI Backend | http://20.116.221.81:8000 | same |
| ACP Public Site | https://acpgovernance.com | ec2-user@34.233.166.175 |
| ACP Admin | https://admin.acpgovernance.com | same |
| License Server | https://license.acpgovernance.com | same |

---

## Database Status

22 tables, key data:
- `agents`: 9 (with agent_code, governance_config, linked_template_id)
- `audit_log`: 172+ entries (with query_text, response_summary)
- `trace_spans`: 60+ entries (LLM prompt, response, tokens, cost)
- `compliance_scores`: 31,265
- `control_status`: 216
- `drift_snapshots`: 5,847
- `governance_templates`: 3 built-in (Strict, Moderate, Minimal)
- `onboarding_requests`: 39 columns (agent registration + approval workflow)
- `onboarding_audit_trail`: immutable compliance log (11 columns)

---

## Key Documentation

| File | Purpose |
|------|---------|
| `docs/controls/README.md` | 24 controls — params, defaults, examples |
| `docs/database/README.md` | DB connection + SQL queries |
| `docs/onboarding/README.md` | Complete onboarding: scan → apply → register → license |
| `SESSION_HANDOFF.md` | This file — session continuity |
| `MUST_DO_BEFORE_CLIENT_DELIVERY.md` | Binary build checklist |
| `clients/niveshai/DEMO_SCRIPT.md` | 10-step RBI presentation |

---

## What Was Built — Session 3 (continued, late)

### Phase X: TIER_2 Auto-Approval + Agent Lifecycle
- SDK guard.py: TIER_2 auto-creates dashboard approval + polls for result (POST+poll pattern)
- Agent lifecycle controls: Play/Pause/Stop/Kill buttons on All Agents page
- Kill requires typing "KILL" to confirm (rogue agent safety)
- Heartbeat returns action: stop/pause/kill commands to SDK
- SDK reporter handles SIGTERM (graceful) and SIGKILL (force) based on dashboard command
- Agent status flow: running → paused → running | running → stopping → stopped | running → killed

### Phase Y: Sidebar Reorganization + Agent Dedup
- Removed "Agent Repository" (merged search/filters/bulk-apply into All Agents)
- Removed "+ Add Agent" (all agents should go through onboarding)
- New sidebar sections: Agent Mgmt → Governance → Monitoring → Onboarding → Analytics → Admin
- Agent dedup: name+bu check on both /register and /heartbeat (prevents 15→44 explosion)
- Cleaned DB to 2 agents: NAV-01 (niveshai-advisor) + JMI-01 (jindal-mfg-intel)
- Sub-agents set: NiveshAI 6 tools, Jindal 5 nodes

### Phase Z: SSL OAuth Fix + React Build
- ProxyHeadersMiddleware added (fixes Google OAuth CSRF state mismatch on HTTPS)
- AEGIS vuln severity counts fixed (by_severity.CRITICAL vs flat .critical)
- React 19 frontend builds successfully: 20 pages, 18 API hooks, 2.9MB SPA
- TypeScript fixes: src/types.ts re-exports, JSX namespace, tsconfig deprecation
- React 19 SPA wired: FastAPI mount + SPA catch-all + session auth fallback

---

## What Was Built — Session 4 (2026-04-12, React + License)

### Phase AA: React 19 SPA Activation
- Docker multi-stage build: node:20-alpine (npm build) → python:3.12-slim (serve from FastAPI)
- SPA assets mounted at `/assets`, catch-all route serves `index.html` for all React routes
- Session-based OAuth: browser cookie shared between HTMX (`/`) and React (`/agents`, `/onboard`, etc.)
- `require_api_key` fallback: session-authenticated users bypass API key check (React browser requests)
- 401 interceptor removed (was causing redirect loop with API-key endpoints)
- Ant Design theme matched to HTMX: `#6366f1` accent, Inter font, matching colors
- Both HTMX and React SPA coexist on same port 3000

### Phase AB: 15 HTMX Features Ported to React
- Agent Play/Pause/Stop/Kill buttons (table column + drawer)
- Sub-agent WorkflowFlow visualization (colored nodes + arrows)
- Search/filter bar (text + status + BU) + bulk template apply with checkbox selection
- KillConfirmModal ("type KILL" to confirm, Ant Design Modal)
- Scan report card (collapsible: frameworks, agents, integration points)
- AEGIS vuln report card (severity boxes, PDF download)
- Audit trail timeline (Ant Design Timeline, color-coded)
- 5-step OnboardAgent wizard (Organization → Agent → Sub-Agents → Governance → Review)
- Approvals: Segmented filter tabs (All/Pending/Approved/Rejected) + tier-colored borders
- ReviewQueue: star rating, Approve/Flag Override buttons, comment + override forms
- Sidebar reorg: removed "+ Add Agent", added ONBOARDING section
- Process cards: 3-column card grid with BU filter + status dots
- Agent dedup 409 error handling
- Agent card click → enhanced drawer (governance config, template linkage)

### Phase AC: Enterprise License Activation
- `POST /api/license/activate` endpoint: validates key with license server, caches result
- React License.tsx: validity border (green/red), urgency-colored days remaining
- Usage progress bar with thresholds (green <70%, yellow 70-90%, red >90%)
- License Security card: RSA-4096 Signing + AES-256-GCM Encryption + HMAC-SHA512 Integrity
- Activate License section: input + button, shows success/error toast

### Phase AD: New Files Created
- `frontend/src/pages/OnboardAgent.tsx` — 5-step onboarding wizard
- `frontend/src/pages/OnboardingApprovals.tsx` — scan/vuln reports, audit trail, approvals
- `frontend/src/api/hooks/useOnboarding.ts` — 7 hooks (submit, list, approve, PDF download)
- `frontend/src/api/hooks/useTemplates.ts` — 4 hooks (list, apply, link, unlink)
- `frontend/src/api/hooks/useFeedback.ts` — review feedback submission
- `frontend/src/components/KillConfirmModal.tsx` — "Type KILL" confirmation
- `frontend/src/components/WorkflowFlow.tsx` — sub-agent flow visualization

---

## What Was Built — Session 4 (continued, CISO Security)

### Phase AE: HTMX Removal
- Deleted all 32 Jinja2 templates + style.css (-6,664 lines)
- Removed 28 /partials/* routes from app.py
- Created React Login.tsx with D3 force-directed controls visualization + OAuth
- GET / and GET /login now serve React SPA
- Removed jinja2 from requirements.txt

### Phase AF: CISO-Grade Security Controls
- **Q25 PII/DLP Scanner** (`pii_scanner.py`): Aadhaar, PAN, CC (Luhn), SSN, UK NI, IBAN, email, phone, API keys. Block/redact/log modes
- **Q26 Data Residency** (`data_residency.py`): RBI/GDPR/UK DPA region enforcement. India agent blocked from EU endpoints
- **Q27 Incident Escalation** (`incident_manager.py`): P1-P4 severity, SLA timers (5min/30min/4hr/24hr), Slack/Teams/email

### Phase AG: CISO Dashboard Pages (5 new, 27 total)
- DLP Dashboard (`/dlp`): PII detection stats, violations table
- Incident Management (`/incidents`): P1 alerts, SLA countdown, MTTR
- AI System Registry (`/ai-registry`): EU AI Act Article 13 model cards
- Regulatory Reports (`/reports`): One-click Word export for all 6 frameworks
- DPIA Wizard (`/dpia`): GDPR Article 35 — 5-step assessment with DPO sign-off

### Phase AH: Regulatory Report Generator (Word Export)
- `report_generator.py`: python-docx generates branded AEGIS Word documents
- 6 framework templates: RBI FREE-AI, EU AI Act, GDPR, OWASP, NIST, UK
- Agent-wise compliance sections with audit summary per agent
- Controls-to-regulation mapping tables (Q1-Q27 mapped)
- Sign-off page (CISO, DPO, Compliance Officer, BU Head)
- POST /api/reports/generate — returns .docx blob download

### Phase AI: UI Polish
- Sidebar scrolls independently (not with page content)
- Collapse toggle moved from bottom to top-right of AEGIS header
- Menu items: 36px compact, 8px rounded, indigo selected state
- Thin scrollbars (4px) appear only on hover
- Natural Language Policy Generator (CIO types English → LLM creates patterns)
- Logout button next to user avatar

### Phase AJ: Documentation
- README updated: 27 controls, 30 pages, all security features
- Word document: `docs/ACP_AEGIS_Platform_Overview.docx` (8-page CISO product overview)
- Milestone tag: `v1.0-milestone1` on both branches

### Phase AK: Comprehensive Activity Logger
- `activity_log` PostgreSQL table (migration 012): immutable, append-only, WHO/WHAT/WHEN/WHERE
- `activity_logger.py`: log_activity() utility + structured JSON stdout for SIEM/ELK
- Instrumented: DELETE, STOP, PAUSE, KILL, RESUME, LICENSE_ACTIVATE
- React ActivityLog page (`/activity-log`): filtered, paginated, CSV export
- API: `GET /api/activity-log`, `GET /api/activity-log/export?format=csv`

### Phase AL: VulnOps — Continuous Vulnerability Management (Mythos-ready)
- `vuln_ops.py`: scheduled repo re-scanning + 24 runtime CVE exploit patterns
- React VulnOps page (`/vulnops`): severity breakdown, per-agent findings, re-scan button
- APIs: `GET /api/vulnops/stats`, `POST /api/vulnops/scan`, `GET /api/vulnops/patterns`
- Live data: 1 agent scanned, 938 findings, 78 critical

### Phase AM: Antivirus-Grade Supply Chain Protection
- `behavioral_scanner.py`: sandbox import analyzer (network, env, process, filesystem interception)
- `quarantine.py`: auto-quarantine system (pause + CRITICAL log + P1 incident + CISO notify)
- `package_monitor.py`: Levenshtein typosquats (50+ packages), SHA-256 hash baseline, tamper detection
- `content_scanner.py`: upgraded to 3-layer threat engine (signature + heuristic + context scoring)
- APIs: quarantine status/release, typosquat detection

---

## Database Status

- **12 Alembic migrations** (001-012), unbroken chain
- **Tables**: agents, approvals, audit_log, reviews, sessions, evaluations, global_policies, content_violations, notification_config, processes, control_status, compliance_score, drift_snapshot, memory, redteam_run, rbi_compliance_item, trace_span, api_access_log, governance_templates, onboarding_requests, onboarding_audit_trail, **activity_log** (NEW)
- **22 tables total**

## Platform Stats

| Component | Count |
|-----------|-------|
| React Pages | 30 |
| SDK Control Files | 33 |
| Vuln Scanner Modules | 6 |
| Alembic Migrations | 12 |
| Terraform Configs | 7 (AWS x2, Azure x2, GCP, Databricks, On-Prem) |
| Runtime CVE Patterns | 24 |
| PII Detection Types | 15+ |
| Regulatory Frameworks | 6 |
| Protocol Adapters | 9 |

---

## TODO — Next Session

1. ~~React 19 Dashboard Activation~~ ✅ DONE
2. ~~Enterprise license activation~~ ✅ DONE
3. ~~HTMX removal~~ ✅ DONE
4. ~~CISO security controls (Q25-Q27)~~ ✅ DONE
5. ~~Regulatory report Word export~~ ✅ DONE
6. ~~Activity logger~~ ✅ DONE
7. ~~VulnOps continuous scanning~~ ✅ DONE
8. ~~Antivirus-grade supply chain protection~~ ✅ DONE
9. **Generate fresh license** from admin.acpgovernance.com for dashboard VM fingerprint
10. **RBAC middleware** — role-based endpoint access control (Admin, CISO, DPO, Auditor)
11. **Session security hardening** — rate limiting, session timeout, CSRF, IP whitelist
12. **Encryption upgrade** — Replace XOR with Fernet/AES-256 for token storage
10. **Client delivery prep** (MUST_DO_BEFORE_CLIENT_DELIVERY.md)
11. **Patent filing** (3 innovations)
