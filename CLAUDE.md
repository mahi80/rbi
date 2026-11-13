# ACP Governance Platform — Session Context

## Primary Repository
- **Repo**: `mahi80/rbi` (private) — the ACP governance platform (SDK, dashboard, license server). **The SOC subsystem (`aegis/` + `soc-console/`) was carved out to `mahi80/BlueDefence` on 2026-10-31** and no longer lives here. BlueDefence consumes `acp-sdk` as a pinned package and reaches the dashboard over HTTP; the dashboard's `/api/soc/*` + `/api/approvals` endpoints and `acp-dashboard/seed/ai_threat_intel.json` stay here as the contract. For any AEGIS/SOC/Agent-Q/soc-console work, use the `mahi80/BlueDefence` repo, not this one.
- **Branch**: `main` — acp-sdk **0.8.3**, alembic head **053** (`soc_ai_usage`, AEGIS shadow-AI → `/ai-registry`), SDK 700 + dashboard 866 + AEGIS 373 pytest green (2026-10-22), 8 frameworks verified, Scope D complete
- **Loan app**: `mahi80/loanapp` — LEN-LOA-01 LangGraph app, ACP-governed on `main` since loanapp PR #1 (2026-10-20, env-gated via `ACP_DASHBOARD_URL`)
- **Public repo `mahi80/AgentControl`**: being deleted, will rebuild after credit card agent is done
- **Latest handoff**: `NEXT_SESSION.md` (session 2026-10-20 → 22; §0c = the 2026-10-22 afternoon, PRs #146–#152) — read it first; this file is the long-lived reference

## Session 2026-10-20 — what changed on `main` (NOT yet in the live image)
Six squash-merged PRs; prod still runs `v60.27-monolith` built before them → **`v60.28` rebuild + redeploy pending** (your registry/VM login).
- **#92** sdk 0.7.2 — `reporter.py` honours the heartbeat **423 pause-gate** (`status == "paused"` → `guard._paused = True`). Before this, dashboard auto-pause never stopped an agent.
- **#93** — `sqlalchemy>=2.0,<2.1` in `acp-dashboard/` + `acp-license-server/` requirements (2.1 defaults `postgresql://` to psycopg v3; we ship psycopg2 only).
- **#91** — Q26 host-based residency matching + `UNKNOWN_JURISDICTION`.
- **#94** — `acp-dashboard/rogue_auto_pause.py`: CRITICAL rogue verdicts pause the agent via `cyber_threat_impact.pause_agent()`. Flags: `ACP_ROGUE_AUTO_PAUSE` (default **0**), `ACP_ROGUE_AUTO_PAUSE_TYPES`, `ACP_ROGUE_AUTO_PAUSE_SEVERITY` (CRITICAL), `ACP_ROGUE_AUTO_PAUSE_INFRA` (default **1**).
- **#95** sdk 0.8.0 — **Q37 Agent Infrastructure Guard** (`acp-sdk/acp/controls/infra_guard.py`, code `ACP-737`, violation `Q37_INFRA_GUARD`): cloud-metadata/link-local deny (strict), destination allowlist + outbound attack filter + scan-burst (observe by default), DNS-resolved; `InfraGuardConfig` on `ACPConfig.infra_guard`; incident `AGENT_INFRA_ATTACK` = **P1**. Plan: `docs/plans/q37-agent-infrastructure-guard.md`.
- **#96** sdk 0.8.1 — every control block now writes an `allowed=False` audit row (`span_type="governance_block"`); dashboard `detect_infra_attack` rogue detector (CRITICAL `infra_attack` alert); `infra_attack` auto-pauses by default. Chain: SDK block → audit row → alert → pause → 423 → SDK stops.
- No new alembic migration in these six. **Later the same day: alembic 051** (`soc_evidence_chains`, `soc_proposals` — PR #102), sdk **0.8.2** (PR #98: govern() default fixes, `get_guard`, `begin_task`) and sdk **0.8.3** (PR #108: configurable Q33 rate limiter, `ACP_RATE_LIMIT`) — see `NEXT_SESSION.md`.

## Architecture
- `acp-sdk/` — **37** active governance controls (Q1-Q37, no reserved slots — see `acp-sdk/acp/controls/_meta.py::CONTROL_REGISTRY`), 9 protocol adapters (LangGraph, CrewAI, MCP, A2A, Azure, Bedrock, Databricks, Copilot, OpenAI), Terraform scanner
- `acp-dashboard/` — FastAPI backend + React 19 frontend (32 pages, 0 TS errors)
- `acp-license-server/` — License generation (RSA-4096), NOT shared with clients
- `acp-evolve/` — Genetic algorithm evolution (on feat/evolution-ui branch, not merged)
- **`aegis/` + `soc-console/` — MOVED to `mahi80/BlueDefence` (2026-10-31).** The Agent Q autonomous-SOC brain and its analyst console are no longer in this repo. Governance is consumed there via the `acp-sdk` package (pinned); persistence/HITL is over HTTP to this dashboard's `/api/soc/*` + `/api/approvals`. Work on the SOC product in `mahi80/BlueDefence`.
- `scripts/verify_acp_integration.py` — Scope D verifier (8 frameworks end-to-end)
- `.github/workflows/acp-verifier.yml` — CI gate (pytest + 8-framework matrix)

## Live Deployments (image state as of 2026-10-20 — `main` is ahead of prod, see "Session 2026-10-20")
- **Loan agent**: `https://loan.acpgovernance.com` — LEN-LOA-01, still runs from the old upstream ACP-Apply branch `acp/govern-len-loa-01` on its VM; `mahi80/loanapp` main (governed, acp-sdk pinned in `requirements-governance.txt` to the 0.8.1 commit — **bump to the 0.8.3 commit `e9c3956` before deploying**, see NEXT_SESSION.md; BuildKit secret `github_token` for the private SDK) is **not deployed there yet**.
- **Demo**: `https://vajra.ink` — Azure `vm-acp-demo` (`20.219.132.132`, RG `AEGIS`, auto-shutdown 20:00 IST), `v60.27-monolith`. Details in `NEXT_SESSION.md` §6.
- **ACP Dashboard**: `https://dashboard.acpgovernance.com` (vm-mirofish, 20.219.134.205, **Standard_B4ms** [4 vCPU / 16 GB], image `acpgovernance/acp:v60.27-monolith` — current live. PR #69 (v60.27): `/admin/users` Add-user modal now writes a `login_allowlist` row by default on create via a new "Also add to login allowlist" switch (default ON, create mode only). Closes the orthogonal-gates UX trap where admins kept setting user roles but forgetting the allowlist tab, leaving the user "access denied" at OAuth sign-in. Previous live image was `v60.26-monolith` — PR #67 BU active toggle persistence fix: alembic **050** widens `notification_config.slack_webhook_url` to `TEXT` (was `varchar(512)` silently truncating the enterprise config JSON for the `id="enterprise_config"` row → POST `/api/enterprise/config` was rejected by Postgres but the handler returned 200 with `{"error": ...}` so the FE showed a fake "Configuration saved" toast and the toggle never persisted; q_journey, cert_in_reporter, and rbi_free_ai_pack/evidence were also silently consuming truncated JSON). POST handler now returns proper 5xx on exception. FE shows a confirmation modal when deactivating a BU that has running agents (LEN-LOA-01 under Lending triggers it). Before v60.26: v60.25 = Day 3 of FM Sitharaman work stream (per-vendor risk dashboard). CLAUDE.md was stale through `v60.15`–`v60.25` — those minor versions aren't documented here individually; check git log on main if you need the history. alembic head still `050`.
- **Monitoring**: `https://monitor.acpgovernance.com` (acp-monitoring, 168.62.160.14, B2s — Grafana + Langfuse + Prometheus)
- **License Server**: `https://license.acpgovernance.com` (AWS EC2, 34.233.166.175)
- **Database**: `acp-postgres` container on vm-mirofish (Postgres 16-alpine; cutover from Azure Managed Flexible Server completed 2026-04-26 16:18 UTC). Azure Managed PG `acp-postgres-db` retained 24–48 h as rollback safety net, then **DELETED 2026-04-29** (3 days post-cutover, zero issues).
- **Redis**: still on Azure Cache for Redis (`acp-redis-cache.redis.cache.windows.net`). Migration to local container deferred — out of scope for the 2026-04-26 PG cutover.

## Deleted (April 16, 2026)
- Loan AKS cluster + all loan infrastructure (rg-loan-underwriting-dev) — loan-app code now lives at `mahi80/loanapp` (migrated 2026-05-06 from the upstream private repo `rawathemant246/Loan-origination-Agents:acp/govern-`; history was squashed at import to scrub committed Google OAuth secrets)
- NiveshAI standalone VM (20.116.221.81) — NiveshAI API still runs as Docker container on vm-mirofish:5001
- FacilitationServer, cvbuilder-vm-prod, acp-platform-vm, JobCrawler, devbhoomi, soemticsearch, tf-ds-win11
- Old duplicate PostgreSQL (acp-dashboard-db in cv_builder RG)
- NiveshAI demo web app (rg-niveshai-demo)
- Databricks workspace (itc-bd-ne-adb in Itc_Bigdata)

## Deleted (April 17, 2026 — test-mode cost optimization)
- vm-acp-dashboard (B2ms, duplicate unused VM) — saved ~$60/mo
- acp-monitoring (B2s, standalone monitoring VM) — saved ~$30/mo (Grafana can be re-added as container on vm-mirofish when needed)

## Deleted (April 29, 2026 — post-cutover cleanup)
- Azure Managed PG `acp-postgres-db` (Standard_B1ms, 32 GB) — saved ~$25/mo. 3 days post-cutover with zero issues; 6 databases deleted with it (`acp` stale post-cutover, `acp_licenses` migrated to container, `langfuse` orphan after 2026-04-17 monitor VM deletion, 3 system DBs).
- DR Azure Container Apps stack (`acp-dr-app`, `acp-dr-pg-9766`, `acp-dr-env`, `acp-dr-law`, `acpdracr0374`, `acpdrbackups31845`) — torn down between 2026-04-27 and 2026-04-29; saved ~$50/mo. Code retained at `deploy/dr/azure-dr.tf` for re-activation. To re-deploy: `cd deploy/dr && terraform apply` + push canonical image to fresh ACR.

## Cutover (2026-04-26): Azure Managed PG → local `acp-postgres` container
The earlier "PostgreSQL now containerized" claim was aspirational until today.
The cutover ran 2026-04-26 16:17–16:18 UTC, ~60 s downtime window:
- pg_dump (--clean --if-exists --no-owner --no-acl) Azure Managed → 7.5 MB SQL
- DROP+CREATE acp database in `acp-postgres` container
- psql restore: alembic 034 + 50,334 compliance_scores + 8,389 drift_snapshots + 192 audit_log + all other tables
- Updated `/root/acp-google.env` ACP_DATABASE_URL → `postgresql://acpadmin:***@acp-postgres:5432/acp?sslmode=disable`
- Backup of prior env at `/root/acp-google.env.bak.azure-pg-2026-04-26`
- /health=200 within 25 s of restart; rogue + cyber-risk + threat-detection schedulers all firing
**Rollback**: window CLOSED 2026-04-29. Azure Managed PG was deleted after 3 days of stable container-PG operation. No rollback path remains; container PG (`acp-postgres` on vm-mirofish) is the only source of truth.

## Monthly Azure Cost: ~$120/mo (vm-mirofish prod only — DR torn down 2026-04-29)
- **Prod**: vm-mirofish (Standard_B4ms, 4 vCPU / 16 GB; auto-shutdown OFF since prod-minimal cutover 2026-04-22): ~$120
- **DR**: NOT currently deployed. Code retained at `deploy/dr/azure-dr.tf` for re-activation. Stack (`acp-dr-app`, `acp-dr-pg-9766`, `acp-dr-env`, `acp-dr-law`, `acpdracr0374`, `acpdrbackups31845`) was torn down between 2026-04-27 and 2026-04-29 — saved ~$50/mo. Re-activate via `cd deploy/dr && terraform apply` + push canonical image to fresh ACR.

## DR smoke-test (2026-04-27 00:56 UTC — first end-to-end against live ACA)

| # | Test | Result |
|---|---|---|
| 1 | `/health` | ✅ 200 in 232 ms |
| 2 | RBI Rec 14 hard-prereq (`POST /api/ai/q/onboarding-advice` with `bu=lending`) | ✅ Returns NO_POLICY_EXISTS BLOCK + NO_FRAMEWORK WARN — Q correctly hard-blocks onboarding on a fresh-org DR with zero AI policies |
| 3 | RBI Rec 23 inventory (`GET /api/agents`) | ✅ Returns clean (0 agents — DR is fresh) |
| 4 | RBI Rec 19/22 threat-impact scan (`POST /api/cyber-risk/threat-impact-scan`) | ⚠️ Failed: `column agents.workflow_edges_json does not exist`. Pre-existing drift between AgentModel + alembic chain — `workflow_edges_json` was added to the model but no migration adds the column. vm-mirofish PG was hand-patched at some point; fresh DBs hit this. v59.5.5 follow-up: write missing migration. |
| 5 | Prometheus `/metrics` | (skipped due to test 4 failure) |

**Net result**: image-portability bugs (PYTHONPATH + sa.false_/true_) found and fixed live; DR migration runs cleanly through alembic 035; 4 of 5 conformance smokes pass; 1 reveals pre-existing schema drift to fix in v59.5.5. Image `acpgovernance/acp:v59.5.4-monolith` is now the canonical first-boot-correct image.
- PostgreSQL CONTAINERIZED on vm-mirofish as of 2026-04-26 (saved ~$25/mo vs Azure Managed B1ms)
- Redis still on Azure Cache for Redis (Basic tier ~$15/mo) — migration deferred to a future change-control
- AI agent dev infra (pay-per-use): ~$10
- Storage + backups + IPs: ~$5
- Azure managed PostgreSQL `acp-postgres-db`: **DELETED 2026-04-29** (was retained 24–48 h post-cutover for rollback; window closed). Saved ~$25/mo.

**Production capacity recovery (30 min):**
- Upgrade vm-mirofish B2s → B4ms: `az vm resize -g RG-ACP-DASHBOARD -n vm-mirofish --size Standard_B4ms`
- Containerized Postgres scales with the VM — for higher write rates, mount a separate data disk + bump VM RAM (e.g. B4ms → D4s_v5)
- Disable auto-shutdown: `az vm auto-shutdown -g RG-ACP-DASHBOARD -n vm-mirofish --off`

## Key Facts
- 37 active governance controls across Q1-Q37 (v59.6 wired Q20/Q25/Q26/Q27/Q36 into ACPGuard; Q26 = DataResidencyGuard, Q27 = IncidentManager; **Q37 = InfrastructureGuard**, sdk 0.8.0, 2026-10-20)
- **Deploy checklist for the next image (`v60.28`)**: build from `main`; `alembic upgrade head` → **053**; env flags below; loanapp SDK pin → 0.8.3 (`e9c3956`). AEGIS env on the SOC host: `ACP_DASHBOARD_URL`, `ACP_API_KEY`, `ACP_GOVERN=1`, `AEGIS_SWARM=1`, `AEGIS_DATASET_SALT=<secret>` (dataset capture is on by default); vendors: `AEGIS_WAF_VENDOR=imperva|f5|mock`, `AEGIS_SOAR_VENDOR=xsoar|sentinel|mock` + their creds (see `aegis/README.md`), `AEGIS_ENFORCEMENT_MODE=shadow` until the 1.5 window says otherwise.
- **Auto-pause flags** (all read from `/root/acp-google.env`; `docker restart` does NOT reload env — redeploy): `ACP_THREAT_AUTO_PAUSE` (threat-intel match, default off), `ACP_ROGUE_AUTO_PAUSE` (rogue verdicts, default off), `ACP_ROGUE_AUTO_PAUSE_INFRA` (Q37 `infra_attack`, default **on**). An agent on sdk ≥ 0.7.2 stops on the heartbeat 423; older SDKs only log it.
- **v59.0 Q onboarding advisor (2026-04-26)**: `POST /api/ai/q/onboarding-advice` — debounced rules engine that warns operators in real time during agent onboarding (10 rules, sacred-set guarded, audit row on BLOCK). Frontend right-rail in `OnboardAgent.tsx`. Smoke-tested live at 17:24 UTC.
- **v59.1 RBI Rec 14 hard-prerequisite (2026-04-26 17:35)**: endpoint now BLOCKs onboarding if `AIPolicyModel.count() == 0` (CISO/board must create AI Policy at `/ai-policy` first). Plus clearer plain-English messages on R001/R002/R004/R006/R007/R008.
- **v59.2 review-pass fixes (2026-04-26 17:49)**: dismissed BLOCK now audited (`reason='OPERATOR DISMISSED BLOCK ...'` — regulator sees the override); navigate-actions open in new tab (preserves form state); debounce cleanup on unmount; Q-offline indicator on panel header; 50 KB snapshot size cap (413 on overflow, verified live).
- **v59.3.x Q chat awareness + Ollama wiring (2026-04-26 18:21)**: threat intel sorted by date within severity; Q's chat backend wired to local Ollama/Gemma (was Groq-only); deterministic `threat_intel_question` intent answers CVE/MCP/supply-chain queries instantly without SLM call (Gemma 3 4B on B4ms still does ~470 ms/token on a 47 KB context, so deterministic dispatch is the right hammer for this query class). v59.3.5+ flips to Groq-first (free key in `/root/acp-google.env`) for cloud-fast chat with Ollama as fallback. v59.3.6 expanded ai_guide.md with VulnOps + AI System Registry + Incident Management + DLP sections; v59.3.7 capped guide context at 35 KB (Groq free-tier TPM); v59.3.8 fixed intent classifier so definitional questions ("What is X?") route to operator_question, not sql_question.
- **v59.4 Threat-Impact Detector (2026-04-26 19:15 deployed; armed via `ACP_THREAT_IMPACT_SCAN=1` at 19:16)**: hourly cross-reference of every non-test agent against the threat intel library; writes deduped HIGH/CRITICAL `MascotAlert` per (advisory, agent) match within a 24 h window; on-demand trigger at `POST /api/cyber-risk/threat-impact-scan`. 6 advisories carry conservative `affects_frameworks`/`affects_mcp_servers` arrays (LiteLLM, GPT-Researcher, HiddenLayer-MCP, LangChain, OWASP-LLM-05, ProtectAI-HF). Loan agent currently 0 matches (correct).
- **v59.5 Auto-pause + SDK enforcement (2026-04-26 19:28 deployed; flag `ACP_THREAT_AUTO_PAUSE=1` is OFF by default)**: alembic 035 added `paused_at` / `paused_reason` / `paused_by` to `agents` table. `pause_agent()` + `unpause_agent()` helpers in `cyber_threat_impact.py`. Endpoints: `GET /api/agents/{id}/pause-state` (read), `POST /api/agents/{id}/unpause` (admin/CIO). `POST /api/agents/{id}/heartbeat` returns 423 Locked when paused — SDK is expected to stop calling the LLM until 200 returns. Audit chain: `THREAT_IMPACT_DETECTED` → `THREAT_IMPACT_AUTO_PAUSE` → `THREAT_IMPACT_UNPAUSE`.
- **v59.5.2 Pause UI + Prometheus + perf (2026-04-26 19:38)**: red banner on `/agents/{id}/monitor` shows pause state + Unpause button (with rationale-required Modal). 6 new Prometheus metrics on `/metrics`: `acp_threat_impact_matches_total{severity}`, `acp_threat_impact_alerts_written_total{severity}`, `acp_threat_impact_paused_total`, `acp_threat_impact_unpaused_total{actor_role}`, `acp_threat_impact_last_scan_duration_seconds`, `acp_agents_paused`. 30s in-process LRU cache for the heartbeat pause-gate. Wall-clock cap on scan (`ACP_THREAT_IMPACT_MAX_SECONDS=60` default).
- **v59.5.3 Dedup-pause regression fix (2026-04-26 23:50)**: Found while running test 2 — when an alert for (advisory, agent) was already in the 24h dedup window, the loop did `continue` and skipped the auto-pause check. So flipping `ACP_THREAT_AUTO_PAUSE=1` AFTER an alert was written would never pause the agent. Fixed: split dedup branch — alert/audit writes skip on dedup, but the auto-pause check always evaluates. 1 new regression test (28 in this module).
- **v59.5.4 fresh-database boot fixes (2026-04-27 ~01:00 UTC)**: Two image-portability bugs found while standing up the Azure Container Apps DR target — neither surfaces on vm-mirofish because that PG already has migrations applied through 035. (a) `PYTHONPATH=/app/acp-sdk:/app/acp-evolve:/app` must be set inline in every per-cloud deploy template — the alembic console_scripts shim launches Python from /usr/local/bin/, not /app, so `from db import Base` in alembic/env.py fails ModuleNotFoundError without it. Patched in all 5 deploy templates (commit 918a790). (b) Three early migrations (002 / 003 / 005) used `sa.false_()` / `sa.true_()` which were removed in SQLAlchemy 2.x. Replaced with `sa.text("false")` / `sa.text("true")` (commit ea0367d). Image rebuilt as `acpgovernance/acp:v59.5.4-monolith` + pushed to ACR `acpdracr0374.azurecr.io/acp:v59.5.4-monolith`. v59.5.4 is now the canonical first-boot-correct image; vm-mirofish stays on v59.5.3 (works there) until next deploy cycle.
- **End-to-end test verification (2026-04-26 23:52)**: All 5 tests PASSED on prod. Test 2 (auto-pause demo) registered scratch_pause_demo agent with framework=langchain → manual scan with flag ON → DB confirmed `paused_at` set + `paused_reason` cites LANGCHAIN-2024-EXEC + audit chain DETECTED → AUTO_PAUSE complete. Cleanup left state clean (scratch deleted, flag back OFF, 0 paused agents). Note: `ACP_THREAT_AUTO_PAUSE` is OFF in prod env — flip ON via `sudo sed -i '/^ACP_THREAT_AUTO_PAUSE=/d' /root/acp-google.env && echo 'ACP_THREAT_AUTO_PAUSE=1' | sudo tee -a /root/acp-google.env >/dev/null && sudo /usr/local/bin/acp-deploy.sh v59.5.3-monolith`. Note that `docker restart` does NOT reload env files — must redeploy.
- 8 verified frameworks: LangGraph, Azure Agent, Bedrock, Databricks, Copilot, MCP, CrewAI, OpenAI
- Terraform scanner: aws_lambda_function patched, Cloud Run/ECS/Container Apps detected
- 6 compliance frameworks: EU AI Act, GDPR, OWASP, RBI FREE-AI, NIST AI RMF, UK AI
- License: ENTERPRISE tier, 10,000 agents, 360 days remaining
- Heartbeat: agent pushes OUTBOUND HTTPS every 10s, no VPN/peering needed
- Scope D audit: `docs/scope-d-audit.md`
- Owner: Mahendra (kmsb80@gmail.com)

## Next (as of 2026-10-20 — full list in `NEXT_SESSION.md`)
1. Build + deploy `acpgovernance/acp:v60.28-monolith` from `main` (needs user login) — until then nothing from the 2026-10-20 session is live.
2. Merge loanapp PR #2 (CI `test` fixes), add loanapp secret `GH_READ_TOKEN`, deploy the governed loan app with `ACP_DASHBOARD_URL` + `ACP_API_KEY`.
3. Q37: move allowlist / attack filter from observe to strict per agent once `allowed_destinations` is known.
4. Agent Q / AEGIS autonomous-SOC build — **now lives in `mahi80/BlueDefence`** (carved out 2026-10-31), roadmap + reader docs moved there. Open items carried over: 1.2/1.3 vendor connectors (need WAF tenant + SOAR key), 1.5 shadow comparison, 3.3 fine-tune, 3.5 retrain pipeline, 3.4 DPO from the approvals queue. Ensemble vote (`AEGIS_ENSEMBLE_VOTE`) + HITL-timeout policy (`AEGIS_HITL_TIMEOUT`) landed before the carve-out; the ensemble still needs its extra voters wired into `build_pipeline` to be reachable.
5. Credit Card Agent — separate new repo (LangGraph Supervisor pattern), governed via `govern()` or the onboarding portal; license validated, dashboard ready for heartbeats.

## Local dev
- WSL: `run-wsl.sh` / `wsl-setup.cmd` in the user's folder are **local-only** (`.git/info/exclude`), see Claude Doc "ACP Local Setup on WSL Ubuntu". Gotchas: `sqlalchemy<2.1`; `TZ=Asia/Calcutta` breaks APScheduler (use `Asia/Kolkata`); SPA needs `/login` first with `ACP_AUTH_MODE=none` + `ACP_API_KEY`; fresh container PG needs `ALTER ROLE acpadmin SUPERUSER` before alembic (migration 025 creates a role).

## Code graph (optional, for navigation)
- Tool: [graphify](https://github.com/Graphify-Labs/graphify) (PyPI package `graphifyy`, note the double y). It is a developer aid, not a dependency of this repo.
- At the start of a session, if `graphify` is installed: `GRAPHIFY_BACKEND=none graphify update .` — code-only, local, no LLM, under 30 s. Output goes to `graphify-out/` (git-ignored; never commit it).
- Then `graphify explain "<symbol>"` and `graphify path "<A>" "<B>"` for structure and direct calls; `graphify-out/GRAPH_REPORT.md` for the overview.
- It misses calls made through an object (`self._sink.method()`), so confirm callers with grep before changing a function. Do not enable its strict mode or its Read/Grep hooks.
- Keep `GRAPHIFY_BACKEND=none` (or `ollama`): any other backend sends docs and PDFs to an external LLM.
