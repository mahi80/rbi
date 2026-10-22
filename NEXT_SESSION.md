# NEXT_SESSION — Handoff (session 2026-10-20)

One long session: WSL local run, the "Agent Q" autonomous-SOC direction, then a
rogue-agent audit of the loan originator that turned into **six merged PRs on
`main`** (SDK 0.7.2 → 0.8.1, Q37, rogue auto-pause) plus the first ACP-governed
commit on `mahi80/loanapp`. Prod was **not** redeployed — `main` is ahead of the
live image (see §2).

---

## TL;DR — what shipped / advanced

| Thread | State |
|---|---|
| **SDK honours the dashboard pause-gate** (423 Locked) — PR #92, sdk 0.7.2 | ✅ merged |
| **SQLAlchemy `<2.1` pin** (2.1 made psycopg v3 the default driver) — PR #93 | ✅ merged — CI alembic job green again |
| **Q26 host-based residency fix** (yours) — PR #91 | ✅ merged (main merged in, no history rewrite) |
| **Rogue-detector auto-pause** — PR #94 | ✅ merged, global flag OFF by default |
| **Q37 Agent Infrastructure Guard, step 1** (SDK control) — PR #95, sdk 0.8.0 | ✅ merged |
| **Q37 step 2** (blocks audited, `infra_attack` detector, infra auto-pause ON) — PR #96, sdk 0.8.1 | ✅ merged |
| **`mahi80/loanapp` governed as LEN-LOA-01** — loanapp PR #1 | ✅ merged (env-gated; prod loan VM not redeployed) |
| **loanapp CI `test` job green** — loanapp PR #2 | 🟡 open, your merge |
| **Monolith image `v60.28`** carrying all of the above | ⏳ not built — prod still `v60.27-monolith` |
| **WSL local run** (`run-wsl.sh`, local-only) | ✅ working end-to-end on your Ubuntu-24.04 WSL |
| **Claude Docs**: "Agent Q — Autonomous SOC Architecture", "ACP Local Setup on WSL Ubuntu" | ✅ written |
| Tests on `main` @ `337c845` | SDK **686/686**, dashboard **847/847**, verifier gate green |
| **2026-10-22 addendum (§0b)**: data + first gate PASS, swarm Phase 2, retrain loop, HITL card, KEV/NVD — PRs #118–#145 | ✅ merged; AEGIS **195** tests |
| **2026-10-22 afternoon (§0c)**: fault-injection gate, Q↔AEGIS bridge, editions + ServiceNow/file HITL, both READMEs rewritten, **Cloudflare/AWS/Azure WAF**, **agentic-attacker response** (fingerprints, retry-after-stop, tiered auto-block) — PRs #146–#152 | ✅ merged; AEGIS **271** tests, fault injection 16/16 |

---

## 0. Evening addendum (2026-10-20 → 21): AEGIS Phase 0 built end to end, `aegis/` promoted to `main`; then 1.1, 3.1, 2.1, 3.2, 1.5 the same day

Everything below §1 still holds; this is what came after it. Full per-step status: `docs/plans/aegis-production-roadmap.md`.

**Where AEGIS stands at the end of 2026-10-21 (all on `main`, nothing deployed):** Phase 0 complete; 1.1 connector contract (shadow mode); 1.5 shadow comparison tooling (window not started); 2.1–2.3 swarm; 3.1 live rule feed; 3.2 dataset capture + export. **Every remaining item needs an input:** a WAF test tenant + SOAR key (1.2/1.3, which also starts the 1.5 window), an LLM API key (2.4 live-LLM swarm timing), or the `v60.28` deploy (3.3 fine-tune data accumulates only in prod). Resume: `docs/plans/aegis-production-roadmap.md` → "Resume checklist".

| PR | Target | What |
|---|---|---|
| #98 sdk **0.8.2** | main | `govern()` with defaults could not run a single tool call: Q30 closed with an empty allowlist (ACP-730), Q20 intent signed but never passed (ACP-720), Q1/Q11 counted per process (blocked after 15 calls ≈ one loan application). Fixed; `get_guard()`, `begin_task()`; LangGraph opens a task per invoke/ainvoke/stream/astream. **loanapp pin must move to the 0.8.3 commit `e9c3956` (was `9c7f667` for 0.8.2).** |
| #99 | AEGIS | **0.1** `aegis/governance.py` — SOC brain governed as `SOC-AGENTQ-01` (orchestrator, 10 specialists, response points under `ACPGuard`; pause-gate = kill switch) |
| #100 / #101 | main / AEGIS | **0.2** HITL cards → dashboard approvals; decisions synced back (`sync_hitl`); approve/reject now audited (`HITL_APPROVAL_GRANTED/REJECTED` — they never were) |
| #102 / #103 | main / AEGIS | **0.3** alembic **051** `soc_evidence_chains` + `soc_proposals`, `/api/soc/*`, `aegis/persist/DashboardSink` |
| #104 | AEGIS | **0.5** `aegis/ingest/` Sentinel (KQL) + WAF (Imperva / F5 ASM) consumers, shared dedupe checkpoint |
| #105 | main | **0.6** merge commit promoting `aegis/` to `main`; `aegis-ci.yml` runs on `main` |
| loanapp #2 | loanapp main | CI `test` job fixed (secrets at import, intake split) |
| #106 | main | **1.1** `aegis/agents/response/connectors/` — `Connector.apply/rollback/renew → Receipt`, idempotent + TTL'd, shadow mode default (`AEGIS_ENFORCEMENT_MODE`), `ConnectorRegistry`; two-person rule for block/isolate/kill_process/rotate_credential on `AEGIS_PROTECTED_TARGETS` |
| #107 | main | **3.1** self-evolving loop closed: accepted proposals → `GET /api/soc/rules` → `aegis/evolve/` applies at runtime against the `PATCHABLE` allowlist (revertible, ReDoS-guarded) |
| #108 sdk **0.8.3** | main | **2.1** `SwarmOrchestrator` — 7 governed short-lived workers per suspected alert, merged evidence, re-vote, never lowers a verdict; Q33 rate limiter now configurable (`ACP_RATE_LIMIT`, AEGIS 3000/min — the fixed 100/min blocked the SOC agent after 11 alerts) |
| #114 | main | **2.4 live-LLM eval** (sonnet-4-6): 20/37 → **32/37** after fixing three live-only bugs (rationale-in-verdict coercion, unvalidated chain assignment, 2048-token verdict truncation) + calibration; `python -m aegis.eval.swarm_timing`; results in `aegis/eval/results/`; 3.3 gate baseline = 5 misses / 37 |
| #113 | main | **1.2** Imperva/F5 WAF + XSOAR/Sentinel SOAR connectors against the public API shapes, stateful mock tenants (`AEGIS_*_VENDOR=mock`) — live smoke pending the real tenant + key |
| #111 | main | Approvals page: rationale prompt on Approve (audit rows + dataset `human_confirmed` rows now carry the reason) |
| #110 | main | **1.5** receipts logged + shipped (`soc_action_receipts`, alembic **052**), `python -m aegis.shadow report` — receipts ⋈ chains ⋈ analyst decisions → what is ready to flip live |
| #109 | main | **3.2** `aegis/dataset/` — scrubbed alert snapshot captured into every sealed chain (`metadata.alert`), dashboard `GET /api/soc/dataset` (chains ⋈ analyst decisions), `python -m aegis.dataset export/verify` → `records.jsonl` + SFT views + manifest; eval corpora held out as the test split |

All verified live against a local dashboard (approvals, audit rows, persisted chains, dataset export with analyst decisions). Prod is still `v60.27-monolith` — the `v60.28` deploy now also needs `alembic upgrade head` (052) and the **loanapp pin on the sdk 0.8.3 commit (`e9c3956`)**. Remaining AEGIS items: 1.2/1.3 vendor connectors (need a WAF test tenant + SOAR key from Mahi — the 1.5 shadow window starts with the first one), 2.4 live-LLM swarm timing (needs an API key), 3.3 fine-tune (needs the data 3.2 now collects — starts accumulating once `v60.28` is live).

## 0b. Addendum 2026-10-21 → 22: realistic training data, first gate PASS, swarm Phase 2 complete, retrain loop, KEV/NVD

Everything in §0 still holds. Full per-step status + decision log: `docs/plans/aegis-production-roadmap.md` (read the 2026-10-22 entries). All on `main`, nothing deployed.

| PR | What |
|---|---|
| #118–#130 | 3.3 fine-tune pipeline (`aegis/finetune/`: QLoRA Qwen3-8B on the RTX 4080, `run_local.sh`, gate = 37 historical + 9 injection + tracked corpora) and **`aegis.dataset build-public`** — realistic data from SigmaHQ + OTRF + product-native envelopes for the whole CISO stack (CrowdStrike, Sophos, Defender/Sentinel/MDI/MDCA/MDO, Zscaler ZIA/ZPA, Imperva/F5, XSOAR) + corroboration rows (≥2 strong signals rule) + injection; four label-leak classes found by reading `gate.json → raw_for_misses` and fixed |
| #131–#134 | agentic-attacker corpus (`importers/agentic.py`, 11 client stacks as *context*, `eval/agentic_chains` 13 cases tracked), TLS identity rows (fake-cert / token-forgery / CT watch), endpoint rows (sensor tamper, ransomware canary, infostealer, removable media, mobile posture, kiosk; `eval/endpoint_chains` 8 tracked) |
| — | **First gate PASS** — `triage-qwen3-8b-public-v3`: historical **33/37**, injection **9/9** (= live sonnet baseline 32/37). Mahi is running **public-v4** (50k × 2 epochs, ~15 h) — read its gate line when pasted |
| #135, #137 | runtime loads a LoRA adapter (`LLM_BACKEND=local AEGIS_LOCAL_4BIT=1 AEGIS_MODEL=<adapter>`); walkers + twin in the Q30 allowlist |
| #136, #138, #140, #141 | **Phase 2 swarm complete on the mock tenant**: 2.4b tiered latency (inline enrichers ≤ 60 s; async `Investigator`), 2.5 six walkers → `BlastGraph` + `choke_edges`, 2.6 min-cut `plan_mitigation` (HITL policy, rollback, immediate auto-safe), 2.7 `ContainmentLoop` off HITL decisions, 2.8b campaign context before triage, 2.9 attacker-simulation twin (exposure vs with-plan → `plan_effectiveness`), `python -m aegis.eval.investigation_quality` CI gate 6/6 |
| #139 | `RESUME=1` / `--resume` for a died training run |
| #142 | **2.8c** `vuln_discovery/client_exposure.py` 14 per-stack checks → findings; **2.8d** stack canaries in the honeytoken registry (`AEGIS_STACKS=react,django,…`) |
| #143 | **3.5 retrain pipeline** `python -m aegis.finetune.retrain run|shadow|propose|sync|promote|status` — export → build → train → gate → shadow (only on analyst decisions newer than the export) → `model_promotion` proposal in the approvals queue → `sync` moves `$RUNS/retrain/current.json`; service reads `AEGIS_MODEL_POINTER` |
| #144 | **HITL card shows the investigation**: `POST /api/approvals/{id}/context`, `components/InvestigationPanel.tsx` (blast graph by hop, plan table, twin bars, containment timeline) |
| #145 | **CISA KEV + NVD 2.0 + EPSS consumer** `threat_intel/cve_feeds.py` (`AEGIS_CVE_INTEL=1`, `NVD_API_KEY`, cache `~/.cache/aegis-threat-intel`); `dependency_scan(manifest, intel=…)` live CPE matches |

**Env flags added this stretch** (SOC host): `AEGIS_INVESTIGATE=1`, `AEGIS_INVESTIGATE_MAX_SECONDS`, `AEGIS_INVESTIGATE_WORKERS`, `AEGIS_TWIN=1` (+`_PERSONAS`, `_ROUNDS`), `AEGIS_CAMPAIGN_CONTEXT=1` (+`_WINDOW_MIN`), `AEGIS_MOCK_SPREAD` (mock tenant only), `AEGIS_STACKS`, `AEGIS_CVE_INTEL=1`, `NVD_API_KEY`, `AEGIS_TI_CACHE`, `AEGIS_MODEL_POINTER`.

**Still blocked on inputs (unchanged):** real `TelemetrySource` adapters (walkers run on `MockTenant`), vendor WAF/SOAR tenant + key (1.2 live smoke, 1.5 window), analyst-labelled export (needs `v60.28` live), `terraform apply` for the sandbox (1.6).

## 0c. Addendum 2026-10-22 afternoon: hardening, bridge, editions, cloud WAFs, agentic-attacker response

All on `main` (head `50bcdc6`), nothing deployed. Decision log: `docs/plans/aegis-production-roadmap.md` (2026-10-22 entries).

| PR | What |
|---|---|
| #146 | **Exception-handling + logging audit** across specialists / voter / audit / swarm / walkers / twin / governance; `SOCOrchestrator._degraded_chain` (LLM outage → `uncertain`, confidence 0, `escalate`, HITL — never auto-closed); audit-log write failure fails closed; **`python -m aegis.eval.fault_injection`** CI gate (16 scenarios: each dependency failing in turn, every one must survive / stay safe / stay loud) |
| #147 | **Q ↔ AEGIS bridge**: `GET /api/soc/events` (rogue alerts ∪ governance blocks ∪ pauses) → `aegis/ingest/acp.py::AcpGovernanceConsumer` (`AEGIS_SOURCES=acp`) → `orchestrator/control_plane.py` deterministic fast path (Q37 `ACP-737` / `infra_attack` → `malicious` 0.97, escalate + isolate + rotate_credential); KEV/NVD publisher → `POST /api/cyber-risk/threat-intel/ingest` → threat-impact scan reads seed + fetched advisories. **Scope note:** Q37 + threat-impact cover SDK-governed (internal) agents only; external attacker agents are AEGIS's behavioural detection |
| #148 | **Editions** `AEGIS_EDITION=external\|soc\|full` (`aegis/edition.py`: defaults + contradiction checks, feature matrix); HITL transports `AEGIS_HITL_TRANSPORT=dashboard\|servicenow\|file\|stdout` (`hitl/base.py`, `servicenow.py`, `filequeue.py`) — a bank can run the external detection agent with no ACP dashboard at all |
| #149, #150 | `aegis/README.md` and root `README.md` rewritten for readers (five-minute offline run verified, sandbox onboarding table, connecting-a-bank order, honest limits); ops runbook → `docs/operations.md`, platform/SDK roadmap → `docs/roadmap.md`; Forrester/competitor section, changelog and April verification log removed |
| #151 | **Cloudflare, AWS WAF (WAFv2), Azure Front Door / App Gateway WAF** — read (Logpush/GraphQL, WAF logs, diagnostics incl. Event Hub `records`, `.gz`) and act (`connectors/cloud_waf.py`; AWS/Azure by **list membership** of bank-wired IP sets / AEGIS-owned custom rules, Cloudflare per-IP access rules; SigV4 in `cloud_auth.py` verified against AWS's published example + botocore; LockToken / etag retry; pre-existing entries never removed; mocks `AEGIS_WAF_VENDOR=mock-cloudflare\|mock-aws\|mock-azure`). **Bug found by the first live-mode run:** chains carried symbolic targets (`block -> source_ip`) so every live WAF action — Imperva/F5 too — would have failed; `agents/shared/targets.py` resolves them at seal time |
| #152 | **Agentic-attacker response**: client fingerprints (JA4/JA3 from Cloudflare + AWS logs; header-order hash correlation-only) key campaign context; *retry-after-stop* measured (rotations, mutations, median seconds); `orchestrator/adaptive.py` fast path → `malicious`, `block <ip>`, `block fp:<tls>;ua:<exact UA>` or `challenge fp:<tls>`, `escalate`; fingerprint enforcement on Cloudflare custom rules + AWS AEGIS rule group (`AEGIS_AWS_WAF_RULE_GROUP`), IP-only WAFs → `unsupported` → human; **tiered autonomy** `AEGIS_AUTO_BLOCK=off\|shadow\|live` (default **shadow**; separate from `AEGIS_ENFORCEMENT_MODE`): narrow external target, malicious ≥ 0.90, no voter dissent, ≤ 50/h, TTL 15 min, `auto-shadow` receipts scored in the shadow report. Campaign context now on even with the swarm off. **Collateral bug found live and fixed:** customers sharing a browser JA4 with a blocked user were counted as its retries — only attack-shaped requests count, fingerprints seen on ≥ 2 benign clients or with a `Mozilla/` UA are never enforced. Sandbox fixture `aegis/ingest/fixtures/agentic_rotation.jsonl`: agent caught on its 4th request (12 s), all 4 pool IPs + one fp rule blocked, customers untouched |

| #153 | this handoff section |
| #154 | **Streaming ingest**: push receiver (`aegis/ingest/http_push.py`: `/ingest/cloudflare` Logpush, `/ingest/firehose` Kinesis Firehose HTTP endpoint, `/ingest/waf` any forwarder, `/ingest/alerts`, `GET /ingest/blocklist` for edge enforcers, `/healthz`; token required off loopback; 503 backpressure), Azure Event Hub reader (`eventhub.py`), service wakes on push (`stream pass`, verdict 11–31 ms after a batch arrives with a 30 s poll). Fault injection 18/18 |
| #155 | **Purple-team benchmark** `python -m aegis.eval.purple_team` (CI gate): adaptive attackers + customers vs the real pipeline; auto-block vs analyst @ N s. Found and fixed: NAT customer inheriting the attacker's verdict, honeytoken chain blocking only the IP, browser-driven agent returning on a pre-detection IP. 5/5 gated campaigns, zero collateral; credential stuffing / BOLA / low-and-slow reported **undetected** |
| #156 | closed — duplicate of #157 from a parallel run (its idea to keep: default approvals-journal location under `ACP_HOME` / `~/.aegis` instead of cwd — not yet ported) |
| #157 | **Pending approvals survive restarts** — journal in `BaseHITL` (`AEGIS_HITL_STATE`) |
| #158 | **Credential-stuffing fast path** (`orchestrator/auth_abuse.py`): auth-form writes per client ≥ 8 / 60 s → throttle + challenge + escalate, never a block |
| #159 | purple-team harness measures the model the caller selects (`LLM_BACKEND=local AEGIS_MODEL=<adapter>`) — it was always the mock |
| #160 | **BOLA from API-gateway logs**: `ingest/apigw.py` → `agents/api_abuse/object_walk.py` + `ownership.py` → `orchestrator/bola.py`; push `/ingest/apigw`; purple team 7/7 |
| #161 | **TLS ↔ user-agent consistency** (`agents/shared/tls_client.py`): JA4 judged against the browser the UA claims (reference `AEGIS_JA4_DB` → learned from benign traffic: honest automation = library, ≥ 3 browser UAs = shared / middlebox → structural: no ALPN, http/1.1 first, no TLS 1.3, few extensions); `orchestrator/spoofed_client.py` fast path (lie + WAF-stopped or auth write → `suspicious`, `challenge fp:ja4:<v>;ua:<UA>`, never a block); client actions follow a spoofed `Mozilla/` UA by that challenge; auth-burst counts a *consistent* browser UA per IP+UA (fp+UA on a real browser = every customer on the build). Bare-fingerprint challenge also held back by the estate's long memory (a partner's hourly sync outside the 30-min window — collateral found by the benchmark). Purple team **10/10**: three spoofing campaigns contained at step 2–3 (without the check: step 11, and slow spoofed stuffing never detected); crowd now has a partner integration + corporate TLS-proxy staff, zero collateral. Sample data: `ingest/fixtures/tls_spoofing.jsonl`, `ja4_reference.sample.jsonl` (invented JA4s) |
| #162 | **What leaves over TLS — network sensor (NDR)**: `ingest/ndr.py` (Zeek ssl/conn/x509 JSON, Suricata EVE tls/flow, generic proxy/firewall JSON; file `NDR_EVENT_FILE`, push `/ingest/ndr`, Event Hub `AEGIS_EVENTHUB_SOURCE=ndr`) → `agents/ndr/egress.py` bounded detector per (host, destination): **beacon** (≥ 8 handshakes, MAD/median ≤ 0.2 with a small-sample bar, rare destination), **exfil** (≥ 50 MB / 6 h, ≥ 5× in), **known-bad TLS** (`agents/ndr/tls_intel.py`: certificate SHA1/SHA256, name, IP, JA3/JA3S/JA4 from `AEGIS_TLS_IOC_FILE` JSONL or abuse.ch SSLBL CSV + the threat-intel store), **shadow AI** (`agents/ndr/ai_usage.py`: AI-service catalogue by SNI vs `AEGIS_AI_REGISTER`; discovered-usage register JSON `AEGIS_SHADOW_AI_REGISTER` for RBI Rec 23) → `orchestrator/egress.py` corroboration-rule fast path (isolate / `block_egress` / escalate under HITL; `block_egress` added to the action schema + always-HITL + manifest). **Egress benchmark** `python -m aegis.eval.egress_bench` (CI gate): 42 hosts × 3 h — 6/6 gated scenarios in 12/12 seeds, zero malicious / containment on benign; the trader's polling tab is the honest FP (suspicious 0.60). Sample Zeek + Suricata logs + IOC list (JSONL + SSLBL) + AI register in `ingest/fixtures/ndr/` (invented values) |
| (this PR) | **Shadow AI on the dashboard** (RBI FREE-AI Rec 23): alembic **053** `soc_ai_usage` (one row per host × AI endpoint, upsert, counters never decrease) + `POST/GET /api/soc/ai-usage` (`soc_store.ingest_ai_usage` / `list_ai_usage`, gaps first) ← AEGIS `AiUsageRegister` ships changed rows via `DashboardSink.ship_ai_usage` (batches of 500; `set_sink` from the service); `/ai-registry` gains an **AI services seen in use (network sensor)** card — unregistered / outside approval / registered / approved, hosts outside the register. Needs `alembic upgrade head` (053) with `v60.28` |

**Env flags added this stretch** (SOC host): `NDR_EVENT_FILE`, `AEGIS_INTERNAL_NETS`, `AEGIS_TLS_IOC_FILE`, `AEGIS_AI_REGISTER`, `AEGIS_SHADOW_AI_REGISTER`, `AEGIS_AI_PROVIDERS_EXTRA`, `AEGIS_NDR_*` (rare-max-srcs, beacon, exfil, AI-upload thresholds, allow domains / hosts), `AEGIS_JA4_DB`, `AEGIS_TLS_SHARED_UAS`, `AEGIS_TLS_LIBRARY_IPS`, `AEGIS_OWNERSHIP_FILE` / `_URL` / `_TOKEN`, `AEGIS_BOLA_*`, `AEGIS_APIGW_PRINCIPAL_FIELD`, `APIGW_EVENT_FILE`, `AEGIS_EVENTHUB_SOURCE`, `AEGIS_AUTH_BURST_MIN`, `AEGIS_INGEST_HTTP`, `AEGIS_INGEST_BIND`, `AEGIS_INGEST_TOKEN`, `AEGIS_INGEST_MAX_MB`, `AEGIS_STREAM_CAPACITY`, `AEGIS_EVENTHUB_*`, `AEGIS_HITL_STATE`, `AEGIS_EDITION`, `AEGIS_HITL_TRANSPORT` (+ `AEGIS_SERVICENOW_*`, `AEGIS_HITL_DIR`, `AEGIS_SLACK_WEBHOOK`), `AEGIS_SOURCES=acp` (+ `AEGIS_ACP_MIN_SEVERITY`, `AEGIS_ACP_KINDS`), `AEGIS_WAF_VENDOR=cloudflare|aws|azure` (+ `AEGIS_CF_*`, `AEGIS_AWS_*`, `AEGIS_AZURE_*`), `AEGIS_AUTO_BLOCK` (+ `_MIN_CONF`, `_TTL`, `_MAX_PER_HOUR`), `AEGIS_FP_ALLOW`, `AEGIS_ADAPTIVE_MIN_RETRIES`, `AEGIS_ADAPTIVE_MAX_RETRY_S`.

**Known, not yet fixed:** low-and-slow campaigns are undetected (purple-team report); TLS check: browser-driven / ClientHello-impersonating agents are consistent by construction, an unlearned TLS-inspection proxy's users can be challenged until 3 browsers are seen through it (label it in `AEGIS_JA4_DB`), and the model needs the full request feed (Cloudflare `http_requests`), not only firewall events; egress (NDR): metadata only — TLS 1.3 hides certificates, ECH hides SNI, long-held connections and C2 behind a popular name are invisible, jittery beacons caught only sometimes; shadow-AI rows reach `/ai-registry` once `v60.28` (alembic 053) is deployed; TLS capabilities #4–#6 (CT-log brand watch, interception / pinning failures, posture) not built; BOLA needs the bank's gateway logs with the principal + an ownership source, and its token revoke is a human step (gateway-side principal containment not built). **v4 fine-tune** (Qwen3-8B, 50k public rows, 2 epochs) was training 2026-10-22, ETA ~midnight IST — gate the final adapter and `checkpoint-2500`, then `LLM_BACKEND=local AEGIS_MODEL=<adapter> python -m aegis.eval.purple_team`. Vendor connector field names follow public docs; none has run against a real tenant.

**CI budget:** GitHub Actions spending limit was $0 ("usage blocked") — Mahi raised it to $10/mo on 2026-10-22; today's pace will spend it. Offer open: run the 8-framework verifier matrix only on pushes to `main` + cancel superseded runs.

## 1. What is on `main` now (merge order #92 → #93 → #91 → #94 → #95 → #96)

### PR #92 — SDK honours the pause-gate (v0.7.2) — `acp-sdk/acp/reporter.py`
The dashboard already returned **423 Locked** from `POST /api/agents/{id}/heartbeat`
for a paused agent, but the SDK logged it and carried on — **automatic pause never
reached the agent**. `_send_heartbeat` now sets `guard._paused = True` on a 423 whose
body says `status == "paused"` (`_is_pause_gate`), so every governed call blocks until
the heartbeat returns 200 again. The license-gate 423 (`status: license_gate_blocked`)
stays log-only. Tests: `tests/test_reporter_pause_gate.py` (6).

### PR #93 — `sqlalchemy>=2.0,<2.1` in both `requirements.txt`
SQLAlchemy 2.1 (2026-09-24) made psycopg v3 the default for `postgresql://`; we ship
psycopg2 only → fresh installs / Docker rebuilds / the CI alembic job died with
`ModuleNotFoundError: psycopg`. Pinned in `acp-dashboard/` and `acp-license-server/`.

### PR #94 — rogue auto-pause — `acp-dashboard/rogue_auto_pause.py`
Hooked into `app.py::start_rogue_scanner._tick` after `_persist_rogue_alerts`.
Pauses via the existing `cyber_threat_impact.pause_agent()` (alembic 035 columns),
`paused_by="system:rogue_detector"`, audit row `ROGUE_AUTO_PAUSE`. One pause per agent
per tick, fail-quiet. Flags:

| Env | Default | Meaning |
|---|---|---|
| `ACP_ROGUE_AUTO_PAUSE` | `0` | master switch for the rogue-type list |
| `ACP_ROGUE_AUTO_PAUSE_TYPES` | `infra_attack,budget_runaway,control_spike,tier_escalated,undeclared_subagent,memory_retention_breach,supply_chain_compromise_suspect` | eligible issue types |
| `ACP_ROGUE_AUTO_PAUSE_SEVERITY` | `CRITICAL` | minimum alert severity |
| `ACP_ROGUE_AUTO_PAUSE_INFRA` | **`1`** | Q37 `infra_attack` pauses even with the master switch off |
| `ACP_THREAT_AUTO_PAUSE` (pre-existing) | off | threat-intel match auto-pause, unchanged |

Tests: `tests/test_rogue_auto_pause.py` (10).

### PR #95 — Q37 Agent Infrastructure Guard (v0.8.0) — `acp-sdk/acp/controls/infra_guard.py`
Control **Q37 / `ACP-737` / violation `Q37_INFRA_GUARD`**, priority CRITICAL, wired into
`ACPGuard` as `_InfraGuardControl` when `config.infra_guard.enabled` and `mode != "off"`.
Inspects every tool call's arguments (`iter_strings` → `extract_destinations`):
- **deny list** (always, strict mode blocks): cloud metadata / link-local —
  `169.254.0.0/16`, `fe80::/10`, `fd00:ec2::254`, `100.100.100.200`, `192.0.0.192`,
  hosts `metadata.google.internal`, `metadata`, `instance-data`, `instance-data.ec2.internal`;
  DNS-resolved too (`resolve_dns=True`) so a CNAME to metadata is caught;
- **destination allowlist** (`allowed_destinations`, `allowlist_mode` strict/observe/off);
- **outbound attack filter** (`ATTACK_PATTERNS`: sql_injection, command_injection,
  path_traversal, dangerous_scheme; `attack_filter_mode`);
- **scan burst** (`scan_burst_threshold=20` distinct destinations / `60 s`).
`InfraGuardConfig` on `ACPConfig.infra_guard` (defaults: strict deny, allowlist +
attack filter in **observe**). Raises `InfraGuardException` → incident
`AGENT_INFRA_ATTACK` (**P1**, SLA 5 min). Registered in `_meta.py` (Rec 22 / EU AI Act
Art. 15 / OWASP LLM06 / NIST MANAGE); PRO license embeds `controls_enabled=37`.
Plan + status: `docs/plans/q37-agent-infrastructure-guard.md`. Tests:
`tests/test_q37_infra_guard.py` (35).

### PR #96 — Q37 step 2 (v0.8.1)
- **Governance blocks are now audited**: adapters re-raise `ACPViolation` from
  `pre_tool_call` without `post_tool_call`, so the dashboard only ever saw the
  allowed=True start row. `ACPGuard.pre_tool_call` now emits a `tool_call_end` with
  `success=False, span_type="governance_block", control, code, severity` before
  re-raising → an `allowed=False` audit row for **every** control block (Q1, Q29, Q37…).
  Tests: `tests/test_governance_block_audit.py` (4).
- **`infra_attack` rogue detector** (`ai_rogue_detector.detect_infra_attack`): one
  CRITICAL `MascotAlert` per agent per hour-bucket from `Q37_INFRA_GUARD` audit rows in
  the last 15 min (genome key `infra_attack_window_minutes`), CTAs Pause / Open
  monitor / Audit log. Registered in `scan_all`. Tests: `tests/test_infra_attack_detector.py` (4).
- `rogue_auto_pause.active_types()` makes `infra_attack` pause by default
  (`ACP_ROGUE_AUTO_PAUSE_INFRA=1`) — the full chain is **SDK block → audit row →
  `infra_attack` alert → pause → heartbeat 423 → SDK stops** with zero config.
- Dashboard `control_names.py` (Q36 + Q37), `frontend/src/constants/controls.ts` (37
  slots), `docs/acp-35-controls.md` Q37 section, `docs/controls/matrix-auto.md`
  regenerated, `acp-sdk/CHANGELOG.md` 0.7.2 / 0.8.0 / 0.8.1.

No new alembic migration this session — head is still **050**.

---

## 2. Prod gap — `main` vs live `v60.27-monolith`

`dashboard.acpgovernance.com` (vm-mirofish) still runs **`acpgovernance/acp:v60.27-monolith`**,
built before all six PRs. Nothing on `main` is live yet (the SDK fixes reach agents only
when they install 0.8.1; the dashboard-side detector/auto-pause need the image).

**Build + deploy `v60.28`** (needs your registry/VM login — not done from the session):
1. Build from `main` @ `337c845` (root `Dockerfile`, PR #82 layout) → tag
   `acpgovernance/acp:v60.28-monolith`, push.
2. Decide the env in `/root/acp-google.env` before deploying — all are opt-in except the
   infra one: `ACP_ROGUE_AUTO_PAUSE` (0), `ACP_ROGUE_AUTO_PAUSE_INFRA` (1 = Q37 blocks pause
   the agent), `ACP_THREAT_AUTO_PAUSE` (off).
3. `sudo /usr/local/bin/acp-deploy.sh v60.28-monolith` — **`docker restart` does not
   reload env files**, always redeploy.
4. Smoke: `/health` 200, `/api/agents` lists LEN-LOA-01, `/metrics` has
   `acp_agents_paused`, `POST /api/ai/q/onboarding-advice` still answers.

---

## 3. `mahi80/loanapp` — the loan originator is governed on `main` now

Finding that started this: `loanapp` `main` had **no ACP wiring at all**; the live
LEN-LOA-01 at `loan.acpgovernance.com` runs from the **old upstream ACP-Apply branch
`acp/govern-len-loa-01` on the VM**, not from this repo.

**loanapp PR #1 (merged, `a82b6d7`)** — `src/graph/governance.py` + one line in
`src/graph/graph.py` after `builder.compile()`: `compiled = govern_graph(compiled)`.
- Opt-in: `ACP_DASHBOARD_URL` set (and `ACP_GOVERN != 0`) → `acp.govern(compiled,
  name, agent_code=LEN-LOA-01, bu=Lending, process_name=loan-underwriting,
  process_type=customer-facing, budget=5.0, tier=TIER_2, framework=langgraph)`.
  Unset → byte-identical old behaviour. SDK missing / `govern()` raising → logged at
  ERROR, graph runs ungoverned (dashboard then shows the agent silent).
- SDK pinned in `requirements-governance.txt`:
  `acp-sdk @ git+https://github.com/mahi80/rbi.git@337c845…#subdirectory=acp-sdk`.
- Dockerfile installs it only when a **BuildKit secret `github_token`** is present
  (`echo ghp_xxx > .github_token && DOCKER_BUILDKIT=1 docker compose build app`);
  `ACP_GOVERNANCE=required` build-arg fails the build without it (use for prod).
  `.github_token` is git-ignored; the token never lands in a layer.
- Verified with the real SDK: **14/14 nodes wrapped**, registration retries gracefully.
- CI: add repo secret **`GH_READ_TOKEN`** (PAT, read on `mahi80/rbi`) → `test` installs the
  SDK and `docker` builds the governed image. Without it both run ungoverned by design.

**loanapp PR #2 (open)** — `tests/` only: `conftest.py` setdefaults test-only
`JWT_SECRET_KEY` / `API_SECRET_KEY` (`Settings()` refuses empty secrets at import and CI
has no `.env`) and the intake split (`intake_collect_info` / `intake_loan_details`) in
`test_nodes_intake.py` + `test_graph_has_all_nodes`. 147 passed CI-style. `lint` and
`security` stay red on `main` — repo-wide ruff (316 findings) and Bandit — separate cleanups.

**To put the governed app live**: build with the token, set `ACP_DASHBOARD_URL`
(`https://dashboard.acpgovernance.com`) + `ACP_API_KEY` in the loan VM `.env`
(`.env.example` has the block), restart; then the Q37 chain in §1 applies to LEN-LOA-01.

---

## 4. Agent Q / AEGIS direction (design only, nothing merged)

**Build plan (resume-safe, status per step): `docs/plans/aegis-production-roadmap.md`** —
phases brain → hands → swarm → learning; work happens on `Agentic_Endpoint_AEGIS`, one PR per step.
Written up in the Claude Doc **"Agent Q — Autonomous SOC Architecture"** (layers, a live
attack minute by minute, the MiroFish-style swarm, self-evolving "antivirus" loop, how it
sits beside Sophos / Zscaler / CrowdStrike / Sentinel / XSOAR / Imperva-F5, what exists
vs. what to build). Existing pieces: `aegis/` on `Agentic_Endpoint_AEGIS` (10 specialists,
`ResponseAgent` with `_AUTO_SAFE_ACTIONS` / `_ALWAYS_HITL_ACTIONS`, Splunk ES / MISP /
Recorded Future consumers, **no vendor enforcement connectors**). The rogue-agent audit of
the loan originator found and fixed the three gaps above (pause-gate ignored, blocks
invisible, no infra control). Open decisions in the doc: naming, Q37 strict-by-default
for allowlist/attack filter, twin engine, first pilot endpoint, OpenShell scope.

---

## 5. Local dev notes

- **WSL**: `C:\Users\msb80\Music\rbi\run-wsl.sh` (+ `wsl-setup.cmd`) — **local-only**,
  listed in `.git/info/exclude`, not in the repo. `./run-wsl.sh deps|setup|dashboard|license|all|test|status`;
  venv `~/.venvs/acp`; Docker engine inside the Ubuntu distro runs `acp-local-postgres` /
  `acp-local-redis` (`ACP_DB=native` falls back to native PG/Redis); dashboard :3000,
  license :4000. Gotchas it already handles: `sqlalchemy<2.1`; `TZ=Asia/Calcutta` breaks
  APScheduler → exports `Asia/Kolkata`; SPA needs `/login` first with `ACP_AUTH_MODE=none`
  + `ACP_API_KEY`. Full write-up: Claude Doc "ACP Local Setup on WSL Ubuntu".
- Local alembic against a fresh container PG needs `ALTER ROLE acpadmin SUPERUSER`
  (migration 025 creates a role).
- Session-created branches are left on GitHub (deletion is blocked from the session) —
  safe to delete: `fix/sdk-reporter-pause-on-423`, `fix/ci-pin-sqlalchemy-2.0`,
  `fix/q26-residency-host-matching`, `feat/rogue-auto-pause`, `feat/q37-infra-guard`,
  `feat/q37-step2-detector`, `fix/agent-monitor-hooks-order` (July); loanapp
  `feat/acp-governance-len-loa-01`.

---

## 6. Standing facts carried from the 2026-07 handoff

- **vajra.ink demo**: Azure `vm-acp-demo` (`Standard_D2as_v4`, centralindia, RG `AEGIS`,
  static IP `20.219.132.132`), docker-compose in `/opt/acp/` (`acp:v60.27-monolith` from
  ACR `acpdemof1736d.azurecr.io` + postgres:16 + redis:7 + caddy auto-TLS). Google OAuth
  with `ALLOWED_EMAILS` allowlist; Groq key in `/opt/acp/.env`. **Auto-shutdown 20:00 IST**;
  `az vm start -g AEGIS -n vm-acp-demo` to resume. The `acpgovernance.com` DNS zone lives in
  the `AEGIS` Pay-As-You-Go subscription — if it goes Disabled, all `*.acpgovernance.com`
  goes dark.
- **License admin** `admin.acpgovernance.com` (:4001) + API `license.acpgovernance.com`
  (:4000) on AWS EC2 `34.233.166.175`, `/opt/acp-license-server/`, AWS RDS Postgres
  `acp_licenses`; single real license `ACP-ENT-SBI-939cc34f`. Env in `/opt/acp-env.sh`.
- **AEGIS hardening** PRs #83 / #87 merged into `Agentic_Endpoint_AEGIS` (2026-07-07);
  `aegis/` does not exist on `main`, zero SDK/dashboard coupling.
- Root `Dockerfile` monolith layout fixed in PR #82 (`COPY acp-dashboard/*.py` + subpackages).
- Open PR **#29** `demo/credit-card-copilot` (kept, your call).

---

## Open items / next steps

1. **Build + deploy `v60.28-monolith`** (§2) — the only way the detector / auto-pause / audit
   fixes reach prod. Your login.
2. **Merge loanapp PR #2**, add `GH_READ_TOKEN`, deploy the governed loan app (§3).
3. **Q37 defaults** — allowlist + attack filter ship in *observe*; flip to strict per agent
   once `allowed_destinations` is known for LEN-LOA-01 (bureau/KYC/CBS hosts).
4. **Agent Q pilot** — pick the first public endpoint and the twin engine (doc "Open decisions").
5. Loanapp repo-wide `lint` / `security` cleanup (pre-existing on `main`).
6. Delete the merged branches listed in §5.
7. **Streaming ingest** (HTTP push for Cloudflare Logpush / AWS Firehose, Event Hub reader, Go edge tier) → **purple-team benchmark** (time-to-detect / time-to-contain as a CI number) → persist pending HITL approvals → divert-to-decoy action → virtual-patch action → API-gateway ingest + object-ID walking detector → injection red-team set → agentic eval 10 → 100+. (Order agreed 2026-10-22.)
8. **AEGIS learning sequence** (decided 2026-10-21, roadmap Phase 3): no model is trained for
   detection (vendors keep that); 3.3 LoRA triage first pass needs a few hundred human-labelled
   rows, which only accumulate once `v60.28` is live with dataset capture on → weekly export
   routine → 3.3 → 3.5 retrain pipeline (eval gate + human-approved promotion) → 3.4 **DPO from
   the approvals queue** (reframed from PPO; `aegis/rl/` is research only). Step 1 is item 1 above.

---

## Key facts

**Live deployments**
- `dashboard.acpgovernance.com` → Azure vm-mirofish `20.219.134.205`, **`v60.27-monolith`** (main is ahead)
- `loan.acpgovernance.com` → LEN-LOA-01, runs from the old upstream branch on its VM (not `mahi80/loanapp` main yet)
- `admin.acpgovernance.com` + `license.acpgovernance.com` → AWS EC2 `34.233.166.175`
- `vajra.ink` → demo, Azure `vm-acp-demo` `20.219.132.132` (auto-shutdown 20:00 IST)

**Repos** — `mahi80/rbi` (`main` prod; `Agentic_Endpoint_AEGIS` SOC-agent branch), `mahi80/loanapp` (`main` governed as of PR #1)

**Versions** — acp-sdk **0.8.3**, 37 controls (Q1–Q37), alembic head **053** (`soc_ai_usage`, this stretch), SDK 700 / dashboard 860 / AEGIS **271** tests + fault injection 16/16 + eval gates green on `main` @ `50bcdc6` (2026-10-22)
