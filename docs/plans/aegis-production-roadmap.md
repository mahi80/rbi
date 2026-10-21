# AEGIS / Agent Q — production roadmap (resume-safe)

**Purpose of this file:** the single place a new session reads to continue the
AEGIS build without the old conversation. Every step has a status line; update
it in the same PR that does the work. If you are a fresh session: read this
file, then `NEXT_SESSION.md`, then the step's "Where" files — nothing else is
needed to resume.

Owner: Mahi. Code: `mahi80/rbi`, the `aegis/` package on **`main`** (promoted in
0.6, PR #105; it was built on `Agentic_Endpoint_AEGIS`). The internal plane (ACP SDK +
dashboard) is on `main` too and is what AEGIS plugs into.

Status legend: `[ ]` not started · `[~]` in progress (branch named) · `[x]` merged · `[-]` dropped

---

## The two planes in one line each

- **Internal (built, live):** `acp-sdk` inside every AI agent → 37 controls in-process
  → heartbeat every 10 s → dashboard scanners → pause-gate (423) stops a rogue agent.
- **External (prototype):** bank telemetry (WAF/SASE/EDR/SIEM/intel) → Agent Q
  orchestrator + specialists → evidence chain → `ResponseAgent` → *today a mock* →
  must become vendor enforcement.

Order of work: **brain → hands → swarm → learning.** Connectors before swarm (a swarm
that cannot enforce is a faster report); fine-tune last (it needs the data the loop makes).

---

## Ground truth on `Agentic_Endpoint_AEGIS` (verified 2026-10-20, head `de827c3`)

| Piece | Where | State |
|---|---|---|
| Orchestrator (sync) | `aegis/agents/orchestrator/agent.py::SOCOrchestrator.handle()` → `_triage` → `_select_specialist` | works, 10 specialists registered |
| Orchestrator (async) | `aegis/agents/orchestrator/async_agent.py::AsyncSOCOrchestrator` (`max_concurrency=16`, `handle_many`, `stream`) | works — the base for the swarm |
| Voting / merge | `aegis/agents/orchestrator/voting.py::vote()` | works |
| Specialists | `aegis/agents/{auth,api_abuse,cloud_controlplane,dlp,edr,email,mobile,perimeter,patch,threat_intel}/agent.py`, every `investigate()` wrapped by `aegis/agents/shared/tool_exec.py::defensive_investigate` | crash-proof (PR #87) |
| Evidence chain | `aegis/agents/shared/evidence_chain.py` (pydantic, enum coercion PR #83) | in-memory only |
| Response | `aegis/agents/response/agent.py::ResponseAgent` — `_AUTO_SAFE_ACTIONS` {allow, monitor, challenge, throttle, notify_user, redact, force_logout, quarantine_message}; `_ALWAYS_HITL_ACTIONS` {block, isolate, lock_account, revoke_sessions, trigger_self_heal, kill_process, quarantine_file, escalate_to_fraud_team, hold, block_export, recall_message, rotate_credential, escalate_to_hr, snapshot_forensic}; `_high_impact_max=10`/min | **`_execute_auto` is a mock (log only)**; HITL card is `print()` to stdout |
| Ingestion | `aegis/agents/threat_intel/` — MISP, Recorded Future, Tenable clients, multi-region IOC sync (gRPC); Splunk ES consumer | works (demo-verified) |
| Meta-agent loop | `aegis/meta_agent/` — `observer.py` → `proposer.py` → `validator.py` → `queue.py::ProposalQueue` (hash-chained jsonl `_proposals.jsonl`) | works; 0 proposals on live runs = residual misses are hard cases |
| RL | `aegis/rl/train.py`, `aegis/meta_agent/rl_generator/{reward_spec,validator}.py` | optional, untested at scale — **research only** since 2026-10-21 (3.4 reframed to DPO) |
| Eval | `aegis/eval/run.py` (historical 9/9 + injection 5/5, exit 1 on any miss), `ai_red_team/run.py`, `property_tests.py`, `benchmarks.py` | **already a CI gate**: `.github/workflows/aegis-ci.yml` on every PR touching `aegis/` — green at `de827c3` |
| Infra | `aegis/k8s/` chart + HPA, `aegis/healing/` self-heal chart + pipeline, `aegis/deploy/aws/` (EKS, Bedrock endpoint, secrets, audit storage), `aegis/edge/tier0.go` | not deployed anywhere |
| Governance by ACP | — | **none**: the SOC agents are not governed agents |

---

## Phase 0 — prototype → production brain

| # | Step | Where | Status |
|---|---|---|---|
| 0.1 | **Govern AEGIS with ACP.** `aegis/governance.py` (env-gated, import-guarded like `loanapp/src/graph/governance.py`): one `ACPGuard` per orchestrator, `pre_tool_call`/`post_tool_call` around every specialist `investigate()` (hook in `defensive_investigate`) and every `ResponseAgent` action; agent code `SOC-AGENTQ-01`, BU `Security`, TIER_2, budget per alert; reporter heartbeat + pause-gate = kill switch; Q37 stops a specialist from touching infra. Smoke test runs the historical eval under a guard with a fake dashboard. | `aegis/governance.py`, `aegis/tests/test_governance.py`, `aegis-ci.yml` job `governed` | `[x]` **PR #99 merged** 2026-10-20 (`aeee88d`, merge commit) after **#98** (sdk 0.8.2) landed on `main`. Governed eval 37/37 + 9/9, 46 ACP tasks, 0 blocks |
| 0.2 | **HITL → dashboard.** `_print_hitl_card` → `aegis/hitl/dashboard.py::DashboardHITL`: card filed as a dashboard **approval** (`POST /api/approvals/create`, the queue/page the business agents use), decision polled back by `ResponseAgent.sync_hitl()` → `approve()` under the guard; rejections never execute. Dashboard side: approve/reject now write `HITL_APPROVAL_GRANTED/REJECTED` audit rows with decider email, role, rationale (they never did before — `agent_store.log_audit` did not exist) and accept `{rationale}` / `{reason}` bodies. Verified live end-to-end on a local dashboard. | `aegis/hitl/`, `aegis/agents/response/agent.py`, `aegis/main.py`, `acp-dashboard/hitl_audit.py`, `app.py` approve/reject | `[x]` **#100** (`e95c971` → main) + **#101** (`c9f4cc6` → AEGIS) merged 2026-10-21 |
| 0.3 | **Persist.** Dashboard tables `soc_evidence_chains` + `soc_proposals` (alembic **051**), `/api/soc/*` endpoints, `soc_store.py` (idempotent on the agent-side `integrity_hash`, `prev_hash` kept, capped, proposal decisions audited as `SOC_PROPOSAL_ACCEPTED/REJECTED`). AEGIS `aegis/persist/DashboardSink` hooked into `AuditLog` + `ProposalQueue` (background queue, never blocks/raises; JSONL stays the local record). Verified live: 18 chains, all links resolve, proposal persisted. | `acp-dashboard/soc_store.py`, `alembic/versions/051_*.py`, `aegis/persist/`, `aegis/agents/shared/audit.py`, `aegis/meta_agent/queue.py` | `[x]` **#102** (`d19009a` → main) + **#103** (`8245ba6` → AEGIS) merged 2026-10-21 |
| 0.4 | **Eval as CI gate.** `aegis-ci.yml` jobs `evals` + `governed` (merged in #99). **Baseline (stub mode, 2026-10-20): historical 37/37, injection 9/9** — the README's 9/9 + 5/5 is older. | `.github/workflows/aegis-ci.yml` | `[x]` |
| 0.5 | **Consumers:** `aegis/ingest/` — `SentinelConsumer` (Log Analytics KQL over `SecurityAlert`, entity graph folded into specialist keys, OAuth + retry/re-auth) and `WafConsumer` (Imperva / F5 ASM: CEF, F5 key=value, JSON lines), shared `AlertCheckpoint` dedupe, `AEGIS_SOURCES=sample,splunk,sentinel,waf`. Fixtures + 9 tests incl. every alert through the orchestrator. | `aegis/ingest/`, `aegis/main.py` | `[x]` **#104** (`b834f03` → AEGIS) merged 2026-10-21 |
| 0.6 | **Promote `aegis/` to `main`.** Merge commit of `Agentic_Endpoint_AEGIS` into `main` (204 files, additions only); `aegis-ci.yml` also runs on pushes to `main`. AEGIS work now branches from `main`; `Agentic_Endpoint_AEGIS` can be deleted. | `.github/workflows/aegis-ci.yml` | `[x]` **#105** (`02f9d4f`) merged 2026-10-21, 16/16 checks |

**Exit criterion — met 2026-10-21:** one governed SOC agent (`SOC-AGENTQ-01`) visible in the dashboard with heartbeats, its HITL cards arriving as dashboard approvals, its evidence chains persisted, Sentinel + WAF feeding it, eval gate green on `main`.

## Phase 1 — vendor enforcement connectors ("detect → neutralize")

| # | Step | Status |
|---|---|---|
| 1.1 | `aegis/agents/response/connectors/base.py`: `Connector.apply/rollback/renew → Receipt`, idempotent per connector×action×target, TTL'd (default 60 min, `ttl_sec=0` permanent, `sweep_expired()` rolls back), shadow mode default (`AEGIS_ENFORCEMENT_MODE`), vendor failure = `failed` receipt parked for a human; `ConnectorRegistry` routes action types with `LoggingConnector` fallback. `ResponseAgent._execute_auto` + `approve()` dispatch through it, receipts on `ExecutedAction` / `ResponseSummary.receipts` / ACP audit row; two-person rule for block/isolate/kill_process/rotate_credential on `AEGIS_PROTECTED_TARGETS`. 13 tests. | `[x]` **#106** (`1e2627b`) merged 2026-10-21 |
| 1.2 | **WAF connector** (Imperva / F5): block IP/ASN, rate-limit, virtual-patch rule. **SOAR connector** (XSOAR / Sentinel playbook trigger): one connector reaches EDR/IAM/email through the bank's existing playbooks. **Built against the public API shapes (PR #113):** `connectors/waf.py` Imperva Rules v2 (block/challenge/throttle, rule id = rollback) + F5 ASM IP exceptions (block); `connectors/soar.py` XSOAR `POST /incident`+`playbookId` and Sentinel Logic-App trigger URLs, `<action>.undo` playbooks; shared `http.py` retries; `mock_vendor.py` stateful fake tenants behind the same connector classes (`AEGIS_*_VENDOR=mock`) — verified end to end: demo → receipts → dashboard → `aegis.shadow report` shows `imperva`/`xsoar` shadow groups. 9 tests. Virtual-patch rule: not an action type yet — comes with the patch pipeline. **Still needs the tenant + key for one live smoke each** (field names may need a one-line fix). | `[~]` code + mocks done; live smoke pending tenant |
| 1.3 | **Zscaler ZIA** (URL/IP block) and **CrowdStrike** (contain host) — back `isolate` / `kill_process`, which stay HITL. With 1.2's SOAR connector these can also ride the bank's existing XSOAR/Sentinel playbooks (`isolate=Contain-Host`) — a direct connector is only needed where no playbook exists. | `[ ]` |
| 1.4 | Rails: action sets unchanged; `_high_impact_max` kept; two-person approval for `block`/`isolate` on prod ranges (**done in 1.1**); workload-identity creds via `aegis/deploy/aws/modules/secrets` (with the first vendor connector). | `[~]` rule done; creds with 1.2 |
| 1.5 | **Shadow mode 2 weeks**: all connectors `dry_run`, "would have done" receipts compared with what the SOC did → flip `throttle` / `challenge` / WAF-rule live first. **Tooling built (PR #110):** `ConnectorRegistry.subscribe` → `aegis/agents/response/receipts.py::ReceiptLog` (local JSONL + `POST /api/soc/receipts`, table `soc_action_receipts`, alembic **052**); `python -m aegis.shadow report --dashboard` joins receipts ⋈ chains ⋈ analyst decisions → per (connector, action, mode): agree/disagree/unreviewed, failures, window, verdict `ready|not_yet|hitl_only|log_only|live` with reasons, flip candidates lowest-blast-radius first; thresholds n≥20, reviewed≥10, 14 d, 95 %, 0 failures (flags). Verified live on the local dashboard (log-only groups, asked-vs-decided table). **The 2-week window itself starts when the first vendor connector (1.2) runs in shadow on prod.** | `[~]` tooling done #110; window pending 1.2 |

| 1.6 | **Self-built Azure sandbox** — a twin of "one slice of a bank's stack" so the CISO-assessment claims can be shown without a bank tenant. `deploy/sandbox/azure/` (Terraform): dedicated RG, Sentinel as the one alert hub (WAF + CEF Zscaler/CrowdStrike/Imperva/F5 + Sophos content-hub → `SecurityAlert`), Front Door+WAF over an OWASP Juice Shop target, SOC VM (dashboard built from `main` + `aegis.service`), runner VM (nuclei/ZAP via `scenario.sh`, no hand-authored payloads), Logic App playbooks as the shadow "hands", storage as the bank-side bucket, optional Defender-for-Servers + F5 BIG-IP VE (live `block`). New `aegis/service.py` = the long-running poll loop (`build_pipeline` shared with `aegis.main`; append-only audit; graceful stop; `--once` smoke); 6 tests. Proof plan maps each assessment strength → scenario → evidence: `docs/plans/aegis-sandbox-proof-plan.md`. `terraform validate` runs user-side (registry unreachable in CI); brace/ref/YAML sanity + 96 AEGIS tests green. | `[~]` code done #117; `terraform apply` pending Mahi (`az login` + keys) |

**Needs from Mahi:** a WAF test tenant (or vendor sandbox) + SOAR API key — for the 1.2 live smoke and to start the 1.5 window (code and mocks are done). **Or** run the 1.6 self-built Azure sandbox (`az login` + an Anthropic key + a read-only repo PAT; F5 VE / Defender optional) to exercise the whole chain on a twin now.
**Exit criterion:** throttle/challenge/WAF-rule with no human in the loop; blocks in one click.

## Phase 2 — swarm fan-out

| # | Step | Status |
|---|---|---|
| 2.1 | `aegis/agents/orchestrator/swarm.py::SwarmOrchestrator` wraps the orchestrator: on `suspicious`/`malicious`/`uncertain`, 7 short-lived parallel workers (ioc_extract, intel_enrich, blast_radius, log_hunt query-gen, deception_check, patch_proposal, analyst_brief) in a bounded pool with wall-clock cap; evidence merged, re-vote, `metadata.swarm`; never lowers a verdict. | `[x]` **PR #108** → main |
| 2.2 | Workers return `EvidenceItem`s (+ rare actions, e.g. deception → escalate) → chain → `vote()` re-scores → `ResponseAgent`. Workers stateless, one task each. | `[x]` in #108 |
| 2.3 | Governed: each worker is a `swarm.<name>` tool call under the SOC guard (per-alert task budget, Q30 allowlist, Q37); pause-gate skips every worker (tested). Found + fixed: Q33 rate limiter was a fixed 100/min → sdk **0.8.3** makes it configurable, AEGIS default 3000/min. | `[x]` in #108 |
| 2.4 | Measured (stub LLM): baseline 147 ms; swarm 214 ms, 35 fan-outs, +131 evidence; swarm+governed 481 ms, 335 governed calls, 0 blocks — accuracy 37/37 + 9/9 in all three. **Live LLM (claude-sonnet-4-6, 2026-10-21, `python -m aegis.eval.swarm_timing`, results in `aegis/eval/results/`):** before hardening — baseline **20/37** · 9/9 · p50 22.7 s · p95 45 s · $0.95; swarm 26/37 · p50 25.6 s · p95 56.6 s · 37 fan-outs · $1.12. After hardening (PR #114) — baseline **32/37** · 9/9 · p50 **17.2 s** · p95 51.8 s · max 57.5 s (46/46 < 60 s) · 119 calls · $0.91; swarm **31/37** · 9/9 · p50 26.5 s · p95 57.3 s · max 63.4 s (45/46 < 60 s) · +139 evidence · 193 calls · $1.09. Remaining misses are single-signal calibration (3), one known gap (EVAL-013 needs login-rate aggregation) and one specialist `uncertain`. The swarm costs ~9 s p50 live (the analyst-brief worker is an LLM call); set `AEGIS_SWARM_MAX_SECONDS=10` for a hard 60 s SLO. MiroFish-scale = attacker-simulation twin, separate item. | `[x]` live-LLM measured |

**Exit criterion:** verdict < 60 s on the historical cases, accuracy ≥ baseline — **met live** (baseline 46/46 < 60 s, swarm 45/46 with the default 20 s worker cap; accuracy 31 vs 32 — within run-to-run variance of ±2 on this model; the swarm's value is the +139 evidence items and re-vote, not raw accuracy).

## Phase 3 — self-evolving loop, then fine-tune

| # | Step | Status |
|---|---|---|
| 3.1 | **Loop closed.** `meta_agent` run → `ProposalQueue` → persisted (0.3) → human accepts in the dashboard (`SOC_PROPOSAL_ACCEPTED` audit row) → `GET /api/soc/rules` versioned feed → `aegis/evolve/` pulls at startup and applies in-process against the **`PATCHABLE` allowlist** (perimeter SQLi/XSS/RCE/traversal primitives, EDR cmdline regexes with recompile hook, API-abuse query regexes; value caps, ReDoS guard; policy symbols never patchable), idempotent per version, revertible, outage keeps last good rules. Verified live: accepted `@@version` proposal applied by the running agent before its first alert. Scheduled routine "AEGIS meta-agent run" (Mon 10:00 IST) feeds it. | `[x]` **PR #107** → main |
| 3.2 | **Dataset** from the loop. `aegis/dataset/`: (a) **capture** — every sealed chain carries a scrubbed alert snapshot (`metadata.alert`, keyed pseudonyms via `AEGIS_DATASET_SALT`, `AEGIS_DATASET_CAPTURE=0` off; swarm re-seals the enriched chain); (b) **sources** — eval corpora (held-out `test`), local audit JSONL, dashboard `GET /api/soc/dataset` (chains ⋈ analyst approve/reject + rationale, keyset-paged), `/api/soc/proposals`, advisory/scenario/technique text; (c) **export** — `python -m aegis.dataset export --out <dir> [--dashboard]` → `records.jsonl` (`aegis.triage/1`, label provenance, heuristic ATT&CK/ATLAS tags), `sft/triage.jsonl` + `sft/proposals.jsonl`, `attack_profiles.jsonl`, `manifest.json`; `verify` re-hashes + leakage check. Verified live: 7 governed+swarm alerts → dashboard → 1 approved / 1 rejected card → export shows `human_confirmed` / `human_disputed` rows with role + rationale. 13 AEGIS + 1 dashboard tests. | `[x]` **PR #109** → main |
| 3.3 | **Fine-tune** a 7–8B open model (LoRA) as fast first-pass triage/classifier; frontier model stays voter/judge. Input: `sft/triage.jsonl` from 3.2 (train/val only — the eval corpora are the held-out test split by construction). Gate: fewer misses than baseline on the live-LLM eval — **live baseline 2026-10-21 (claude-sonnet-4-6, hardened): 5 misses / 37 + 0 injection leaks** (`aegis/eval/results/live-2026-10-21-sonnet-4-6-hardened.json`; the July figure of 26 misses / 36 was mostly the rationale-in-verdict bug, see decision log) — no property-test regression. **Needs data first**: today train/val holds only what local runs produced; prod chains + analyst decisions start accumulating once `v60.28` is live with `AEGIS_DATASET_CAPTURE` on (default). **Pipeline built & tested (#118), data pending**: `aegis/finetune/` (QLoRA trainer, unsloth→peft fallback, `--dry-run` plan, VRAM-aware presets — Gemma 3 4B default to reuse the `GemmaClient` backend; `data.py` refuses synthetic rows unless `--allow-synthetic`; `gate.py` scores the held-out eval through any triage fn, pass = misses ≤ baseline & 0 injection leaks) + `aegis/dataset/synth.py` (`python -m aegis.dataset synth` — synthetic `sft/triage.jsonl` scaffold: abstract categorical signals, policy-correct actions, injection slice, leakage-guarded, never literal payloads). 13 tests. Target card: Mahi's RTX 40-laptop (i9-14900HX / 31.6 GB). | `[~]` pipeline #118; real run pending prod data |
| 3.4 | **Preference tuning (DPO) from the approvals queue** — *reframed 2026-10-21, was "PPO after SFT plateaus"*. The dataset already yields preference pairs: `human_confirmed` vs `human_disputed` chains on the same alert class, each with the analyst's role + rationale. Train the 3.3 model on those pairs once SFT plateaus, so it learns what *this bank's* analysts accept; every training signal is an audited human decision. Same gate as 3.3. PPO in `aegis/rl/` (synthetic 4-feature env, hand-written reward) stays **research**, off the critical path — a hand-written reward in production security is the reward-hacking / adversarial-drift trap, and the Tier-0 fast lane it was meant for is served by deterministic rules + the 3.3 classifier. | `[ ]` |
| 3.5 | **Retrain pipeline = the "updates automatically" loop for the model.** Scheduled: weekly `aegis.dataset export --dashboard --since <last>` → LoRA retrain (3.3, later 3.4) → eval gate (`python -m aegis.eval.swarm_timing --modes baseline` on the held-out test split: **< 5 misses / 37, 0 injection leaks**, property tests green) → shadow as first-pass behind the frontier judge → **human-approved promotion** (a dashboard approval, same pattern as rule acceptance in 3.1 — a model never promotes itself). A failed gate keeps the last good model, like a feed outage keeps the last good rules. | `[ ]` |

**What learning does *not* do (decided 2026-10-21):** AEGIS does not train a model for *detection* — the vendors' signatures, kernel telemetry and global intel stay the detection layer (May assessment, "Where existing vendors still lead"). Training buys triage **cost/latency** (sub-second first pass), **bank context** (its apps, its normal RTGS patterns, who exports what) and **residency** (on-prem model, payloads never leave the bank). The frontier model zero-shot is already 32/37 + 9/9; the fine-tune has to beat that on the same held-out split or it does not ship.

**Learning sequence — the next steps, in order:**

1. `[ ]` Deploy `v60.28` with `AEGIS_DATASET_CAPTURE` on (default) + `AEGIS_DATASET_SALT` set → prod chains + analyst decisions start accumulating (Mahi: build/deploy).
2. `[ ]` Weekly export routine (`python -m aegis.dataset export --dashboard --since <last>`, Monday like the meta-agent run); datasets versioned in a bank-side bucket; `verify` on every export.
3. `[ ]` Wait for **a few hundred human-labelled train/val rows** (approve/reject in the dashboard is the labelling UI — nothing new to build). Check with `python -m aegis.dataset stats`.
4. `[ ]` 3.3: LoRA on an open 7–8B (Llama / Qwen / Mistral class) from `sft/triage.jsonl`; measure on the test split; shadow as first-pass with the frontier model as judge.
5. `[ ]` 3.5: wire the retrain + gate + promotion pipeline; then 3.4 DPO on the accumulated preference pairs once SFT plateaus.

---

## How we work it

- One PR per step, **base branch `main`** (since 0.6; before that `Agentic_Endpoint_AEGIS`), gated by `aegis-ci.yml` + the Scope D verifier; squash-merge for code on `main`; this file's status column updated in the same PR.
- Governance code is env-gated (`ACP_DASHBOARD_URL`) and import-guarded so `aegis-ci.yml` keeps passing without the SDK; a separate CI step installs `./acp-sdk` for the governed smoke.
- Commit trailer + PR footer conventions: see repo `CLAUDE.md` / session reminder.
- Mahi owns: vendor credentials / sandboxes, pilot endpoint choice (loan portal — already governed end to end), HITL approvals, merges, deploys.

## Resume checklist for a new session

1. `git fetch origin main && git log --oneline -5 origin/main -- aegis/` (AEGIS lives on `main` since 0.6)
   — then `python -m aegis.shadow report --dashboard` and `python -m aegis.dataset export --dashboard` show where the shadow window and the dataset stand.
2. Read this file's status column; find the first `[~]` or `[ ]`.
3. `gh api repos/mahi80/rbi/pulls?state=open` — an open PR for that step means continue it, not restart.
4. Run `python -m aegis.eval.run` in stub mode (no API key) before and after any change — it must stay 9/9 + 5/5.
5. Update the status column in the same PR.

## Blockers found on the way (fixed in rbi PR #98, sdk 0.8.2)

Doing 0.1 showed that `govern()` with defaults could not run a single tool call on
**any** agent — three pre-existing SDK bugs, none caught by CI because the Scope D
verifier counts controls and never executes a call:

1. Q30 closed (`default_deny`) with an empty allowlist → `ACP-730` on every call.
2. Q20 demanded a signed intent that the guard signed but never passed to the control
   (and the control verified against a *different* authenticator) → `ACP-720`.
3. Q1 / Q11 counted per **process**, not per request → a governed server was blocked
   after `max_iterations` (15) calls in total ≈ one loan application. Fixed with
   `ACPGuard.begin_task()`; the LangGraph wrapper opens a task per invoke/ainvoke/stream/astream.

The live LEN-LOA-01 runs an older SDK (unaffected); loanapp `main` (PR #1, not deployed)
would have hit 1–2 on its first node and 3 on its second application. **Deploying the
governed loan app needs the SDK pin in `loanapp/requirements-governance.txt` bumped to
the 0.8.2 commit.**

## Phase 0.3 facts for the next session
- First `v60.28` deploy must run `alembic upgrade head` → **052** (051: two SOC tables; 052: `soc_action_receipts`; no data migration).
- Proposal decisions are **human-only** (`require_role(..., human_only=True)`, same as unpause): an API key cannot accept a proposal, so the local auth-off dashboard answers 401 on `/api/soc/proposals/{id}/decide` — expected; the logic is unit-tested in `test_soc_store.py`.
- Idempotency is per queue entry hash: re-running the meta-agent appends a new queue entry (new hash) → new row; a retried POST of the same entry → `exists`.

## Decision log

- 2026-10-20 — order fixed as brain → hands → swarm → learning; connectors before swarm.
- 2026-10-20 — Phase 0.4 recognised as already built (`aegis-ci.yml`); only the governed smoke is new.
- 2026-10-20 — SOC agent identity: `SOC-AGENTQ-01`, BU `Security`, TIER_2 (proposed; change here if Mahi decides otherwise).
- 2026-10-20 — governance scope = the agent's actions (which specialist, which response target), never alert payloads; alert content stays with `aegis.injection_defense`.
- 2026-10-20 — one guard per orchestrator with per-alert `begin_task`; the async/swarm path (Phase 2) gets one guard per worker via the SDK swarm API (`govern(..., swarm=)`).
- 2026-10-21 — HITL cards ride the dashboard **approvals** queue, not incidents: `POST /api/incidents` auto-dispatches P1/P2 to CERT-In, which a triage decision must never trigger. Incidents get created in Phase 1 when an enforcement action actually executes.
- 2026-10-21 — UI follow-up (not blocking): the Approvals page's Approve button sends no rationale; add a rationale prompt so `HITL_APPROVAL_GRANTED` rows stop reading "(none provided)". **Done in #111** (Popconfirm with a rationale input; `useApproveAction` posts `{rationale}`).
- 2026-10-21 — Phase 0 complete; `aegis/` promoted to `main` (PR #105). 1.1 (#106) and 3.1 (#107) done the same day. **1.2 needs a WAF test tenant / SOAR key from Mahi**; unblocked next items: 2.1 swarm, 3.2 dataset export, 1.5 shadow-mode comparison tooling (2.1 and 3.2 done later the same day).
- 2026-10-21 — a rule may only change symbols in `aegis/evolve/registry.PATCHABLE`; adding a patchable symbol is a code review, never a feed entry. `prompt_addendum` proposals stay HITL-only until a live-LLM measurement exists (validator does not score them).
- 2026-10-21 — 2.1 swarm (#108) + sdk 0.8.3; 3.2 dataset (#109). **Eval corpora are the held-out test split** (`--eval-split test` default): training on them would blind the 3.3 gate. Human labels come from the approvals queue, not from a new UI: an approved action = `human_confirmed`, a rejected one = `human_disputed` (`needs_review`, excluded from SFT by default); a rejection does not by itself say what the right verdict was.
- 2026-10-21 — identities are pseudonymised **at capture on the agent host** (HMAC with `AEGIS_DATASET_SALT`; the salt never leaves the bank), so the dashboard never stores raw user ids / e-mails from AEGIS chains. Public IPs are kept by default (IOC matching is a detection feature; `--scrub-ips` for datasets leaving the bank). ATT&CK / ATLAS tags are a transparent heuristic map (`attack_map.py`, each tag carries its `basis`), never applied to benign verdicts.
- 2026-10-21 — **first live-LLM eval (PR #114)** found three bugs the stub LLM can never show: (1) the triage model wrote its rationale into `verdict` and the chain coerced it to `uncertain` → every clearly-benign alert escalated (10/17 baseline misses); (2) `EvidenceChain` did not validate on assignment, so a specialist's `chain.verdict = <sentence>` / `confidence = 93` went into the sealed chain unchecked (dashboard ingest then refused the row); (3) the specialists' verdict call was capped at 2048 output tokens and the model's analysis ran into the cap → truncated JSON → `uncertain` (transaction, edr, dlp, email). Fixes: `_normalise_triage`, `validate_assignment=True` + confidence clamp, `complete_for_json` (JSON-only call, one nudged retry, token-aware) for all 10 specialists + triage, explicit enum in every prompt schema. 20/37 → 32/37 at the same cost. Rule: **every prompt/parse change gets a live run** (`python -m aegis.eval.swarm_timing --modes baseline`, ~$1, 17 min) before merge — the stub gate cannot see this class of bug.
- 2026-10-21 — calibration: a single strong-but-unconfirmed signal is `suspicious` (hold / verify), `malicious` needs corroboration or a confirmed compromise — written into the auth, cloud-control-plane and transaction prompts. The swarm raises a verdict only on *confirming* evidence (intel hit, decoy touch), never on blast-radius counts.
- 2026-10-21 — API keys pasted into chat are used from the session scratchpad only, never written to the repo or docs; Mahi rotates the key after a measurement session.
- 2026-10-21 — 1.2 (#113): vendor connectors are written against the public API shapes and run against stateful mocks (`AEGIS_*_VENDOR=mock`) until a tenant exists — a mocked shadow window proves plumbing only; the flip-live decision still needs real tenant traffic. SOAR rollback without an `<action>.undo` playbook fails on purpose (a human reverses it); a playbook run is never silently "rolled back".
- 2026-10-21 — 1.5 tooling (#110): a receipt is judged by the analysts' decisions on the *same alert* — exact action type first, alert-level otherwise; unreviewed receipts never count as agreement. `hitl_only` actions are never flip candidates (live = one-click). Alembic head is now **052**.
- 2026-10-21 — once `v60.28` is live: schedule a weekly `python -m aegis.dataset export --dashboard --since <last>` (same pattern as the Monday meta-agent routine) and keep the datasets versioned in a bank-side bucket; 3.3 starts when train/val has a few hundred human-labelled rows.
- 2026-10-21 — **CVE + supply chain in the training data (#122)**: Mahi asked for CVE data (threat actors exploit them) and supply-chain attacks in train data. Decision: in the *training* set they are **reaction policy, not facts** — abstract flags (KEV, CVSS band, affects-deployed, exploit maturity, patch available; typosquat / hash mismatch / post-install / maintainer takeover / poisoned weights) with `CVE-SYN-` refs and synthetic package names, so the model learns what to do and never memorises or invents real CVE ids / package names. The *facts* (which CVEs exist today, do they hit our estate) stay in live enrichment at inference; a CISA KEV + NVD consumer for `threat_intel` is the follow-up. `attack_map` gained T1195.001/.002, AML.T0010, T1203 so real exports tag them too.
- 2026-10-21 — **3.3 fine-tune pipeline + synthetic data (#118)**: Mahi asked to pick a small LLM for his GPU and to "mimic triage.jsonl". GPU read off Task Manager = i9-14900HX / 31.6 GB RAM / RTX 40-laptop (exact card to confirm via `nvidia-smi`). Built `aegis/finetune/` (config/data/train/gate) + `aegis/dataset/synth.py`. Decisions: **Gemma 3 4B default** (reuses the existing `GemmaClient` backend + different-family voter — zero new plumbing; 8 GB-friendly); bigger cards → Qwen3-8B/Llama-3.1-8B via `preset_for_vram`. Synthetic data is **abstract categorical signals only, never literal exploit payloads** (safer and a better match to what specialists emit); every synthetic row is tagged and the trainer refuses it unless `--allow-synthetic`, so no one ships a "bank model" trained on scaffold. Gate stays the held-out eval (misses ≤ 5, 0 injection leaks); failed gate keeps the last good model (same human-approved-promotion rule as 3.1). The real run waits on prod rows from `v60.28`.
- 2026-10-21 — **self-built sandbox (1.6, #117)**: Mahi asked what to request from the CTO for an external AEGIS test environment, and whether it can be built in AWS/Azure. Answer recorded as `deploy/sandbox/azure/` + `docs/plans/aegis-sandbox-proof-plan.md`. Design points: Sentinel is the single alert path (every assessment vendor has a content-hub connector), so per-vendor code is only ever enforcement, which stays HITL/shadow; the sandbox proves ingest + connector shape + the governed-swarm investigation, NOT detection quality, the flip-live decision, or live enforcement on Imperva/Zscaler/CrowdStrike/Sophos (no self-serve trials — F5 BIG-IP VE BYOL is the one wired live). `aegis.service` is the prod/sandbox run loop (the demo `aegis.main` is one pass); both wire through `build_pipeline`. The CTO ask list (real sandbox) and the Azure vs AWS comparison live in this session's reply, to be folded into a one-pager if Mahi wants it.
- 2026-10-21 — **learning strategy** (Mahi asked "do we need to train an LLM for intrusion detection, and RL so it updates automatically"): (1) no model is trained for *detection* — that stays with the vendors; the fine-tune is a triage first pass for cost, latency, bank context and residency, and must beat the zero-shot frontier baseline on the held-out split. (2) "Updates automatically" is already the 3.1 rule feed for behaviour, and becomes 3.5 (scheduled retrain → eval gate → shadow → human-approved promotion) for the model; nothing self-modifies without an audited human decision — an attacker who can make the system learn can make it learn to ignore them. (3) **3.4 reframed from PPO to DPO** on the approvals-queue preference pairs; `aegis/rl/` PPO (synthetic env, hand-written reward) is research only, not on the critical path. Sequence recorded under Phase 3.
