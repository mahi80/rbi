# Next session — resume handoff (post-v53, 2026-04-25)

Drop this at the top of the next Claude Code session. The 2026-04-24
→ 04-25 marathon session shipped v52.25 through v53.2 (5 commits by
me on top of user's v52.6-v52.24 mascot + DR image-sync work), plus
installed DR sync machinery on vm-mirofish and deployed v53.1-monolith.

**Top priority for the next session**: **Mythos — intelligent rogue-detection**
— the mascot becomes a proactive watcher, not just a reactive chat
bubble. Product framing + 4-phase roadmap in the dedicated section
below. Phase 1 (v54.0) is ~5 hours of focused work.

---

## 🔁 Copy-paste resume prompt

```
Resume context: ACP Governance Platform, worktree at
C:\Users\msb80\Documents\itc\project_rbi, GitHub mahi80/rbi:main.

Live: acpgovernance/acp:v53.1-monolith on vm-mirofish (Azure RG-ACP-DASHBOARD,
subscription 3a72be92-287b-4f1e-840a-5e3e71100139). Dashboard at
https://dashboard.acpgovernance.com. Loan app at
https://loan.acpgovernance.com. License server is MONOLITHIC — same
container as dashboard, port 4000 alongside 8080. License endpoint at
https://license.acpgovernance.com routes through the same VM's nginx.
Alembic head = 024. 354 SDK tests + 13 dashboard tests green.

1 real agent (langgraph): lending-loan-processing-disbursement
  agent_id = agent_lending_loan_processing_disbursement_3aacaf
  agent_code = LEN-LOA-01

Read in this order:
  1. NEXT_SESSION.md — THIS FILE
  2. Memory (auto-loaded): project_mythos_vision.md — product posture for v54
  3. deploy/dr/README.md — 5 DR TODOs block at top (placeholder state)
  4. ai_monitor.py + ai_assistant.py — mascot infra that already exists

Quick smoke to run before starting:
  curl -sk https://dashboard.acpgovernance.com/api/health → expect 200
  az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
    --command-id RunShellScript \
    --scripts "docker ps --filter name=acp-google --format '{{.Image}}'"
  → expect acpgovernance/acp:v53.1-monolith

  cd acp-sdk && python -m pytest -q → expect 354 passed
  cd acp-dashboard && python -m pytest tests/ -q → expect 13 passed

Prod deploy pattern (since v52.23):
  sudo /usr/local/bin/acp-deploy.sh v54.0-monolith
    # does git pull + docker build + swap + (dr-sync if DR_STORAGE set)
```

---

## Where we finished

**Last image**: `acpgovernance/acp:v53.1-monolith` (commit `d2130ef`).
**Last commit after**: `2fc1d06` (docs — DR README TODOs block).
**Session arc**: v52.25 → v53.2 plus DR sync machinery install on primary.

### Major tracks shipped this session

**Track 1 — DR scope finalization + machinery install**
- v52.25 — cloud-init comment cleanup; dropped stale `docker pull v52.22-monolith`
  since image is Blob-distributed (v52.23 pattern); runbook precondition
  + failure-mode rows refreshed.
- Installed on vm-mirofish (Apr 25):
  - `/usr/local/bin/dr-sync-image.sh` from git scripts/
  - `/usr/local/bin/acp-deploy.sh` wrapper that does git pull + docker
    build + swap + dr-sync in one command
  - `/etc/acp-dr-sync.env` with `DR_STORAGE=` placeholder
- v53.2 — documented 5 outstanding DR TODOs at the top of
  `deploy/dr/README.md` (DR_STORAGE wiring, terraform apply, seed,
  Cloudflare LB, practice drill). None are blockers; each has exact
  commands to action.

**Track 2 — BU → Process → Agent hierarchy filter on /audit + /traces**
- v53.0 — new `HierarchyFilterBar.tsx` component (3 cascading Ant
  Design Selects, URL-param-backed via `useSearchParams`). Wired into
  AuditLog.tsx + Traces.tsx. `useAuditJSON()` accepts `{agent_id,
  process_name}`, `useTraces()` accepts `process_name`. Backend
  `/api/audit` + `/api/traces` extended. No schema change.
- v53.1 — hotfix: the `processes` table is EMPTY on the current loan
  agent (pre-dates auto-create), but `trace_spans.process_name` carries
  "Loan Origination" denormalized. Filter now reads from trace_spans
  directly; `/api/processes` also augments with DISTINCT process_names
  from trace_spans so the Process dropdown is never empty.
- Deployed as `acpgovernance/acp:v53.0-monolith` → `v53.1-monolith`.

### User's concurrent work (v52.6-v52.24, Apr 24)
For context — all authored by Mahendra, all deployed. Key items:
- Mascot character (DiceBear → astronaut → Croodles PNG final),
  chat popup, help toggle, capabilities card (v52.11-v52.15)
- SPA static asset catch-all (v52.13)
- Sandbox audit-window fixes (v52.18, v52.19)
- Dynamic URLs + SDK security scan (v52.20)
- `cryptography` + `pip` upgrades clearing 8 CVEs (v52.21, v52.22)
- **v52.23** — scripts/dr-sync-image.sh (image distribution via Azure
  Blob, no registry needed); scripts/dr-activate.sh step 6b for Blob
  image load
- v52.24 — end-to-end DR bring-up sequence doc in README.md

### Live state snapshot (end of 2026-04-25)

| Component | Status | Version/Config |
|---|---|---|
| Dashboard container | Healthy | `acpgovernance/acp:v53.1-monolith` |
| License server | Monolithic with dashboard | port 4000 via nginx |
| PostgreSQL | Azure Flexible Server | alembic `024` |
| Loan-app | Healthy | docker compose, not in restart-policy (manual `up -d` on VM reboot) |
| Redis (primary) | Azure Cache | — |
| SDK tests | 354 passing | unchanged |
| Dashboard tests | 13 passing | unchanged |
| `/usr/local/bin/acp-deploy.sh` | Installed | ready; auto-syncs to DR Blob when DR_STORAGE set |
| `/etc/acp-dr-sync.env` | Placeholder | `DR_STORAGE=` (empty — see TODO) |
| DR Azure infra | **Not yet provisioned** | terraform apply pending per `deploy/dr/README.md` |
| Cloudflare LB | Not yet created | per `deploy/dr/cloudflare-lb.md` |

---

## 🔥 Next session priority — Mythos v54: intelligent rogue-detection

Product posture (set by user this session):

> **Mythos is a living virtual analyst running the SOC.** Not a
> dashboard with a chatbot on top. The UI IS the analyst's control
> center. When you walk in, there's already someone watching — 10
> people's worth of attention, all at once, all the time. Alerts
> don't appear because you opened a page; they appear because Mythos
> *saw* something and chose to tell you.

Three behaviours that must be true:

1. **Always scanning** — not polling on page load. Background worker
   every 30s watching heartbeats + controls + incidents + sub-agents
   + cost + tainted flows.
2. **Has agency + memory** — "This is the 3rd heartbeat drop today
   on agent X"; "I saw the injection attempt at 03:12, it was blocked,
   no action needed"; "I auto-paused agent Y at 05:20 — confirm?"
3. **Every alert is a 1-click action** — deep-links to `/approvals`
   or `/agents/<id>/monitor` with Pause/Kill/Deescalate buttons
   already focused.

### 4-phase roadmap

| Phase | What Mythos becomes | Time | Version |
|---|---|---|---|
| **1 MVP — Mythos becomes a watcher** | Background scanner every 30s; 5 detectors (heartbeat silence, P1/P2 fresh incidents, control firing spikes, budget runaway, undeclared sub-agent). Each finding = alert with deep-link + 1-click action button. "Last scan Xs ago" indicator in mascot header. | ~5 hrs | v54.0 |
| **2 Memory + narrative** | Alerts reference prior context ("3rd time today"). Every 8h morning digest ("Since midnight I saw 47 events, 3 warranted your attention, handled 44 silently"). Groq-narrated explanations on every alert. | ~3 hrs | v54.1 |
| **3 Autonomy tiers** | Operator grants Mythos permission to auto-act: "auto-pause on any P1 incident", "auto-deescalate TIER_3 requests older than 4h", "always ask before kill". Action log distinguishes "Mythos did" vs "Mythos asked". Undo button on every auto-action. | ~5 hrs | v54.2 |
| **4 Control-center UX** | Persistent Mythos header on every page (not just corner). Live activity ticker: "Scanning Q14 fairness on agent_X...". Full-screen Mythos mode — command center view with alert stream, watch state, action panel. Optional Web Speech API voice greeting. | ~4 hrs | v54.3 |

Total ~17 hrs across 4 commits. Each phase self-contained — can stop
at any point and what shipped still stands.

### v54.0 Phase 1 implementation plan

#### New files
- `acp-dashboard/ai_rogue_detector.py` — core module.
  - `detect_heartbeat_silence()` — for every `AgentModel` where
    `status == 'running'` and `now - last_heartbeat > 60s`, emit
    `{severity, agent_id, gap_seconds}`.
  - `detect_fresh_incidents()` — `IncidentModel` rows with severity
    in (P1, P2) AND `created_at > now - 15min` AND status not in
    (RESOLVED, CLOSED).
  - `detect_control_spike(baseline_window_hours=24)` — group
    `AuditModel` + `IncidentModel` by (agent_id, control_q) over last
    10 min. Compare to same-window 24h ago. Ratio > 3.0 = alert.
  - `detect_budget_runaway()` — `AgentModel.cost_usd` delta over last
    60 min > 2× rolling 24h hourly avg.
  - `detect_undeclared_subagent()` — rows in `audit_log` with
    `sub_agent_name` not in the agent's `sub_agents_json`.
  - Public `scan_all()` → returns `list[Alert]` dicts.

- Alembic `025_mascot_alerts.py` (or reuse in-memory store — pick one
  during the build; in-memory is simpler but loses on restart):
  - `mascot_alerts` table: `id, severity, issue_type, agent_id,
    title, message, action_cta_json, created_at, acknowledged_at,
    seen`.

- `acp-dashboard/tests/test_ai_rogue_detector.py` — one test per
  detector with synthetic fixtures.

#### Endpoints (in app.py)
- `GET /ai/rogue-alerts?unseen_only=true&limit=50` — list current
  alerts, newest first.
- `POST /ai/rogue-alerts/{id}/ack` — mark seen.
- `@app.on_event("startup") async def start_rogue_scanner()` —
  AsyncIOScheduler interval job every 30s. Redis SETNX leader-lock
  pattern (copy from existing canary scheduler at `app.py:6076`) so
  multi-worker doesn't duplicate scans.

#### Frontend (`acp-dashboard/frontend/src/components/MascotChatPanel.tsx`)
- Extend to have **two tabs**: existing Chat + new Watch.
- Watch tab: list of alerts from `/ai/rogue-alerts`. Each alert card:
  - Severity ribbon (P1 red, P2 orange, P3 blue, INFO grey)
  - Title + Mythos-narrated message
  - `quick_actions` rendered as buttons:
    - `href` → React Router Link
    - `action` (e.g. `pause_agent`, `kill_agent`, `deescalate_agent`)
      → POST to existing `/api/agents/{agent_id}/{action}` endpoint,
      optimistic UI + toast.
- Header banner always-on: "Mythos watching — {n} agents, {m} controls,
  last scan {X}s ago" with pulsing green dot.
- `refetchInterval: 30000` to match the server tick.

#### Reuses existing infrastructure
- `ai_monitor.summarize_event(event_type, event_data)` in
  `ai_monitor.py` — already Groq-narrated with rule-based fallback.
  Route each raw anomaly signal through it for the message text.
- Existing `/api/agents/{id}/{pause|kill|resume|deescalate}` endpoints —
  NO new controller code needed for the 1-click actions. Just wire
  the frontend buttons.
- APScheduler pattern at `app.py:6076` (canary scheduler) — copy its
  Redis-SETNX leader-lock so the rogue scanner works with multiple
  uvicorn workers.

#### Acceptance criteria for v54.0
- [ ] Within 30s of any agent with `status='running'` going silent
      (last_heartbeat age > 60s), `GET /ai/rogue-alerts` returns an
      alert for it.
- [ ] An unresolved P1 incident fired in the last 15 min shows up in
      the alert feed within one scan tick.
- [ ] Clicking "Pause" on an alert actually pauses the agent (agent
      status flips to `paused`, alert auto-dismisses).
- [ ] Mascot chat panel header shows live "last scan Xs ago" indicator
      that updates every 30s.
- [ ] No leader-lock race on dev: only one scanner tick runs even
      with `ACP_WORKERS=4`.
- [ ] 354 SDK tests + 13 dashboard tests still green; add 3-5 tests
      for the detectors (mock fixtures, no live DB).

---

## Other outstanding items (from before this session + still open)

### 1. DR TODOs (5 items)
See `deploy/dr/README.md` top section. Ordered:
1. terraform apply in AEGIS RG (DR sub)
2. Set `DR_STORAGE` in `/etc/acp-dr-sync.env` on vm-mirofish → run
   `sudo /usr/local/bin/dr-sync-image.sh` once to seed
3. `sudo ./scripts/dr-seed.sh` on primary (Key Vault + Blob one-time seed)
4. `sudo ./scripts/dr-backup.sh --install` (nightly pg_dump cron)
5. Cloudflare LB pools + practice drill

### 2. SDK release so loan-app picks up v43+ changes
Still-unresolved from v44 handoff. The live loan-app container runs
an older baked-in SDK; today's v43+ changes (Indic Q29 patterns +
CERT-In webhook) won't fire until loan-app rebuilds with the new SDK.

### 3. Phase A2 SOLID tests — remaining 13 of 18 controls
Q12/Q13/Q15/Q16/Q17/Q18/Q20/Q22/Q23/Q28/Q32/Q33/Q34. Phase A2 batch 1
(Q3/Q5/Q7/Q9/Q10) shipped in v45. 4-5 per session is the sustainable
cadence.

### 4. pgvector semantic-embedding classification
From v45 policy_llm: `embedding_classify()` added with offline hash
fallback. Real Azure OpenAI embedding provider still needs wiring to
be actually useful.

### 5. Framework canary URLs
Ops-only, customer-blocked.

---

## Known gotchas (carried forward + new from this session)

1. **Loan-app lazy graph init** — `build_graph()` only fires on first
   authenticated chat. Heartbeats + audit don't flow until someone
   POSTs `/api/v1/chat/stream` in an incognito window. (Prior sessions.)
2. **JWT expires during long sessions** — `loan.acpgovernance.com`
   shows `jwt_decode_failed` + 401 on chat. Fix: incognito window.
3. **ACP_MAX_ITERATIONS=15 default is too tight** — loan-app bumped
   to 100; document 50-100 as a better default for production agents.
4. **Sticky `stopped` state** — removed from STICKY_STATUSES in v38;
   if it resurfaces, check `db.py` STICKY_STATUSES set.
5. **Audit-log $0 cost** — architectural (SDK emits node-wrap BEFORE
   child LLM spans settle cost); v41/v42 added query-time join on
   trace_spans.
6. **VM auto-deallocation** — happened twice in this session alone
   (Apr 24 am, Apr 25 am). Recovery: `az vm start -g RG-ACP-DASHBOARD
   -n vm-mirofish` then `docker compose up -d` in
   `/home/azureuser/loan-agent/Loan-origination-Agents` (loan stack
   has no restart policy). Cause unknown — probably Azure
   subscription-level policy. Worth adding a restart-on-boot hook for
   loan compose in a follow-up.
7. **v53 new** — `processes` table is EMPTY on existing agents (pre
   auto-create). `trace_spans.process_name` is denormalized source of
   truth. Filter/join against trace_spans, not ProcessModel. If a
   future feature needs richer process metadata (tier, cost_today),
   seed the processes table by back-fill from trace_spans or wait
   for next agent onboarding to trigger auto-create.

---

## Deploy runbook (since v52.23 — Blob image distribution + auto-sync)

Canonical path from now on:

```bash
# Run on your laptop — assumes az CLI can reach the primary sub:
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
  --command-id RunShellScript --scripts "bash -c '
  git push origin HEAD:main
  sudo /usr/local/bin/acp-deploy.sh v54.X-monolith
'"
```

`acp-deploy.sh` does: `git pull` on rbi-git → `docker build` →
stop/rm/run acp-google with same mounts + env-file + both networks →
health check → DR sync (if `DR_STORAGE` set) → done.

### Per-tag bump (manual, pre-wrapper)

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish \
  --command-id RunShellScript --scripts "bash -c '
  sudo -u azureuser -i bash -c \"cd /home/azureuser/rbi-git && git pull --ff-only origin main\";
  cd /home/azureuser/rbi-git/acp-dashboard && docker build -t acpgovernance/acp:v54.X-monolith . 2>&1 | tail -3;
  docker stop acp-google 2>/dev/null; docker rm acp-google 2>/dev/null;
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:v54.X-monolith;
  docker network connect loan-origination-agents_loan-network acp-google;
  sleep 25;
  docker ps --filter name=acp-google --format \"{{.Image}} | {{.Status}}\";
  curl -sk https://dashboard.acpgovernance.com/api/health -o /dev/null -w \"health=%{http_code}\\n\"
'"
```

---

## Memory pointer

Auto-memory entries to load:

- `MEMORY.md` index (always loads) — includes pointer to
  `project_mythos_vision.md` (NEW this session) and
  `project_dr_subscription.md` (from Apr 24).
- `project_mythos_vision.md` — the "virtual analyst running the SOC"
  posture. Read this before starting v54 so the product framing
  stays consistent.

---

## File map (additions this session)

```
NEW  acp-dashboard/frontend/src/components/HierarchyFilterBar.tsx   [v53.0]
MOD  acp-dashboard/frontend/src/pages/AuditLog.tsx                  [v53.0]
MOD  acp-dashboard/frontend/src/pages/Traces.tsx                    [v53.0]
MOD  acp-dashboard/frontend/src/api/hooks/useAudit.ts               [v53.0]
MOD  acp-dashboard/frontend/src/api/hooks/useTraces.ts              [v53.0]
MOD  acp-dashboard/app.py                                            [v53.0 + v53.1]
MOD  acp-dashboard/db.py                                             [v53.0 + v53.1]
MOD  deploy/dr/cloud-init.yaml                                       [v52.25]
MOD  deploy/dr/runbook.md                                            [v52.25]
MOD  deploy/dr/README.md                                             [v53.2]
INSTALLED-ON-VM  /usr/local/bin/dr-sync-image.sh                     [Apr 25]
INSTALLED-ON-VM  /usr/local/bin/acp-deploy.sh                        [Apr 25]
INSTALLED-ON-VM  /etc/acp-dr-sync.env                                [Apr 25, placeholder]
```

---

*Session end: 2026-04-25, branch `claude/hungry-beaver-42306c`, HEAD
`2fc1d06` (+ next: v53.3 handoff commit adding this file). Working
tree clean after handoff commit.*
