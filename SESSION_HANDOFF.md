# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-11 | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
Continue with: rigorous testing from NiveshAI UI, or work on evolution branch.
```

---

## Branches

| Branch | Status | What's on it |
|--------|--------|-------------|
| **`main`** | Stable, deployed | 18 tables, 20 pages, 85 tests, 6 frameworks, all proven |
| **`feat/evolution-ui`** | Testing | main + evolution engine (20 tables, 21 pages, genetic algorithm) |

---

## What Was Built This Session

### Phase A: RBI FREE-AI Compliance
- Added `RBI_FREE_AI` as 4th compliance framework (9 recs, 77 sub-controls)
- 77 sub-control interactive checklist with evidence + owner + auditor export
- Pre-deployment approval gate (10-item risk assessment, Rec 17)
- Consumer complaint tracking (Rec 18)
- AI disclosure generator (Rec 25, 6 sections)
- 8 process templates (board oversight, ethics committee, training, product approval, RBI notification, grievance, fair treatment, BCP test)
- RBI compliance report endpoint (inventory + incidents + audit)

### Phase B: US NIST + UK AI Frameworks
- Added `NIST_AI_RMF` (7 requirements) and `UK_AI_FRAMEWORK` (5 principles)
- Dashboard: 6 score circles (2 rows of 3), 6 columns in control mapping table
- Frontend-SDK alignment verified: 144/144 checks pass

### Phase C: NiveshJAI Agent
- Built clean LangGraph investment advisory agent (6 tools)
- Scanner detected integration point → acp-apply auto-inserted govern()
- Docker deployment: niveshai-api + acp-dashboard + postgres + redis
- 45 E2E tests (SQL injection, content scanner, RBI, consumer protection, fairness, red team)
- Demo script for RBI presentation (10 steps)
- Generated SBI license: `ACP-ENT-SBI-939cc34f`

### Phase D: Trace Spans + LLM Logging
- `trace_spans` table (25 columns) — stores every LLM prompt, response, model, tokens, cost
- Trace tree API with parent-child spans
- Traces page in React dashboard (21st page on evolution branch)
- Reporter flushes traces every heartbeat

### Phase E: audit_log Enhanced
- Added `query_text`, `response_summary`, `args_json` columns (migration 006)
- Every audit entry now stores what was asked + what was returned

### Phase F: MCP + A2A Protocol Governance
- `MCPAdapter` — wraps MCP call_tool() with 24 controls
- `A2AAdapter` — wraps A2A send_task() with tenant isolation + deadlock detection
- Universal scanner detects 9 protocols in one scan
- auto_wrap detects MCP + A2A frameworks

### Phase G: Evolution Engine (feat/evolution-ui branch only)
- `acp-evolve/` — GeneticEvolver, SafetyBoundary, RewardModel, acp_fitness
- Evolution page in React dashboard
- 5 safety constraints that evolution CANNOT break (Q1, Q2, Q6, Q8, Q13)
- DB: evolution_runs + evolution_variants (migration 005)
- API: trigger, list, detail, promote, config

### Phase H: Infrastructure
- Terraform: Azure (Container Apps + Flex PG + Azure Cache Redis) + AWS (Fargate + RDS + ElastiCache)
- HA flags: `db_ha_enabled = true` → Zone-Redundant / Multi-AZ
- Redis auto-provisioned (was missing from Terraform)
- OWASP added to default frameworks (was missing)
- OWASP REMEDIATION_GAPS key fixed (OWASP_LLM → OWASP_LLM_TOP_10)
- RBI report fixed (AuditModel.allowed not .decision)

---

## Live Deployments

| Service | URL | VM |
|---------|-----|-----|
| NiveshAI Frontend | https://niveshai.itcdirect.net | azureuser@20.116.221.81 |
| NiveshAI Backend (ACP governed) | http://20.116.221.81:8000 | same |
| ACP Dashboard | http://20.219.134.205:3000 | azureuser@20.219.134.205 |
| NiveshJAI Demo API | http://20.219.134.205:5001 | same |
| License Server | https://license.acpgovernance.com | AWS EC2 |

---

## Database Status (MiroFish VM)

18 tables, 53 indexes, key data:
- `agents`: 7 (3 running)
- `audit_log`: 91 entries (13 columns incl. query_text, response_summary)
- `trace_spans`: 41 entries (25 columns incl. llm_prompt, llm_response, tokens)
- `compliance_scores`: 8,549 (6 frameworks)
- `control_status`: 189 (24 controls, 182 active)
- `rbi_compliance_items`: 20 (15 compliant, 5 in-progress)
- `drift_snapshots`: 1,703
- `global_policies`: 40

---

## Test Results (25-step E2E)

| Test | Result |
|------|--------|
| VM status (10 services) | PASS |
| Health checks (3/3) | PASS |
| Normal queries (6/6) | PASS |
| SQL injection (3/3 BLOCKED) | PASS |
| 6 compliance frameworks scoring | PASS |
| RBI checklist (77 sub-controls) | PASS |
| RBI report (agents + incidents) | PASS |
| Pre-deploy review (9/9 approved) | PASS |
| Consumer complaints (5 tracked) | PASS |
| RBI sub-control updates | PASS |
| EU AI Act gaps page | PASS |
| GDPR gaps page | PASS |
| OWASP gaps page (4 entries) | PASS |
| NIST AI RMF gaps page | PASS |
| UK AI Framework gaps page | PASS |
| RBI FREE-AI gaps page | PASS |
| Auditor export (77 controls, 14.3%) | PASS |
| Traces API (LLM calls with prompt/response) | PASS |
| Controls API (189 entries, 182 active) | PASS |
| Audit log (query_text + response populated) | PASS |
| DB tables (18/18) | PASS |
| TIER_2 approval (pending_approval) | PASS |
| SDK 6 frameworks on agent VM | PASS |
| ACP governance (24 controls active) | PASS |
| Complaints list | PASS |

---

## Code Verification

- 90 Python files: SYNTAX OK
- 85 tests: ALL PASS
- 144/144 frontend-SDK alignment
- 18 models = 18 migrations (main) / 20 models = 20 migrations (evolution)
- 20-point verification script: ALL PASS
- MCP + A2A adapters: verified
- TraceSpan LLM fields: verified

---

## TODO — Next Session

1. **Rigorous testing from NiveshAI UI** (niveshai.itcdirect.net)
   - Test SQL injection, prompt injection, governance from the actual chat interface
   - Verify blocked events appear in dashboard audit log
   - Check compliance scores update after agent activity

2. **Test Evolution branch** (if ready to merge)
   - Trigger evolution run from dashboard
   - View variant leaderboard
   - Promote best variant

3. **MUST DO before client delivery** (see MUST_DO_BEFORE_CLIENT_DELIVERY.md)
   - Build binary-hardened SDK wheel
   - Remove source code for guard/licensing from client delivery
   - Test binary wheel end-to-end

4. **Patent filing** (3 innovations identified)
   - Scanner auto-apply
   - Safety-constrained genetic evolution
   - Multi-jurisdiction compliance enforcement

---

## Key Files

| File | Purpose |
|------|---------|
| `CLAUDE.md` | Session context for Claude Code |
| `MUST_DO_BEFORE_CLIENT_DELIVERY.md` | Critical checklist (binary build, infra sizing, Python version) |
| `LICENSE` | Proprietary — Mahendra (kmsb80@gmail.com) |
| `README.md` | Full docs with architecture diagrams, testing guide, compliance reports |
| `clients/niveshai/DEMO_SCRIPT.md` | 10-step RBI presentation walkthrough |
| `deploy/give2client/ONBOARDING_GUIDE.md` | 7-step client onboarding |
