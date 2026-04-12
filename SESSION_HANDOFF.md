# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-12 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status | What's on it |
|--------|--------|-------------|
| **`main`** | Stable, deployed | 21 tables, 24 pages, 85 tests, 6 frameworks, onboarding portal |
| **`feat/evolution-ui`** | Synced with main | main + evolution engine (23 tables, 25 pages, genetic algorithm) |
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
| ACP Dashboard | http://20-219-134-205.nip.io:3000 | azureuser@20.219.134.205 (Standard_B4ms, 4 vCPU, 16GB) |
| NiveshAI Frontend | https://niveshai.itcdirect.net | azureuser@20.116.221.81 |
| NiveshAI Backend | http://20.116.221.81:8000 | same |
| ACP Public Site | https://acpgovernance.com | ec2-user@34.233.166.175 |
| ACP Admin | https://admin.acpgovernance.com | same |
| License Server | https://license.acpgovernance.com | same |

---

## Database Status

21 tables, key data:
- `agents`: 8 (with agent_code, governance_config, linked_template_id)
- `audit_log`: 132+ entries (with query_text, response_summary)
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

## TODO — Next Session

1. **Full onboarding flow testing** (end-to-end)
   - Developer submits onboarding request with repo URL
   - Scanner + vuln scanner auto-runs
   - BU Head reviews scan report + vuln report → approves
   - CIO reviews → approves → agent registered
   - Verify audit trail, setup instructions, PDF download

2. **Test with shared accounts**
   - hemantrawat246@gmail.com (full admin access)
   - vivek.slaria@oneorg.ai (full admin access, Google Workspace)

3. **Test scanner with real repos**
   - Point at mahi80/rbi or NiveshAI repo
   - Verify framework detection + vuln findings

4. **NiveshAI UI testing**
   - SQL injection, prompt injection from chat UI
   - Verify blocked events in dashboard audit log

5. **Evolution branch** — test or merge to main

6. **Client delivery prep** (MUST_DO_BEFORE_CLIENT_DELIVERY.md)
   - Binary-hardened SDK wheel
   - Remove source code for guard/licensing

7. **Patent filing** (3 innovations)
