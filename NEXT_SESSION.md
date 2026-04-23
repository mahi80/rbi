# Next session — resume handoff (post-v44, 2026-04-23)

Drop this at the top of the next Claude Code session. Session from
2026-04-23 shipped v24 → v44 (21 commits) on top of the v23 baseline —
a mixed bag of dashboard UX polish, demo-enablement fixes, and an
India/RBI-readiness sprint.

---

## 🔁 Copy-paste resume prompt

```
Resume context: ACP Governance Platform, worktree at
C:\Users\msb80\Documents\itc\project_rbi, GitHub mahi80/rbi:main.

Live: acpgovernance/acp:scope-d-v44 on vm-mirofish (Azure RG-ACP-DASHBOARD,
subscription 3a72be92-287b-4f1e-840a-5e3e71100139). Dashboard at
https://dashboard.acpgovernance.com. Loan app at
https://loan.acpgovernance.com. License server at
https://license.acpgovernance.com (AWS us-east-1). Alembic head = 022.
305 SDK tests pass + 6 dashboard tests.

1 real agent (langgraph): lending-loan-processing-disbursement
  agent_id = agent_lending_loan_processing_disbursement_3aacaf
  agent_code = LEN-LOA-01
  loan-app container env ACP_MAX_ITERATIONS=100 (bumped from 15)

Read in this order:
  1. NEXT_SESSION.md — THIS FILE, source of truth for what's outstanding
  2. docs/plans/q36-mcp-server-trust.md — the Q36 design (NEXT BIG ITEM)
  3. docs/controls/depth-audit-2026-04-22.md — control scorecard
  4. docs/controls/matrix-auto.md — auto-generated compliance matrix
  5. C:\Users\msb80\.claude\projects\C--Users-msb80-Documents-itc-project-rbi\memory\MEMORY.md

Infra credentials (same as v23):
  - ACP_API_KEY = acp-b06d95e43d260b25827045b8acf5a7a17fcaba0637ce24ac
    (lives in /root/acp-google.env on vm-mirofish)
  - Azure PG: postgresql://acpadmin:...@acp-postgres-db.postgres.database.azure.com:5432/acp?sslmode=require
  - License key RSA-4096 mounted at /app/acp-license-server/keys/private.pem
  - Google OAuth: 977267690160-h1t2fg7j2isb2jneba1p35icg147dqje.apps.googleusercontent.com

Deploy pattern: git push origin main → az vm run-command to pull+build
acpgovernance/acp:scope-d-v{N+1} → stop/rm/run acp-google with the same
mounts + env-file + both networks + new tag. Full command in "Deploy
runbook" below.

Before you start: run a live smoke:
  curl -sk https://dashboard.acpgovernance.com/api/health → expect 200
  az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
    --command-id RunShellScript \
    --scripts "docker ps --filter name=acp-google --format '{{.Image}}'"
  → expect acpgovernance/acp:scope-d-v44
  cd acp-sdk && python -m pytest -q → expect 305 passed
```

---

## Where we finished

**Last image**: `acpgovernance/acp:scope-d-v44` (commit `1bd8b8b`).
**Design-only commit after**: `e499a3a` (Q36 plan doc).
**Session arc**: v24 → v44, 21 commits across dashboard polish, demo
lifecycle fixes, and a 4-of-5 RBI-readiness sprint.

### Major tracks shipped this session

**Track 1 — Dashboard UX polish (v24-v36)**
- v24 Simulation 2D/3D toggle + SimulationScene wired
- v25 3D scene palette + story labels (SAFETY/COMPLIANCE/MONITOR rings)
- v26 3D scene comes alive (scenario buttons fire orbs + idle heartbeat)
- v27 Sidebar reorder (ONBOARDING moved after ADMINISTRATION)
- v28 Sidebar groups collapsible (accordion-style)
- v29 guide.html refresh for v24-v28 shipped features
- v30 /integration-tests route + SandboxRuns page (was 404 blank)
- v31 OnboardAgent collapsible control groups (no-scroll UX)
- v32 Light chip strip replaced dark pipeline block in Step 3
- v33 Dropped CC-specific pipeline preview (wizard is agent-agnostic)
- v34 Onboarding Approvals filter → dropdown (dropped "All")
- v35 Runtime Approvals filter → dropdown (matches v34)
- v36 Sidebar brand uses AEGIS shield SVG from login page

**Track 2 — Agent lifecycle coherence (v37-v42)**
- v37 Dropped "Preview Governance" button (no agent to preview yet)
- v38 `stopped` is no longer a dead-end state — UI + sticky-set fix
- v39 Fresh-heartbeat overrides SDK-reported `failed` on read
- v40 Guide Section 11 (Control Reference — knob + impact per control)
- v41 Backfill cost/tokens on node-wrap audit rows from trace_spans
- v42 Fixed trace_spans column ref (`created_at` → `started_at`/`ended_at`)

**Track 3 — RBI India-readiness sprint (v43-v44 + Q36 plan)**
- v43 Indic-language Q29 patterns (Hindi/Tamil/Marathi/Bengali/Hinglish)
- v43 Q27 IncidentManager CERT-In 6-hour webhook
- v44 RBI KFS (Key Fact Statement) generator — `POST /api/kfs/generate`
- v44 Guide Section 11 India-specific cards (Indic, CERT-In, KFS, residency)
- `docs/plans/q36-mcp-server-trust.md` — Q36 design doc (next session work)

---

## Outstanding — next session priorities

### 1. Q36 MCP Server Trust — IMPLEMENT the design ⭐ top priority
**Effort**: 3 days per plan
**Entry point**: `docs/plans/q36-mcp-server-trust.md` — read first
**Open decision**: dedicated Q36 slot vs extending Q20? (Recommendation in
doc: dedicated Q36 for clearer RBI audit narrative.)
**Rollout per plan**:
- Day 1: `acp-sdk/acp/controls/mcp_trust.py` + ~15 unit tests
- Day 2: dashboard `/mcp-trust` page + API + alembic migration
- Day 3: integration tests + guide section + operator runbook

### 2. Deeper SOLID tests — Phase A2 (from v23 plan, still open)
**Effort**: ~3 days for the remaining 17 FUNCTIONAL controls
**Entry point**: `acp-sdk/tests/test_p2_controls.py` + `_fakeguard.py`
Phase A1 (Q25/Q29/Q31/Q35) already SOLID since v24. Phase A2 covers
Q3/Q5/Q7/Q9/Q10/Q12/Q13/Q15/Q16/Q17/Q18/Q20/Q22/Q23/Q28/Q32/Q33/Q34 —
a batch of 4-5 per session is the right cadence.

### 3. Semantic-embedding policy classification (pgvector)
**Effort**: ~1-2 days (from v23 plan, unchanged)
**Entry point**: `acp-sdk/acp/controls/policy_llm.py` — add
`embedding_classify()`. Needs pgvector extension on the Azure Flexible
PG — 32 GB headroom available per CLAUDE.md.

### 4. SDK version release so loan-app picks up v43 changes
**Effort**: trivial but needs coordination
Today's v43 SDK changes (Indic Q29 patterns + CERT-In webhook) are in
`acp-sdk/` but the live loan-app container still runs the OLDER SDK
that was baked into its image. For demo purposes this didn't matter
since the changes are additive. To go live:
- Option A: tag and release `acp-sdk @ 0.x.y`, loan-app updates
  requirements.txt, rebuild their container
- Option B: vendor `acp-sdk` into the loan-app compose build context
  and rebuild — fastest path
Net effect: ACP_CERTIN_WEBHOOK and Indic pattern detection will only
work on the live loan-app after this.

### 5. Real framework canary URLs (from README Blocked section, unchanged)
Ops task only, blocked on customers deploying on CrewAI / Copilot /
Databricks / Azure Agent / Bedrock / MCP / A2A / OpenAI.

---

## Known gotchas from today's session (document if recurring)

1. **Loan-app lazy graph init** — `build_graph()` only fires on first
   authenticated chat request. Heartbeats + audit events don't flow
   until someone actually POSTs `/api/v1/chat/stream`. If dashboard shows
   "agent failed, no heartbeats" after a restart, tell user to send
   one chat from an incognito window (JWT-fresh).
2. **JWT expires during long sessions** — loan.acpgovernance.com shows
   repeated `jwt_decode_failed` + 401 on chat. Fix: incognito window.
3. **ACP_MAX_ITERATIONS=15 default is too tight** — any multi-turn
   conversation blows past it. We bumped loan-app to 100. For
   production agents, document that 50-100 is a better default.
4. **Sticky `stopped` was blocking heartbeat-driven recovery** — fixed
   in v38 (removed from STICKY_STATUSES). If you see this resurface,
   check `db.py` `STICKY_STATUSES` set.
5. **Audit-log `$0 cost` looked like a bug but was architectural** —
   SDK emits node-wrap audit rows BEFORE child LLM spans settle cost.
   v41/v42 added a query-time join on trace_spans to backfill. If cost
   still shows $0 on rows where an LLM call clearly happened within 5s,
   check that the trace_span has `cost_usd > 0` and `ended_at` set.
6. **VM was deallocated mid-session once** — `az vm start` recovered
   it; loan stack needed `docker compose up -d` since no restart policy.
   Auto-shutdown was OFF but VM still got deallocated — cause unknown,
   possibly billing/quota. Worth watching.

---

## Deploy runbook (per tag bump)

```bash
# 1. push
git push origin HEAD:main

# 2. build + run on vm-mirofish
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
  --command-id RunShellScript --scripts "bash -c '
  sudo -u azureuser -i bash -c \"cd /home/azureuser/rbi-git && git pull --ff-only origin main\";
  cd /home/azureuser/rbi-git/acp-dashboard && docker build -t acpgovernance/acp:scope-d-v<N+1> . 2>&1 | tail -3;
  docker stop acp-google 2>/dev/null; docker rm acp-google 2>/dev/null;
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:scope-d-v<N+1>;
  docker network connect loan-origination-agents_loan-network acp-google;
  sleep 25;
  docker ps --filter name=acp-google --format \"{{.Image}} | {{.Status}}\";
  curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w \"health=%{http_code}\\n\"
'"
```

### Deploy gotchas (additive to v23 list)

6. **frontend/dist/index.html churn** — vite build rewrites the bundle
   hash on every run. We've been reverting `git checkout --
   acp-dashboard/frontend/dist/index.html` before commit to keep source
   commits clean. Dockerfile rebuilds dist inside the container anyway.
7. **Static guide.html is aggressively cached** — after a guide update,
   users must hard-refresh (Ctrl+Shift+R) to see the change. Add a
   cache-buster query param to the sidebar link if this becomes noisy.

---

## Key file map (additions since v23)

### Dashboard (acp-dashboard/)
- `kfs_generator.py` — **NEW v44** — RBI KFS PDF generator per Annex II
- `app.py:6872` — **NEW v44** — `POST /api/kfs/generate` endpoint
- `db.py:1289` — **v38** — STICKY_STATUSES now `{escalated, killed, paused}` (stopped removed)
- `db.py:1489` — **v41/v42** — audit-log cost/tokens backfill from trace_spans
- `static/guide.html` — Section 11 with 10+ cards (ref + India add-ons)
- `frontend/src/pages/Simulation3D.tsx` — 2D/3D toggle + idle heartbeat
- `frontend/src/components/simulation/ControlOrb.tsx` — tier-palette idle glow
- `frontend/src/components/simulation/ControlRings.tsx` — floating tier labels
- `frontend/src/layouts/DashboardLayout.tsx` — AEGIS SVG brand + accordion sidebar
- `frontend/src/pages/OnboardAgent.tsx` — collapsible controls + light chip strip
- `frontend/src/pages/SandboxRuns.tsx` — **NEW v30** — agent picker + IntegrationTestsPanel
- `frontend/src/pages/OnboardingApprovals.tsx` + `Approvals.tsx` — dropdown filter

### SDK (acp-sdk/)
- `acp/controls/injection_firewall.py` — **v43** — 14 Indic patterns
  (Hindi/Tamil/Marathi/Bengali/Hinglish) under new INDIC_INJECTION
  category
- `acp/controls/incident_manager.py` — **v43** — `certin_webhook` kwarg
  + `_certin_category()` mapper; POST-on-P1/P2 with structured payload
- `tests/test_p2_controls.py` — 7 new tests (5 Indic + 2 CERT-In)

### Plans
- `docs/plans/q36-mcp-server-trust.md` — **NEW** — 3-day build plan

---

## Live state snapshot (2026-04-23)

| Component | Status | Version/Config |
|---|---|---|
| Dashboard container | Healthy | `acpgovernance/acp:scope-d-v44` |
| PostgreSQL | Healthy | Azure Flexible B1ms; alembic `022` |
| Loan-app | Healthy | docker compose, ACP_MAX_ITERATIONS=100 |
| Redis | Connected | Azure Cache Basic C0 |
| Canary scheduler | Running | Redis-SETNX leader lock; 6h interval |
| License server | Running | AWS t3.micro in us-east-1 |
| DNS | Clean | dashboard / loan / license A records |
| SDK tests | 305 passing | (+7 vs v42: Indic + CERT-In) |
| Dashboard tests | 6 passing | unchanged |

**Monthly burn**: ~$72/mo (unchanged from v23).

**RBI readiness per today's scorecard**: ~92% (was 80% at v42 start).
Remaining 8% is Q36 implementation.

---

## Things NOT to touch without a ticket (unchanged from v23)

- SageMaker (fully purged April 2026)
- vm-mirofish auto-shutdown (off)
- Azure PG firewall (narrowed to vm-mirofish IP only)
- 3 unattached AWS EIPs (not ours — user instruction: leave them)
- Route 53 `pran-poc-key` EC2 (colleague's — not ours)

---

## Memory pointer to update next session

Edit `C:\Users\msb80\.claude\projects\C--Users-msb80-Documents-itc-project-rbi\memory\MEMORY.md`
to point at this file (already pointing at NEXT_SESSION.md via the
`project_next_session_v23.md` memory entry — that pointer is still
valid since this file path didn't change).

Consider also updating the `project_next_session_v23.md` memory entry
to bump the version in the title to reflect "post-v44".

---

*Session end: 2026-04-23, branch `claude/infallible-chaum-6c85f7`, HEAD `e499a3a`, working tree clean.*
