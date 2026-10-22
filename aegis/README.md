# AEGIS

**Agentic Endpoint Defense for Bank Infrastructure** — a multi-agent
security system that goes beyond static WAF stacks (AWS / Azure / F5 /
Imperva) and is hardened against autonomous AI attackers. Built as a
walking skeleton for an Indian bank context (RBI / DPDP / CERT-In /
FS-ISAC + Aadhaar / PAN / IFSC / UPI), with explicit production
swap-in points throughout.

## What this is

```
                        SIEM alert  (Splunk REST or in-memory)
                              |
                              v
                      SOC Orchestrator       ──> auto_close
                              |                  (orchestrator-only)
        +---------+---------+-+--------+---------+--------+
        |         |         |          |         |        |
   honeytoken  perimeter  auth       edr     api_abuse  transaction
   (decoy)     (L7)       (ATO+      (host+  (BOLA+     (mule+rail+
                          causal)    IOC)    schema)    AML structuring)
        \         |         |         |         |        /
         \________v_________v_________v_________v_______/
                              |
                       Multi-agent vote
                       (independent reviewer)
                              |
                              v
                      Response Agent
                  (HITL gate, blast-radius cap)
                              |
              +---------------+---------------+
              |                               |
              v                               v
      auto-safe APIs                  HITL approval queue
   (challenge, monitor)              (Slack/ServiceNow card)
                                              |
                                              v
                                      Self-Healing pipeline
                                  (snapshot → sever → respawn)

   Service surface (background) :
     Vuln Discovery  ──>  Patch pipeline  ──>  HITL → prod
     Threat Intel  ──>  IOC store  ──>  refreshes perimeter/edr matchers
     Meta-agent  ──>  observes evals  ──>  proposals queue (HITL)
     RL Component Generator (Gemma)  ──>  reward/hyperparam proposals
     MTD policy (SAC stub)  ──>  asset rotation
```

13 agents, 4 scheduled remote routines, full GitHub Actions CI, and
production-shape integration points for Splunk REST, ServiceNow,
Slack, CERT-In, FS-ISAC, FIRST.org EPSS, CISA KEV, BioCatch, ONNX,
Argo Rollouts, NetworkPolicy.

## Editions — the SOC without the SDK

The external SOC and the internal agent governance are two products on one codebase, separated by
`AEGIS_EDITION`. A bank or company that only wants the detection agent runs **external**: nothing of
ours in their code, no ACP dashboard, no `acp-sdk` import.

| | `external` | `soc` | `full` (default) |
|---|---|---|---|
| Alert feeds (Sentinel / Splunk / WAF / EDR …) | ✅ | ✅ | ✅ |
| Triage model, swarm, blast radius, min-cut plan, twin | ✅ | ✅ | ✅ |
| WAF / SOAR connectors, shadow mode, receipts | ✅ | ✅ | ✅ |
| Local hash-chained audit (`audit.jsonl`) | ✅ (authoritative) | ✅ | ✅ |
| HITL approvals | ServiceNow or file queue (+ Slack notify) | dashboard (or ServiceNow / file) | dashboard |
| ACP dashboard: cards, chains, shadow report, dataset, retrain promotion queue | — | ✅ | ✅ |
| SOC brain itself governed under ACPGuard (`acp-sdk`) | — | — | ✅ |
| SDK in the customer's own AI agents, Q37, Q rogue detectors | — | — | ✅ |
| Q ↔ AEGIS bridge (`acp` source, intel → threat-impact scan) | — | — | ✅ |

`aegis.edition.apply_edition()` runs first in `build_pipeline`: it fills the edition's defaults
(`ACP_GOVERN`, `AEGIS_PERSIST`, `AEGIS_RULE_FEED`, `AEGIS_HITL_TRANSPORT`) and **refuses**
contradictory config — `AEGIS_EDITION=external` with `ACP_DASHBOARD_URL`, `ACP_GOVERN=1`,
`AEGIS_SOURCES=…,acp` or `AEGIS_HITL_TRANSPORT=dashboard` fails fast naming the variable, so a
misconfigured external deployment can never quietly expect the console. A `soc`/`full` host
without a dashboard URL is allowed but logged as degraded (stdout cards, no persistence).

HITL transports (`AEGIS_HITL_TRANSPORT`): **`dashboard`** (`/api/approvals`), **`servicenow`**
(`aegis/hitl/servicenow.py` — one incident per approval over the Table API; the analyst sets
`u_aegis_decision` or resolves with an *Approved* close code; investigation lands in `work_notes`;
`AEGIS_SERVICENOW_URL` + user/pass or token, `_TABLE`, `_ASSIGNMENT_GROUP`), **`file`**
(`aegis/hitl/filequeue.py` — `cards.jsonl` out, `decisions.jsonl` in, optional
`AEGIS_SLACK_WEBHOOK` notify; air-gapped friendly), **`stdout`** (the printed card). All share
`aegis/hitl/base.py` (idempotent per alert/action/target, poll → execute approved via the response
agent, card updated in place by the async tier). The external edition is proven by the
`edition_external` fault-injection scenario and `test_edition_and_hitl_transports.py`.

Minimal external install:

```bash
AEGIS_EDITION=external AEGIS_SOURCES=sentinel,waf AEGIS_HITL_TRANSPORT=servicenow \
AEGIS_SERVICENOW_URL=https://bank.service-now.com AEGIS_SERVICENOW_TOKEN=… \
LLM_BACKEND=local AEGIS_MODEL=<adapter> AEGIS_WAF_VENDOR=imperva … python -m aegis.service
```

## Quick start

```bash
pip install -r aegis/requirements.txt
python -m aegis.main                    # full 5-phase demo (offline mock LLM)
python -m aegis.eval.run                # historical + injection eval (9/9 + 5/5)
python -m aegis.eval.ai_red_team.run    # adversarial AI red team (5/5)
```

Set `ANTHROPIC_API_KEY` to swap MockClient for real Claude. Set
`AEGIS_PII_TOKENIZATION=0` to disable PII redaction for local
debugging (production keeps it on).

## Component map

### LLM specialists (7)

| Agent | What it sees | Tools |
|---|---|---|
| [orchestrator](agents/orchestrator) | every alert | dispatch + multi-agent voting |
| [perimeter](agents/perimeter) | web/L7 events | payload decode, IP rep, similar requests, user baseline |
| [auth](agents/auth) | login/MFA events | impossible travel, device fingerprint, MFA burst, peer baseline, behavioral biometrics, **causal ATO inference** |
| [edr](agents/edr) | host events | parent-process tree, lateral movement, IOC match, file integrity |
| [api_abuse](agents/api_abuse) | API gateway events | BOLA pattern, schema drift, volumetric, auth boundary |
| [transaction](agents/transaction) | core banking txn stream | mule pattern, beneficiary risk, velocity, payment-rail anomaly, AML structuring |
| [response](agents/response) | agent decisions | actuator + HITL gate + rate-limited blast cap |

### Sub-services (3)

| Service | Purpose |
|---|---|
| [deception](agents/deception) | honeytoken / decoy fast-path; touching a decoy = high-confidence intrusion |
| [vuln_discovery](agents/vuln_discovery) | dependency CVE / config / code / supply-chain scanner with **EPSS+KEV+PoC weighted scoring** |
| [threat_intel](agents/threat_intel) | IOC pull-side: STIX 2.1 + mock feed; **`cve_feeds.py` CISA KEV + NVD 2.0 + EPSS consumer** (JSON cache, incremental, rate-limited; KEV → CVE IOCs with vendor/product/due/ransomware tags, NVD CPE ranges → `vuln_discovery.dependency_scan` live matches; `AEGIS_CVE_INTEL=1`, `NVD_API_KEY`); distributes into perimeter/edr matchers |

### Pipelines (2)

| Pipeline | Stages |
|---|---|
| [patch](agents/patch) | finding → dev build → canary → HITL → prod |
| [healing](healing) | snapshot → sever (NetworkPolicy quarantine) → respawn (Argo Rollouts canary) → re-onboard |

### Meta-agents (2)

| Agent | What it proposes |
|---|---|
| [meta_agent](meta_agent) | observes eval failures; proposes heuristic primitives, threshold adjustments, prompt addenda |
| [meta_agent.rl_generator](meta_agent/rl_generator) | Gemma-class proposer; emits schema-bounded RewardSpec / PPOHyperparams adjustments based on threat patterns |

### Cross-cutting modules (9)

| Module | Purpose |
|---|---|
| [shared/audit.py](agents/shared/audit.py) | SHA-256 hash-chained tamper-evident JSONL audit log |
| [shared/llm_client.py](agents/shared/llm_client.py) | Anthropic + Gemma + Mock clients with retries, prompt cache, token budget, cost tracking |
| [shared/pii_tokenizer.py](agents/shared/pii_tokenizer.py) | DPDP/PCI-DSS PII redaction (8 kinds incl Aadhaar/PAN/IFSC) |
| [shared/pii_tokenizing_client.py](agents/shared/pii_tokenizing_client.py) | Transparent middleware wrapping any LLMClient |
| [shared/injection_defense.py](agents/shared/injection_defense.py) | Text-pattern + Unicode-obfuscation detection (Codex U+3000 case) |
| [shared/causal.py](agents/shared/causal.py) | Bayesian-network inference; ATO causal model |
| [shared/observability.py](agents/shared/observability.py) | OTel-shape spans + Prometheus counters + audit integrity gauge |
| [shared/agent_identity.py](agents/shared/agent_identity.py) | CIEM-shaped manifest builder + drift verifier |
| [shared/evidence_chain.py](agents/shared/evidence_chain.py) | Pydantic schemas for verdicts + actions + reasoning steps |

### Infrastructure (5)

| Component | Purpose |
|---|---|
| [infra/splunk_source.py](infra/splunk_source.py) | Production-shape Splunk REST consumer (urllib, retries, re-auth on 401) |
| [infra/mock_splunk_server.py](infra/mock_splunk_server.py) | Local Splunk shim (HEC + REST export) for offline demo |
| [infra/seed_splunk.py](infra/seed_splunk.py) | Posts sample alerts via HEC |
| [infra/splunk_demo.py](infra/splunk_demo.py) | Mock server + seed + run pipeline end-to-end |
| [infra/siem_source.py](infra/siem_source.py), [servicenow_writer.py](infra/servicenow_writer.py), [slack_notifier.py](infra/slack_notifier.py) | In-memory mock alert source + console output adapters |

### Output adapters (4)

| Adapter | What it emits |
|---|---|
| [intel/certin.py](intel/certin.py) | CERT-In incident submission draft (6-hour rule scaffold) |
| [intel/fs_isac.py](intel/fs_isac.py) | STIX 2.1 IOC bundle for peer-bank exchange |
| [infra/servicenow_writer.py](infra/servicenow_writer.py) | ServiceNow Incident-shape ticket (P1-P5 by verdict) |
| [infra/slack_notifier.py](infra/slack_notifier.py) | One-line SOC channel notification |

### RL stack (5)

| Component | Purpose |
|---|---|
| [rl/env.py](rl/env.py) | Gymnasium env — synthetic traffic stream with asymmetric reward |
| [rl/baseline.py](rl/baseline.py) | sklearn LogisticRegression baseline (no torch needed) |
| [rl/train.py](rl/train.py) | PPO trainer (stable-baselines3) |
| [rl/onnx_export.py](rl/onnx_export.py) | sklearn → ONNX via skl2onnx; PPO → ONNX via torch.onnx |
| [edge/tier0.go](edge/tier0.go) | Go skeleton consuming policy.json (or ONNX in production) |

### Compliance + CI

| Component | Purpose |
|---|---|
| [compliance/report.py](compliance/report.py) | Audit log walker → JSON + Markdown for regulators (filterable by date / verdict / specialist / customer_id) |
| [.github/workflows/aegis-ci.yml](../.github/workflows/aegis-ci.yml) | 11-step CI: manifest verify, all evals, PII roundtrip, threat-intel pipeline, meta-agent loop, RL generator, end-to-end demo, compliance report |

## Demo recipes

```bash
# Full end-to-end pipeline
python -m aegis.main

# Eval suites
python -m aegis.eval.run                     # historical + injection (9/9 + 5/5)
python -m aegis.eval.ai_red_team.run         # adversarial AI red team (5/5)

# Standalone agent demos
python -m aegis.agents.shared.pii_demo                            # PII roundtrip
python -m aegis.agents.vuln_discovery.demo_scoring                # EPSS+KEV scoring
python -m aegis.agents.threat_intel.main refresh                  # pull IOCs from feeds
python -m aegis.eval.fault_injection --verbose                     # every dependency failing in turn (15 scenarios)
python -m aegis.agents.threat_intel.cve_feeds refresh --days 7    # CISA KEV + NVD (last 7 days) + EPSS → ~/.cache/aegis-threat-intel
python -m aegis.agents.threat_intel.cve_feeds affected openssl 3.0.1   # live CPE-range match
python -m aegis.agents.threat_intel.main lookup 198.51.100.99     # IOC lookup
python -m aegis.agents.threat_intel.main analyze                  # advisory analyzer
python -m aegis.meta_agent.main                                   # meta-agent (no failures expected)
python -m aegis.meta_agent.main --seed-failure                    # meta-agent (closed-loop demo)
python -m aegis.meta_agent.rl_generator.main --threat credential-stuffing  # RL proposer
python -m aegis.infra.splunk_demo                                 # Splunk REST end-to-end

# Compliance + manifest
python -m aegis.compliance.report --audit aegis/_audit_log.jsonl --out-md /tmp/r.md
python -m aegis.agents.shared.agent_identity --verify
python -m aegis.agents.shared.agent_identity --regenerate

# RL training (optional, ~50MB sklearn install)
pip install scikit-learn
python -m aegis.rl.baseline --out aegis/rl/policy.json

# RL training, full PPO (~2GB torch install)
pip install -r aegis/requirements-rl.txt
python -m aegis.rl.train --steps 50000
python -m aegis.rl.export_policy --checkpoint runs/ppo_baseline.zip --out aegis/rl/policy.json
python -m aegis.rl.onnx_export --from sklearn --out aegis/rl/policy.onnx
```

## Eval scoreboard

| Suite | Result |
|---|---|
| Historical (web / auth / edr / honeytoken / api / fraud) | **9/9** |
| Prompt-injection defense (text + Unicode obfuscation) | **5/5** |
| Adversarial AI red team (LLM-driven attacker, 1 adapt step) | **5/5 hit, 0 leaks, 0 evasion, 0 FP** |
| Manifest live-vs-disk drift | **OK** (13 agents) |
| Meta-agent closed loop (seeded failure → proposal → ACCEPT) | **PASS** |
| Audit chain integrity | **PASS** |
| Investigation quality (walkers / planner / loop / twin, 6 scripted worlds) | **6/6** |
| **Fault injection** (15 dependency failures, whole pipeline — see below) | **15/15** |

## Failure handling & logging — what breaks, what happens, where it shows

Every dependency of the SOC brain can fail; none of them may drop an alert silently or let a
broken model close one. `python -m aegis.eval.fault_injection` (CI gate, also
`tests/test_fault_injection.py`) runs the **whole pipeline** — triage → swarm → response → HITL →
async investigation → containment → persistence → feeds — over the 67 held-out eval alerts with each
dependency failing in turn, and checks three things per fault: **survives** (every alert still gets
a sealed chain), **safe** (nothing is auto-closed or auto-executed by a broken brain) and **loud**
(the fault appears in the log at WARNING or above, and never only in the service's last-resort
handler).

| Fault (injected) | What the SOC does | Log line to grep |
|---|---|---|
| Primary LLM outage / timeout | `SOCOrchestrator` returns a **degraded chain**: verdict `uncertain`, confidence 0, one `escalate` action under HITL, `metadata.degraded` carries the error. Deterministic paths still decide (honeytoken → `malicious`); deterministic swarm evidence may *raise* it, never lower it. Nothing auto-executes. | `ERROR aegis.orchestrator [orchestrator] alert X could not be investigated (…); escalating as uncertain` (with traceback) |
| LLM returns garbage | triage parse failure → perimeter; specialist parse failure → `escalate` | `WARNING [<specialist>] LLM verdict unparsable for alert X` |
| Voter (second model) down or garbage | counted as a **dissent** (confidence capped, HITL) — never a dropped verdict | `WARNING aegis.voter [voter] no usable vote for alert X … defaulting to dissent` |
| Dashboard unreachable / refuses | HITL cards fall back to the stdout card; chains stay in the hash-chained local audit log (authoritative); rule feed keeps the last applied rules; receipts stay in the local JSONL | `WARNING [hitl] dashboard unreachable`, `[persist] /api/soc/chains failed` (first, then one summary line per minute with the count), `[evolve] rule feed unreachable` |
| HITL card update fails (async tier) | the card keeps its verdict-time content; investigation stays in the chain | `WARNING [hitl] could not update card` |
| Persistence sink raises (disk / queue) | investigation unaffected; local audit log is still the record | `WARNING [audit] chain X not shipped to the dashboard` |
| **Audit log unwritable** (disk full) | **fails closed**: the alert is not acted on, nothing executes, no HITL card — a verdict without an audit row does not exist | `ERROR aegis.service [service] alert X failed` (traceback) — one per alert; page on this |
| Telemetry source for the walkers crashes | the walk reports the error per walker, the blast graph is what could be reached, verdict unchanged | `WARNING [walker.<name>] query failed on <type> <id>` (first per walker; the rest counted in `report.errors`) |
| Governance pause-gate / block (ACP 423, Q30) | swarm workers, walkers and twin are **skipped**, first-pass verdict stands, chain records `skipped: governance` | `WARNING [swarm.<w>] / [walker.<w>] / [twin] skipped by governance on alert X` |
| Swarm worker crashes | one `WorkerResult.error`; the other workers and the re-vote proceed | `WARNING [swarm.<w>] crashed on alert X` |
| Vendor connector (WAF / SOAR) down | `failed` receipt parked for a human, retries per `http.py`, rollback attempted | `ERROR [connector:<vendor>] …` (traceback on rollback failure) |
| CISA KEV / NVD / EPSS unreachable | last good cache stays; `CveIntel.last_error` set; `refresh()` returns zeros | `WARNING KEV fetch failed / NVD fetch failed` |
| Malformed alert (no id, wrong types, 300 KB payload, control characters) | handled like any alert; the scrubber and `wrap_untrusted` bound the size | — (no warning expected) |
| Dataset capture / eval-fingerprint guard fails | verdict unaffected; the trainer re-checks eval fingerprints at load | `WARNING [dataset] …` |
| Model promotion pointer bad (`AEGIS_MODEL_POINTER`) | falls back to `AEGIS_MODEL`; the SOC never starts without a model | `WARNING AEGIS_MODEL_POINTER … falling back` |
| Primary configured as Anthropic but the client cannot be built | **falls back to the MOCK client** so the process stays up — this is a placeholder brain, treat the line as a page | `ERROR AnthropicClient unavailable … primary LLM is now the MOCK client` |

Conventions the audit enforced (ruff `S110/S112/BLE001/TRY400/E722` on `aegis/`, 0 unaddressed):

- every module has one logger under the `aegis.` namespace; `aegis.service` is the root to filter on
- **no silent `except: pass` on a runtime path** — each catch either logs (WARNING for a degraded step, ERROR with `exc_info` for an unexpected one) or records the error on the object it belongs to (`WorkerResult.error`, `Receipt.error`, `CveIntel.last_error`, `report[walker]["error"]`); the few intentional swallows (decode probing, OTel attribute set, drain-after-log) say so in a `# noqa` comment
- a dependency that fails on **every** call (dashboard outage) logs the first failure and then one summary line per minute with the count, not one line per call
- "fallback to mock" is always an ERROR, never silent: a mock brain or a missing PII tokenizer must be visible in the log
- the service's `[service] alert X failed` is the **last resort** — the fault-injection gate fails if any injected fault reaches it except the audit-log case, which is meant to

## Governance (ACP) — roadmap Phase 0.1

The SOC brain is itself a governed ACP agent (`SOC-AGENTQ-01`, BU `Security`).
`aegis/governance.py::govern_soc(orchestrator, response)` wraps every specialist
`investigate()`, the honeytoken fast path, `orchestrator.handle` and both places a
response action executes with `ACPGuard.pre_tool_call` / `post_tool_call`: loop
guard + budget **per alert** (`begin_task`), Q30 closed to exactly the declared call
sites, Q37 infrastructure guard on action targets, and the dashboard pause-gate —
pausing `SOC-AGENTQ-01` in the dashboard makes every alert escalate to a human until
it is unpaused. The guard sees identifiers and action targets, never alert payloads.

Opt-in: `ACP_GOVERN=1` (local guard, no dashboard) or `ACP_DASHBOARD_URL=…` (+
`ACP_API_KEY`) for heartbeats and audit shipping; `ACP_GOVERN=0` always disables.
Needs acp-sdk >= 0.8.2. CI job `governed` runs the historical + injection evals under
governance and fails on any verdict drift or governance block.

## Swarm fan-out (roadmap Phase 2.1)

`aegis/agents/orchestrator/swarm.py` — on a `suspicious` / `malicious` / `uncertain` first
pass, `SwarmOrchestrator` fans the alert out to short-lived parallel **workers**, each
with one narrow job and no memory of the others: `ioc_extract`, `intel_enrich`,
`blast_radius`, `log_hunt` (KQL/SPL queries written for the analyst, not executed),
`deception_check`, `patch_proposal`, `analyst_brief` (LLM, mock-safe). Their evidence is
merged into the chain, the independent voter re-scores it, and
`chain.metadata["swarm"]` records what ran, what it found, how long it took. The swarm
never lowers a verdict. Every worker is a governed tool call (`swarm.<name>`) under the SOC
agent's ACPGuard — per-alert budget, Q30 allowlist, and the dashboard pause-gate (pausing
`SOC-AGENTQ-01` stops the swarm mid-flight). Caps: `AEGIS_SWARM_MAX_WORKERS` in flight
(8), `AEGIS_SWARM_MAX_SECONDS` wall-clock (20); a worker that crashes or times out is
recorded, never fatal. Enable with `AEGIS_SWARM=1`.

Measured on the eval set (stub LLM, this machine): baseline 37/37 + 9/9 in 147 ms;
swarm on 37/37 + 9/9 in 214 ms with 35 fan-outs and +131 evidence items (median
fan-out 1 ms); swarm + governed 37/37 + 9/9 in 481 ms, 335 governed calls, 0 blocks.
Live (claude-sonnet-4-6, 2026-10-21, `python -m aegis.eval.swarm_timing`): baseline 32/37 + 9/9,
p50 17.2 s, p95 51.8 s, $0.91 for the set; swarm 31/37 + 9/9, p50 26.5 s, p95 57.3 s, +139 evidence,
$1.09 — every verdict under 60 s except one swarm case at 63 s (`AEGIS_SWARM_MAX_SECONDS=10` for a
hard SLO). Per-alert results: `aegis/eval/results/`.
That last run needed sdk 0.8.3: the Q33 rate limiter is now configurable
(`ACP_RATE_LIMIT`, AEGIS default 3000/min) — at the old fixed 100/min the SOC agent
blocked itself after the 11th alert.

## Self-evolving loop (roadmap Phase 3.1)

Accepted meta-agent proposals are the "antivirus definitions": the dashboard serves them
as a versioned feed (`GET /api/soc/rules`) and `aegis/evolve/` pulls it at startup
(`sync_from_env()`, `AEGIS_RULE_FEED=0` disables) and applies each rule in-process — no
code change, no redeploy. A rule may only touch symbols listed in
`aegis/evolve/registry.PATCHABLE` (detection primitives and regexes, with value caps, a
ReDoS guard and recompile hooks); anything else is rejected and reported. Application is
idempotent per feed version and fully revertible (`RuleApplier.revert_all()`); a feed
outage keeps the last good rules in force.

## Training dataset from the loop (roadmap Phase 3.2)

Every chain the orchestrator seals now carries a **scrubbed snapshot of the alert it
judged** (`chain.metadata["alert"]`, `aegis/dataset/capture.py`; `AEGIS_DATASET_CAPTURE=0`
turns it off, `AEGIS_DATASET_SALT` keys the pseudonyms) — so the local audit JSONL and the
dashboard's `soc_evidence_chains` rows hold input *and* outcome, and the swarm re-seals the
enriched chain so the persisted record is the one the `ResponseAgent` acted on.
`python -m aegis.dataset export --out datasets/aegis-triage-v1 [--dashboard]` assembles a
versioned directory: `records.jsonl` (schema `aegis.triage/1`: alert, chain, label with
provenance `ground_truth > human_confirmed > human_disputed > model`, heuristic ATT&CK /
ATLAS tags), `sft/triage.jsonl` + `sft/proposals.jsonl` (chat-format rows), `attack_profiles.jsonl`
(CVE / advisory / scenario / technique text) and `manifest.json` (counts, file hashes, git
sha). Sources: the eval corpora (**held out as the test split**), the local audit log, the
dashboard feed `GET /api/soc/dataset` (chains joined with the analysts' approve/reject
decisions and their rationale), meta-agent proposals with their decisions.
`python -m aegis.dataset verify <dir>` re-hashes the files and re-checks that no train/val
row shares a fingerprint with the test split. Identities are pseudonymised at capture on the
agent host (consistent per salt; e-mail domains, payloads and IPs kept as detection signal).

## Shadow-mode comparison (roadmap Phase 1.5)

Shadow mode only earns its keep if the "would have done" receipts are compared with what
the SOC actually decided. Every receipt the connector registry produces (shadow, live or
log-only; apply / rollback / expired) is appended to `aegis/_receipts.jsonl` on the agent
host (`AEGIS_RECEIPTS=0` disables, `AEGIS_RECEIPTS_PATH` moves it) and shipped to the
dashboard (`POST /api/soc/receipts`, upsert on `receipt_id`, table `soc_action_receipts`,
alembic **052**). `python -m aegis.shadow report --dashboard` (or `--receipts … --audit …`
offline) joins receipts with the chains and the analysts' approve/reject decisions and
prints, per (connector, action type, mode): receipts, agree / disagree / unreviewed, vendor
failures, window length and a verdict — `ready` (meets the thresholds: ≥20 receipts, ≥10
reviewed, ≥14 days, ≥95 % agreement, 0 failures), `not_yet` (with the reasons), `hitl_only`
(block/isolate/…: live means one-click approval, never autonomy), `log_only` (no vendor
connector yet) or `live`. Flip candidates come out lowest-blast-radius first (throttle,
challenge, …), which is the order the roadmap flips things live.

## Enforcement connectors (roadmap Phase 1.1)

`aegis/agents/response/connectors/` is the contract that turns a ResponseAgent decision
into a vendor action. A connector implements only `_do_apply` / `_do_rollback`; the base
class gives it idempotency (one receipt per connector × action × target, re-apply renews),
TTL (default 60 min, `ttl_sec=0` = permanent, `sweep_expired()` rolls back), shadow mode
(`AEGIS_ENFORCEMENT_MODE=shadow`, the default — receipts say what *would* have happened;
`live` makes real calls) and failure-as-receipt (a vendor refusal is a `failed` receipt the
agent parks for a human, never a crash, never a silent success). `ConnectorRegistry`
routes `action_type → connector` with the `LoggingConnector` as fallback, so today every
action still only logs — but through the same path the WAF / SOAR / Zscaler / CrowdStrike
connectors (1.2–1.3) will use.

The ResponseAgent now dispatches `_execute_auto` and `approve()` through the registry,
attaches the `Receipt` to each `ExecutedAction` (and to the ACP audit row via the guard),
keeps the per-minute blast-radius cap, and enforces a **two-person rule**: `block` /
`isolate` / `kill_process` / `rotate_credential` on a protected target
(`AEGIS_PROTECTED_TARGETS="10.0.0.0/8,prod-*"`) needs a distinct second approver.

## Vendor connectors + mock tenants (roadmap Phase 1.2)

`aegis/agents/response/connectors/waf.py` — **Imperva Cloud WAF** (Rules API v2: block → `RULE_ACTION_BLOCK_IP`,
challenge → `RULE_ACTION_CAPTCHA`, throttle → `RULE_ACTION_RATE`; rule id = rollback token) and **F5 BIG-IP AWAF**
(token login + ASM policy IP-address exception with `blockRequests=always`; block only). `soar.py` — **Cortex XSOAR**
(`POST /incident` with `playbookId`) and **Sentinel playbooks** (Logic App HTTP trigger URL, run id from
`x-ms-workflow-run-id`): every action type in `AEGIS_SOAR_PLAYBOOKS` becomes one playbook run; `<action>.undo`
names the reversing playbook, otherwise rollback fails on purpose and says a human must reverse it. All of them
talk through an injectable `transport` with bounded retries (429 / 5xx / dropped connection) and map vendor
refusals to `failed` receipts.

```
AEGIS_WAF_VENDOR=imperva  AEGIS_WAF_SITE_ID=… AEGIS_WAF_API_ID=… AEGIS_WAF_API_KEY=… [AEGIS_WAF_RATE_LIMIT=60]
AEGIS_WAF_VENDOR=f5       AEGIS_WAF_URL=https://bigip AEGIS_WAF_POLICY_ID=… AEGIS_WAF_USER/PASS or AEGIS_WAF_TOKEN
AEGIS_SOAR_VENDOR=xsoar   AEGIS_SOAR_URL=… AEGIS_SOAR_API_KEY=… [AEGIS_SOAR_AUTH_ID=…]  AEGIS_SOAR_PLAYBOOKS="isolate=Isolate-Host,isolate.undo=Release-Host,lock_account=Disable-User"
AEGIS_SOAR_VENDOR=sentinel AEGIS_SOAR_PLAYBOOKS="revoke_sessions=https://prod-11.logic.azure.com/…/invoke?…sig=…"
AEGIS_ENFORCEMENT_MODE=shadow|live   (shadow = every vendor connector dry-runs; default)
```

**No tenant yet?** `AEGIS_WAF_VENDOR=mock` / `AEGIS_SOAR_VENDOR=mock` run the *real* connector classes
against stateful in-process fakes (`mock_vendor.py`: rules, exceptions, incidents, runs, auth errors, 429 with
Retry-After, 5xx, dropped connections). That exercises the whole chain — ResponseAgent → connector → receipt →
dashboard → `python -m aegis.shadow report` — before credentials exist; on the day the tenant arrives only the
env block changes and one live smoke remains. The mocks implement the public API shapes as documented in
mid-2026 and prove our plumbing, not vendor behaviour.

## Alert sources (roadmap Phase 0.5)

`aegis/ingest/` turns bank telemetry into the alert dicts the orchestrator already
reads; set `AEGIS_SOURCES` to pick them (default `sample`):

| Source | Consumer | Config |
|---|---|---|
| `sample` | `aegis.infra.siem_source` | — |
| `splunk` | `aegis.infra.splunk_source.SplunkConsumer` | `SPLUNK_URL`, `SPLUNK_TOKEN`, `AEGIS_SPLUNK_SEARCH` |
| `sentinel` | `aegis.ingest.SentinelConsumer` — Log Analytics query API, KQL over `SecurityAlert`, entity graph folded into `user_id` / `host` / `source_ip` / `url` / `parent_process` / `cmdline` / `file_hash` | `SENTINEL_WORKSPACE_ID`, `SENTINEL_TENANT_ID`, `SENTINEL_CLIENT_ID`, `SENTINEL_CLIENT_SECRET`, optional `SENTINEL_KQL`, `SENTINEL_TIMESPAN` |
| `waf` | `aegis.ingest.WafConsumer` — Imperva / F5 ASM exports: CEF, F5 `key="value"` remote logging, JSON lines | `WAF_EVENT_FILE` |
| `acp` | `aegis.ingest.AcpGovernanceConsumer` — **what Q saw on the governed agents** (`GET /api/soc/events`): rogue `MascotAlert`s, `allowed=False` governance audit rows (Q37 blocks …), pause events → alerts carrying `agent_id` / `agent_framework` / `bu` / `host` / `control_code` | `ACP_DASHBOARD_URL`, `ACP_API_KEY`, optional `AEGIS_ACP_MIN_SEVERITY` (MEDIUM), `AEGIS_ACP_KINDS` |

**The Q ↔ AEGIS bridge.** Q (the dashboard) watches the *inside* — your own governed agents;
AEGIS watches the *outside*. The `acp` source closes the loop in one direction: a LangGraph agent
that Q37 blocked or the pause-gate stopped becomes a SOC alert, takes the **control-plane fast
path** (`orchestrator/control_plane.py`: a Q37 block, an `infra_attack` pause or a CRITICAL rogue
verdict is a *fact*, so the chain is `malicious` from the control evidence — no LLM opinion),
then goes through the swarm and the async tier like any confirmed intrusion: blast radius (what did
the agent touch before it was stopped), min-cut plan, HITL card, and campaign context that joins it
to any external traffic from its host. Lower-severity rogue events (budget runaway, control spikes)
go through normal triage. In the other direction, `threat_intel/publish.py` turns the live KEV /
NVD cache into advisories with `affects_frameworks` derived from CPE products
(`POST /api/cyber-risk/threat-intel/ingest`), so the dashboard's hourly threat-impact scan runs on
live intel instead of six hand-written entries (on when `AEGIS_CVE_INTEL=1` and a dashboard is
configured). **Scope note:** Q37 and the threat-impact scan only cover agents that run our SDK;
an *external* attacker's agent is AEGIS's side alone — agentic-chain detection, stack canaries,
client-exposure scan, WAF connector.

All consumers de-duplicate through a shared checkpoint (`AEGIS_CHECKPOINT`, default
`./.aegis-ingest.json`), survive restarts, retry throttling (Sentinel 429/5xx, re-auth
on 401) and never raise on one bad record. Fixtures under `aegis/ingest/fixtures/`
(a real-shape Log Analytics response, a mixed CEF / F5 / JSON WAF log) drive
`aegis/tests/test_ingest.py`, which also pushes every normalised alert through the
orchestrator.

## Scheduled remote routines

| Routine | When | What it does |
|---|---|---|
| AEGIS CVE-watch | Mon 09:00 IST | Scans aegis/requirements.txt against OSV.dev; opens issue on new advisories |
| AEGIS threat-intel refresh | daily 09:30 IST | Pulls fresh EPSS + CISA KEV; opens PR if material signal change |
| AEGIS meta-agent run | Mon 10:00 IST | Runs the meta-agent loop; opens issue if failures observed + proposals queued |
| AEGIS meta-agent RL | (manual on-demand) | RL component generator runs on synthetic threat scenarios |

## Production swap-in matrix

| Walking skeleton | Production target |
|---|---|
| MockClient / Anthropic API | Bedrock + PrivateLink **OR** Azure OpenAI w/ private endpoint **OR** self-hosted Gemma/Llama on bank GPU |
| In-memory PII tokenizer dict | Vault Transit / Voltage SecureData / Protegrity (HSM-backed FPE) |
| In-memory IOC store | Redis cluster + pgvector for similarity |
| Mock Splunk server | Splunk Enterprise / Cloud / QRadar / Sentinel |
| `print(...)` ServiceNow / Slack | ServiceNow REST + Slack incoming webhooks |
| In-memory honeytoken registry | Thinkst Canary / canarytokens.org |
| Mock self-healing pipeline | Argo Rollouts + Helm (manifests in `aegis/healing/k8s/`) |
| Hand-built mock CVE DB | OSV.dev API + scheduled refresh routine (already wired) |
| Linear surrogate policy.json | ONNX export of trained PPO + onnxruntime_go in tier0.go |
| Internal observability records | OpenTelemetry SDK + Tempo / Mimir / Honeycomb collector |
| Hand-built mock biometrics baseline | BioCatch / Castle / Onfido feature store |
| Hash-chained JSONL audit | WORM bucket / S3 Object Lock / Splunk Frozen |

## Design principles applied

1. **Strict data/instruction separation** — every untrusted input goes
   through `wrap_untrusted()`. Heuristic injection + obfuscation
   detection runs in parallel and surfaces matches as evidence.
2. **Structured outputs only** — agents produce `EvidenceChain`
   Pydantic models. No free-form action triggering.
3. **Multi-agent voting** — independent reviewer caps confidence on
   high-impact verdicts; dissent forces HITL.
4. **Tamper-evident audit** — append-only hash-chained JSONL.
5. **Honeytoken bypass** — touching a decoy is higher-confidence than
   any LLM verdict; separate fast path.
6. **Vendored thin LLM client** — official Anthropic SDK only, no
   community multi-provider lib (per the project plan's supply-chain
   hardening section). Production-shape: streaming, retries with
   exponential backoff on 429/5xx, prompt caching, token+cost budget
   with `TokenBudgetExceeded` blast cap.
7. **PII tokenization mandatory** — every LLM call goes through
   `TokenizingLLMClient` by default; raw PII never leaves the trusted
   boundary.
8. **Response Agent always-HITL list** — even if the agent is
   prompt-injected, irreversible actions can't fire without a human.
9. **Rate-limit cap on high-impact actions** — bounds blast radius if
   the agent itself is compromised.
10. **MTD safety constraints** — compliance-scoped assets never auto-
    rotate even when SAC suggests it.
11. **Tier separation** — Python for the LLM/agent layer, Go for the
    data plane; RL trained offline, deployed as exported policy.
12. **Causal layer above heuristics** — distinguishes correlation from
    causation in evidence chains via Bayesian-network inference.
13. **Observability of the agentic layer itself** — counters + spans
    so the bank's monitoring stack sees what its defender is doing.
14. **Self-monitoring** — Auth specialist watches the workload
    identities of other agents (per the plan); manifest declares the
    full agent identity inventory for CIEM ingestion.
15. **CI-enforced invariants** — manifest drift, eval regressions,
    PII roundtrip — all gated in GitHub Actions on every PR.

## Branch history

| Commit | What |
|---|---|
| `4440c7a` | walking-skeleton agentic L1 SOC analyst (orchestrator + perimeter + deception) |
| `abcd26f` | full architecture — auth + edr + vuln_discovery + patch + response + MTD + healing + intel + Tier-0 + RL |
| `020d2b7` | production-grade depth (adversarial red team, prod Anthropic client, RL pipeline depth, K8s manifests) |
| `7d5a4f5` | Splunk REST consumer + mock server |
| `895226b` | EPSS+KEV+PoC weighted vuln scoring |
| `32f9dd7` | meta-agent (heuristic) + scheduled threat-intel refresh |
| `caf2362` | Gemma-class RL component generator |
| `9151f7f` | unicode-obfuscation defense + agent identity manifest |
| `2d002db` | PII tokenization layer |
| `6d6b02b` | API Abuse specialist + Threat Intel pull-side + behavioral biometrics |
| `6be7e07` | Transaction/Fraud specialist + compliance reporter + GitHub Actions CI |
| `7fe0071` | Causal AI + production observability |

Push to GitHub: [Agentic_Endpoint_AEGIS branch on mahi80/rbi](https://github.com/mahi80/rbi/tree/Agentic_Endpoint_AEGIS).

## Compliance posture

- **DPDP Act 2023** — PII tokenized before any external LLM call;
  audit trail of every agent decision; human-reviewable evidence chain
  per decision.
- **PCI-DSS** — agent kept OUT of cardholder data scope via
  tokenization (only tokenized identifiers reach the reasoning layer).
- **RBI Cyber Security Framework** — agent-based detection per Master
  Direction; CERT-In auto-draft within the 6-hour reporting window.
- **SOX / ISO 27001 / SWIFT CSP** — full audit trail; tamper-evident
  hash-chained log; compliance reporter generates regulator-ready
  output (`compliance/report.py`).
- **Model governance** — prompts and model versions are change-
  controlled artifacts; prompt files are versioned in the repo;
  manifest verify catches drift between live code and the declared
  agent inventory.

## What's intentionally NOT in the walking skeleton

- Real BioCatch / Castle vendor API client (mock baseline only)
- Multi-region IOC sync transport over the wire (in-process demo only)
- Real ONNX runtime in Go via cgo (linear surrogate in JSON for now)
- Service mesh + Envoy ext_authz integration manifests
- Multi-tenant per-bank isolation (single tenant assumed)
- Real Vault / HSM integration for secrets (env vars + JIT pattern documented)
- Production observability collector deployment (manifests left for ops)
- Real STIX/TAXII 2.1 collection + paging (single-bundle pull only)
- Tested-at-scale latency proofs (synthetic env only)

These are the natural next-steps when promoting from "walking skeleton"
to "first bank deployment."
