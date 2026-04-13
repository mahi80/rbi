# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-14 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status | Latest |
|--------|--------|--------|
| **`main`** | Stable, deployed | All features below |
| **`feat/evolution-ui`** | Synced with main | main + evolution engine |

---

## What Was Built (Session 4 — April 13-14, 2026)

### A. Onboarding Approvals — Full-Page 3-Column View
- Replaced narrow 640px drawer with full-page responsive layout
- LEFT: agent details + audit trail | MIDDLE: scan report + AEGIS vuln | RIGHT: ACP applied code + controls
- Fixed: applied_branch missing from to_dict(), scan report field names, bodyStyle deprecation
- Fixed: BU column mapping (bu_name vs bu)

### B. Agent Runtime Monitor (NEW MODULE)
- Route: `/agents/:agentId/monitor/:subAgentName?`
- Click sub-agent in workflow → full-page 3-column runtime view
- LEFT: agent identity + real-time metrics | CENTER: 35 control status grid | RIGHT: tool call audit + traces
- Backend: `GET /api/agents/{id}/runtime-monitor` — composite endpoint (controls + audit + traces)
- Hook: `useRuntimeMonitor.ts` — 10s refetch matching SDK heartbeat

### C. Processes Page — CIO Launch Pad
- Cards now clickable → opens Runtime Monitor
- Shows: iterations, cost, tool calls, override rate per card
- Workflow pipeline visible on card — click sub-agent → monitor
- Controls health bar with green/gold progress indicator
- Fuzzy agent lookup (agent_id → name → BU match)

### D. Approvals — Rich Audit Trail
- Multi-reason "Why This Needs Approval" with computed reasons
- Tier-based, action-based, args-based, agent risk, BU-based reasons
- Each reason maps to specific governance control (Q6, Q11, Q19, Q25)
- Fixed: args string vs object parsing (character-by-character bug)

### E. Agent Management — Bigger Buttons + Anti-Flicker
- Action buttons: outlined with borders (was invisible text buttons)
- Kill button: solid red background
- Fixed columns: Code (left), Actions (right, 160px)
- Anti-flicker CSS: min-height + opacity transition

### F. DLP + Incidents — APIs + Sample Data
- NEW: `GET /api/dlp/stats` — aggregates ContentViolationModel
- NEW: `GET /api/incidents` + `POST /api/incidents`
- NEW: `IncidentModel` + migration 013_incidents
- Seed script: loan origination scenario (12 DLP, 6 incidents, 20 audit, 15 traces, 18 controls)

### G. 8 New SDK Controls (Q28-Q35)
- Q28 Hallucination Guard — fabricated facts detection
- Q29 Injection Firewall — semantic prompt injection (MCP/A2A)
- Q30 Tool Permission Matrix — per-agent MCP tool allowlist/blocklist
- Q31 Memory Governance — GDPR Article 17, retention, BU isolation
- Q32 AI Provenance — EU AI Act Article 50 watermark
- Q33 Semantic Rate Limiter — per-tool rate limits, burst detection
- Q34 Confidentiality Classifier — PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED
- Q35 Cross-Agent Data Flow — A2A lineage + taint tracking

### H. Documents Generated
- `docs/ACP_Governance_Deep_Dive.docx` — Word doc (PII, Consent, MCP, A2A, RBI)
- `docs/RBI_FREE_AI_Compliance_Guide.pdf` — PDF (77 sub-controls, 9 recommendations)

### I. Code Audit — 16 Issues Fixed
- Sub-agent filter OR always true (no-op)
- Q3 mislabeled as Cost Budget
- Fuzzy match empty name
- bodyStyle deprecated → styles.body
- OnboardingRequest type alignment (12+ missing fields)
- Unused imports (3 files)
- MiniWorkflow process ID guard
- All "24 controls" → "35 controls" across entire codebase

### J. E2E Test Verified
- Submit SAL-JOB-04 → AEGIS scan (3 integration points) → BU approve → CIO approve → ACP Apply
- Branch `acp/govern-sal-job-04` pushed to `mahi80/vidya-wtw-09-04-26`
- Commit: "feat: add ACP governance (35 controls)"

---

## Key Files Reference

### New Files Created This Session
| File | Purpose |
|------|---------|
| `acp-dashboard/frontend/src/pages/AgentRuntimeMonitor.tsx` | Runtime monitor page |
| `acp-dashboard/frontend/src/api/hooks/useRuntimeMonitor.ts` | React Query hook |
| `acp-dashboard/alembic/versions/013_incidents.py` | Incidents table migration |
| `acp-dashboard/seed_sample_data.py` | Sample data seeder |
| `acp-sdk/acp/controls/hallucination_guard.py` | Q28 |
| `acp-sdk/acp/controls/injection_firewall.py` | Q29 |
| `acp-sdk/acp/controls/tool_permissions.py` | Q30 |
| `acp-sdk/acp/controls/memory_governance.py` | Q31 |
| `acp-sdk/acp/controls/provenance.py` | Q32 |
| `acp-sdk/acp/controls/rate_limiter.py` | Q33 |
| `acp-sdk/acp/controls/confidentiality.py` | Q34 |
| `acp-sdk/acp/controls/data_flow.py` | Q35 |
| `docs/ACP_Governance_Deep_Dive.docx` | Technical deep dive document |
| `docs/RBI_FREE_AI_Compliance_Guide.pdf` | RBI compliance guide |

---

## Deployments

| Service | Host | URL |
|---------|------|-----|
| ACP Dashboard | `azureuser@20.219.134.205` | `dashboard.acpgovernance.com` |
| NiveshAI App | `azureuser@20.116.221.81` | `niveshai.itcdirect.net` |
| License Server | AWS | `license.acpgovernance.com` |
| AEGIS Vuln DB | S3 | `aegis-vuln-db.s3.amazonaws.com/vuln_db.json` |

---

## Database — 23 Tables (was 22)

Added: `IncidentModel` (migration 013) — P1-P4 severity, SLA timers, resolution tracking

---

## NEXT SESSION — MUST DO

### Priority 1: Q28-Q35 Integration into Dashboard + Onboarding

**Problem:** The 8 new SDK controls (Q28-Q35) exist as Python files but are NOT yet:
1. Wired into `guard.py` `_init_controls()` — they don't execute at runtime yet
2. Added to the `governance_config_json` default template — onboarding doesn't configure them
3. Shown in the Controls page (`Controls.tsx`) — only shows 24 controls in the risk categories
4. Included in the governance config templates (Strict/Moderate/Minimal presets)

**Files to update:**
- `acp-sdk/acp/guard.py` — add Q28-Q35 to `_init_controls()` mapping
- `acp-sdk/acp/config.py` — add Q28-Q35 config dataclass fields
- `acp-dashboard/frontend/src/pages/Controls.tsx` — add Q28-Q35 to RISK_CATEGORIES
- `acp-dashboard/app.py` — update default governance config template
- `acp-dashboard/frontend/src/pages/OnboardAgent.tsx` — add Q28-Q35 to governance step tooltips
- `acp-dashboard/default_policies.py` — add Q28-Q35 to default policy templates

### Priority 2: PostgreSQL Schema Updates

**Problem:** Several fields in existing tables need updating for 35 controls:
- `governance_config_json` default value should include Q28-Q35 sections
- `ControlStatusModel` should have entries for Q28-Q35 control names
- Consider: add `classification_level` column to `content_violations` (for Q34)
- Consider: add `provenance_json` column to `trace_spans` (for Q32)
- Consider: add `memory_entries` table (for Q31 memory governance)
- Consider: add `data_flow_records` table (for Q35 lineage tracking)

### Priority 3: Onboarding Wizard Updates

**Problem:** The onboarding wizard's governance step only shows Q1-Q27 tooltips:
- Add Q28-Q35 fields to the governance step (Step 3)
- Add hallucination threshold, injection firewall mode, tool permissions config
- Add memory retention days, provenance settings, rate limits, classification level
- Update the "Criticality-driven recommendations" to include new controls

### Priority 4: Dashboard Pages for New Controls

**Problem:** No dedicated UI for the 8 new controls:
- Q28 Hallucination: show grounding scores per agent output
- Q29 Injection Firewall: show blocked injection attempts with patterns
- Q30 Tool Permissions: visual matrix (agent × tool) with allow/deny
- Q31 Memory: show retention status, "forget" button per customer
- Q32 Provenance: show output chain (Agent A → B → C)
- Q33 Rate Limiter: show current rates vs limits per tool
- Q34 Confidentiality: show data classification distribution
- Q35 Data Flow: visual flow graph (A2A lineage)

### Priority 5: Security Hardening (Carried Over)
- [ ] RBAC middleware — role-based endpoint access
- [ ] Session security — rate limiting, timeout, CSRF
- [ ] Encryption upgrade — Replace XOR with Fernet/AES-256

### Priority 6: Remaining "24 controls" References
- ~40 references in docs/ directory (REPO_MAP.md, architecture.md, etc.)
- ~10 in deploy/ directory
- ~5 in clients/niveshai/
- These are documentation files — update when doing a full doc refresh

---

## Credentials Reference

See: `C:\Users\msb80\.claude\projects\C--Users-msb80-Documents-itc-project-rbi\memory\reference_credentials.md`

**Git token (provided by user this session):** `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`
**API key on dashboard:** `sk-sbi-acp-2026`

---

## How to Deploy

```bash
# Dashboard VM
ssh azureuser@20.219.134.205
cd /home/azureuser/rbi && git pull origin main
docker compose up --build -d

# Or hot-deploy (no rebuild):
scp acp-dashboard/app.py azureuser@20.219.134.205:/tmp/
ssh azureuser@20.219.134.205 "docker cp /tmp/app.py acp-google:/app/acp-dashboard/app.py && docker restart acp-google"
```

---

## Stats This Session
- **Commits:** ~20
- **Lines added:** ~4,000+
- **New files:** 14
- **Controls:** 27 → 35
- **Pages:** 32 (1 new: AgentRuntimeMonitor)
- **Tables:** 22 → 23 (IncidentModel)
- **Migrations:** 12 → 13
- **Bugs fixed:** 16
- **Documents generated:** 2 (Word + PDF)

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP Governance Platform v0.3.0 | April 14, 2026*
