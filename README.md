# ACP — AEGIS AI Governance Platform

**Enterprise AI governance for banking and regulated industries.**

37 active controls (Q1–Q37) | 6 compliance frameworks | 9 framework adapters | Agent Q autonomous SOC (`aegis/`) | One line of code

```python
from acp import govern
agent = govern(agent, "my-agent", bu="lending", budget=5.0)
# All 37 governance controls active (Q1-Q37, no reserved slots)
```

---

## What's new — October 2026 (on `main`; prod image `v60.27` predates it, `v60.28` deploy pending)

Everything below merged 20–21 Oct 2026. Deploying it = build `v60.28` from `main`, `alembic upgrade head` → **052**, set the env flags noted, redeploy via `acp-deploy.sh` (a `docker restart` does not reload env).

| Area | What | PR |
|---|---|---|
| SDK 0.7.2 | Heartbeat **423 pause-gate** honoured — a dashboard pause now actually stops the agent | #92 |
| SDK 0.8.0 | **Q37 Agent Infrastructure Guard**: cloud-metadata / link-local deny, destination allowlist, outbound attack filter, scan-burst; incident `AGENT_INFRA_ATTACK` = P1 | #95 |
| SDK 0.8.1 | Every control block writes an `allowed=False` audit row; dashboard `infra_attack` rogue detector auto-pauses by default | #96 |
| SDK 0.8.2 | `govern()` defaults could not run a single tool call (Q30 empty allowlist, Q20 unsigned intent, Q1/Q11 per-process counters) — fixed; `get_guard()`, `begin_task()` | #98 |
| SDK 0.8.3 | Q33 rate limiter configurable (`ACP_RATE_LIMIT`, was a fixed 100/min) | #108 |
| Dashboard | Rogue CRITICAL verdicts auto-pause (`ACP_ROGUE_AUTO_PAUSE`), Q26 host-based residency, `sqlalchemy<2.1` pin | #94 #91 #93 |
| Dashboard | HITL approve/reject now audited with decider, role, rationale; Approvals page prompts for the rationale | #100 #111 |
| Dashboard | SOC tables — `soc_evidence_chains`, `soc_proposals` (alembic **051**), `soc_action_receipts` (**052**); `/api/soc/*` incl. the versioned rule feed, dataset feed and receipts | #102 #110 |
| **AEGIS / Agent Q** | The autonomous-SOC subsystem promoted to `main` under `aegis/` — see the table below | #99–#114 |
| Loan app | `mahi80/loanapp` governed end to end (`govern()`, env-gated) — not deployed yet, SDK pin → 0.8.3 first | loanapp #1 #2 |

**AEGIS (`aegis/`) — what each piece does** (`python -m aegis.main` runs the whole chain; `aegis/README.md` has the detail):

| Piece | Does | Status |
|---|---|---|
| `agents/orchestrator/` + 10 specialists | Triage every SIEM alert, dispatch to perimeter / auth / EDR / API-abuse / transaction / cloud / DLP / email / mobile / wireless, independent re-vote, evidence chain per verdict | live-LLM eval **32/37** + 9/9 injection, p50 17 s (#114) |
| `agents/orchestrator/swarm.py` | On suspected alerts, 7 short-lived parallel workers (IOC extract, intel, blast radius, log hunt, deception, patch, analyst brief) merge evidence and re-vote; never lowers a verdict | #108 |
| `governance.py` | The SOC brain is itself an ACP-governed agent `SOC-AGENTQ-01` — every specialist and response is a governed tool call; dashboard pause-gate = kill switch | #99 |
| `hitl/` | HITL cards ride the dashboard approvals queue; decisions flow back to the `ResponseAgent` | #101 |
| `persist/` | Every evidence chain, proposal and enforcement receipt shipped to the dashboard | #103 #110 |
| `ingest/` | Microsoft Sentinel (KQL) and WAF (Imperva / F5 ASM) alert consumers, plus the Splunk one | #104 |
| `agents/response/connectors/` | Enforcement contract (idempotent, TTL'd, shadow-mode receipts) + **Imperva / F5 WAF and XSOAR / Sentinel-playbook connectors** with stateful mock tenants (`AEGIS_*_VENDOR=mock`) | #106 #113 — live smoke pending a tenant |
| `evolve/` | Human-accepted meta-agent proposals become a live rule feed the specialists apply at runtime (allowlisted symbols, revertible) | #107 |
| `dataset/` | Scrubbed alert snapshots captured into every chain; `python -m aegis.dataset export` → versioned SFT dataset with provenance, held-out eval split | #109 |
| `shadow/` | `python -m aegis.shadow report` — receipts vs. analyst decisions → which actions are ready to flip live | #110 |
| `eval/` | CI gate (`aegis-ci.yml`): 37 historical + 9 injection cases, red-team, property tests; `swarm_timing.py` for live-model measurements | — |

Step-by-step status: `docs/plans/aegis-production-roadmap.md`. Session handoff: `NEXT_SESSION.md`.

---

## Morning startup (vm-mirofish)

`vm-mirofish` auto-deallocates around **18:00 UTC daily** (DevTestLab schedule we haven't pinned down yet — fires from a `vmstartshutdown` SP that has no schedule resource in this RG). Run this each morning to bring the dashboard + loan agent back:

```bash
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish && sleep 90 && curl -sS https://dashboard.acpgovernance.com/health
```

Expect `{"status":"healthy",...}` after ~90 s. The loan-app containers have `restart: unless-stopped` set on them, so they auto-recover with the VM — no separate `docker compose up` needed.

If `/health` doesn't return after 2 min, ssh into the VM and check `sudo docker ps` — redeploy with `sudo /usr/local/bin/acp-deploy.sh v60.13-monolith` if the dashboard container failed to come up.

---

## Enterprise deployment — pick your cloud

ACP is **cloud-portable by design**. The same `acpgovernance/acp:v59.5.3-monolith` image runs unchanged on:

| Path | Where | Cost (small/DR) | Source |
|---|---|---|---|
| Azure Container Apps | Azure | ~$40-60/mo | [`deploy/azure/aca.bicep`](deploy/azure/aca.bicep) |
| AWS App Runner | AWS | ~$95/mo | [`deploy/aws/apprunner.yaml`](deploy/aws/apprunner.yaml) |
| GCP Cloud Run | GCP | ~$25-45/mo | [`deploy/gcp/cloudrun.tf`](deploy/gcp/cloudrun.tf) |
| Docker Compose | On-prem / air-gapped | hardware only | [`deploy/docker-compose.yml`](deploy/docker-compose.yml) |
| Helm chart | AKS / EKS / GKE / k3s / OpenShift | varies | [`charts/acp/`](charts/acp/) |

Full step-by-step guide with smoke tests, hardening checklist, and migration paths between deployments: **[docs/deploy-enterprise.md](docs/deploy-enterprise.md)**.

---

## RBI FREE-AI conformance

ACP covers **all 13 RE-facing recommendations** of the RBI _Framework for Responsible and Ethical Enablement of Artificial Intelligence (FREE-AI), August 2025_ — Recs 14, 15, 16, 17, 18, 19, 20, 22, 23, 24, 25 fully covered; Rec 10 covered via Q chat + `/guide`; Rec 21 (BCP) partial, DR wire-up pending v59.6. The other 13 recommendations (1-9, 11-13, 26) are upstream regulator/industry responsibilities outside any RE-facing platform's scope.

Full conformance map with code references, test files, and live-verification commands per recommendation: **[docs/rbi-free-ai-conformance.md](docs/rbi-free-ai-conformance.md)**.

---

## End-to-end verification (2026-04-26 night, all 5 tests passed)

| # | Test | Result |
|---|---|---|
| 1 | `/onboard` Apply Q's fix flow (API equivalent — Chrome MCP offline) | ✅ Pick lending BU → 1 WARN (NO_FRAMEWORK, rec=rbi_free_ai) → set compliance_frameworks → 0 advice (clean) |
| 2 | Auto-pause end-to-end (scratch agent + ACP_THREAT_AUTO_PAUSE=1 + manual scan + verify pause + cleanup) | ✅ paused_at set, paused_reason cites LANGCHAIN-2024-EXEC, audit chain DETECTED→AUTO_PAUSE complete. **Bonus**: found + fixed v59.5.3 dedup-skip-pause bug |
| 3a | Q chat — "any MCP threats?" (deterministic intent) | ✅ 4 advisories returned in <1s with Q36_MCPServerTrust mitigation cited |
| 3b | Q chat — "What is VulnOps?" (Groq narrative) | ✅ Operator-question intent, 2s response with correct endpoint paths |
| 4 | `/metrics` scrape — `acp_threat_impact_*` Prometheus series | ✅ All 6 series present + `acp_agents_paused` gauge |
| 5 | Hourly scheduler tick log | ✅ `[threat_impact] hourly scan: agents=1 advisories=16 matches=0` at 19:43:29 |

State after testing: scratch agent deleted, `ACP_THREAT_AUTO_PAUSE` flag back OFF, 0 paused agents, live image `v59.5.3-monolith`.

---

## Why ACP — vs the analyst-vetted competitive set

### The Forrester Wave™: AI Governance Solutions, Q3 2025 (publicly confirmed positions)

| Vendor | Position | What they're best at |
|---|---|---|
| **Credo AI** | Leader | AI policy management, regulatory compliance audit, governance-as-strategy for the boardroom. $41.3M raised, Mastercard customer. The brand a CISO has heard of. |
| **IBM watsonx.governance** | Leader | Enterprise reach via IBM consulting + Red Hat distribution. The "nobody got fired for buying IBM" play. |
| **Monitaur** | Strong Performer + Customer Favorite | Vision + pricing transparency + AI accelerators (highest possible scores). Underrated. |
| **Collibra** | Strong Performer | Bridges data governance + AI governance — dual Forrester Wave recognition (Leader in Data Governance Wave too). |
| **Holistic AI** | Strong Performer | Bias auditing, NYC LL144 compliance, technical assurance + red teaming. |

The other 5 of 10 evaluated vendors aren't publicly disclosed (Contenders / Challengers who didn't issue press releases). Notable category competitors **not** confirmed in the Forrester Wave but worth knowing:

- **Saidot** (Finnish, OECD-listed AI governance platform, on Azure Marketplace)
- **Fairly AI**, **Modulos** — smaller AI governance vendors
- **Galileo** — recently launched "Agent Control," an open-source AI agent control plane. Architecturally the closest cousin to ACP outside Bifrost.
- **OneTrust AI Governance** — bundles into existing GRC/privacy footprint; distribution wedge you can't beat if customer already runs OneTrust for GDPR.

### The category split into four architectural camps in 2025–2026

- **Cloud SaaS dashboards** (Credo AI, IBM watsonx.governance, Collibra, Holistic AI, Monitaur, OneTrust, Saidot) — log in, configure policies, run quarterly audits, export PDF reports. Governance happens **after** the AI agent ran. Data leaves your VPC to be assessed.
- **ML/LLM observability platforms** (Arize, Fiddler) — deep traces, evaluations, drift monitoring; great for "what did my AI do yesterday" but reactive, not enforcing. Arize Phoenix is the open-source half.
- **Point-solution security tools** (Lakera [acquired by Check Point Sept 2025], Protect AI, HiddenLayer) — laser-focused on one threat class (prompt injection / model security). Not full governance — they slot **inside** an enforcement layer. Lakera-via-Check-Point now has enterprise firewall distribution; bigger threat than the standalone startup era.
- **Runtime governance, in your data center** (ACP, Bifrost, Galileo Agent Control) — controls fire **inside** the request pipeline, sub-100 ms decisions, no data leaves the customer perimeter. Bifrost uses a proxy/gateway pattern; ACP uses an in-process SDK decorator (`govern()`) and ships with all of the above bundled (Q25 PIIScanner / Q29 InjectionFirewall / Q23 RedTeam / Q4 Tracing / Q10 DriftDetection).

ACP's specific wedges:

| Wedge | What it means | Why competitors don't have it |
|---|---|---|
| **Q — autonomous SOC mascot** | A virtual SOC analyst that watches every agent on a 30 s cadence, correlates multi-signal incidents, self-evolves via genetic algorithm, semantic memory across alerts, real-time onboarding guidance, threat-intel-aware chat | Cloud SaaS dashboards have no equivalent — they're configuration consoles, not autonomous agents. You manually click "run audit" on theirs. |
| **Runtime enforcement at SDK layer** | `govern()` decorator fires inside the request path; sub-100 ms control decisions; in-process, no proxy infra needed | Credo AI's January 2026 SDK is for assessment + policy mapping, not runtime blocking. Bifrost is the only real architectural cousin. |
| **MCP supply-chain depth** | Q36 MCPServerTrust does TOFU pinning + manifest-drift detection + live ingestion of MCP CVE feeds (LiteLLM, GPT-Researcher, HiddenLayer advisories) | MCP standard is only ~12 months old; most competitors haven't shipped MCP coverage at this depth yet |
| **Self-deployed / on-prem** | Full Docker compose, runs in customer VPC, local Gemma SLM option, no data leaves the perimeter | All listed competitors are SaaS-only. RBI-regulated entities can't ship customer data to US-hosted SLMs — this is a hard requirement, not a preference. |
| **Bundled vulnerability scanning** | AEGIS scanner detects CVEs in agent dependencies + typosquat detection + auto-quarantine flow | SaaS competitors send you to Snyk / Dependabot — fragmented audit trail |
| **RBI FREE-AI deep mapping** | All 26 RBI Recommendations mapped to specific Q-controls; CISO-grade narration; DPDPA-aware PII handling | Credo / Holistic are US/EU-focused. They'd need 18+ months and an India presence to catch up. |
| **Per-call audit + deterministic replay** | Q4 traces every LLM call with full reproducibility; Q14 fairness checks logged with evidence; redaction events auditable | SaaS competitors do batch audit reports, not per-call traces |
| **Velocity** | Bootstrapped, lean, ships multiple times per day | Enterprise SaaS competitors gate releases through QA + sales enablement + support training; ship quarterly |

### The 30-second elevator pitch against Credo AI

> Credo AI tells your board what to govern — quarterly policy audits, EU AI Act packs, board reports. ACP **enforces** it at runtime, in your data center, with an autonomous agent that watches every call your AI agents make. Sub-100 ms decisions, RBI FREE-AI-aware out of the box, ships with vulnerability scanning bundled. We're not a dashboard you log into — we're an AI that polices your AI.

### Where ACP is **not** the right fit

Honest cuts so a buyer can self-qualify:
- **Pure US/EU regulated entity that already trusts US cloud** → Credo AI's brand recognition + Forrester Wave leadership wins. Use ACP only if you need on-prem.
- **Buyer is a CRO/CISO who wants quarterly board reports more than runtime control** → Credo AI's Measurable Trust narrative is more polished today. ACP wins on technical depth, not deck polish.
- **Need NYC Local Law 144 bias audits as your primary use case** → Holistic AI is purpose-built for that single regulation.
- **Already standardised on OneTrust for GDPR / privacy** → OneTrust AI Governance bundles into your existing footprint with zero new procurement.
- **Need deep ML observability — feature drift, embedding-space monitoring, custom evals** → Arize / Fiddler are purpose-built. ACP covers Q10 DriftDetection + Q4 Tracing for governance needs, but Arize's depth on ML telemetry is unmatched. Pair them: Arize for what your AI did, ACP for stopping it from doing the wrong thing.
- **Just need a prompt-injection guardrail at the API layer** → Lakera Guard is purpose-built and battle-tested for that single threat class (98%+ detection rate, sub-50 ms latency, founded 2021 in Zurich, acquired by Check Point in Sept 2025). ACP's Q29 InjectionFirewall covers injection plus 32 other controls in one package — but if injection is your *only* concern AND you already run Check Point firewalls, Lakera-via-Check-Point integrates cleanly into that footprint.
- **Already a Check Point shop with Infinity / CloudGuard deployed** → Lakera (now part of Check Point's AI Security Center of Excellence) bundles into your existing security console with zero new procurement. Pick ACP only if you need governance breadth beyond AI threat-detection.

ACP wins decisively when the buyer is: **an Indian regulated entity (bank / NBFC / insurance / mutual fund) that needs runtime enforcement of RBI FREE-AI on production AI agents without data leaving their VPC.** Everywhere else, evaluate honestly.

### Pitch-deck takeaways from the Forrester Wave Q3 2025 read

1. **Top-5 to study head-to-head**: Credo AI, IBM watsonx.governance, Collibra, Holistic AI, Monitaur. These are the analyst-vetted leaders/strong-performers — not the longer category list.
2. **Monitaur is the underrated one** — Forrester scored them highest in vision + pricing transparency + AI accelerators. If you're targeting a specific buyer, study how Monitaur prices first; they may be the actual price floor in a bake-off.
3. **Galileo Agent Control** (open-source) is the new entrant in your runtime-governance camp — closest architectural cousin to ACP outside Bifrost. Worth a focused competitive teardown so you know how to position against it before they accumulate logos.
4. **Lakera-via-Check-Point** changes the prompt-injection point-solution lane. They now have enterprise firewall distribution; if your buyer is a Check Point shop, lead with governance breadth (33 controls) rather than injection alone (Q29 vs Lakera Guard is a fair fight at best).
5. **Everest Group** has no dedicated AI Governance Products PEAK Matrix in 2025; their AI assessments cover services-side firms (Capgemini, Deloitte, SDG, Omilia). **Forrester is the right analyst benchmark** for this category.

### Sources (web-verified, 2026-04-27)

- [Forrester Wave™: AI Governance Solutions, Q3 2025](https://www.forrester.com/report/the-forrester-wave-tm-ai-governance-solutions-q3-2025/RES184849)
- [Credo AI named Leader (BusinessWire)](https://www.businesswire.com/news/home/20250825500906/en/Credo-AI-Named-a-Leader-in-2025-AI-Governance-Solutions-Report)
- [Credo AI Forrester Wave page](https://www.credo.ai/forrester-wave)
- [Collibra Strong Performer announcement](https://www.collibra.com/resources/collibra-strong-performer-forrester-wave-ai-governance-platforms-q3-2025)
- [IBM watsonx.governance Forrester recognition](https://www.ibm.com/new/announcements/governing-ai-with-confidence-our-journey-with-watsonx-governance)
- [Check Point acquires Lakera (Sept 2025)](https://www.checkpoint.com/press-releases/check-point-acquires-lakera-to-deliver-end-to-end-ai-security-for-enterprises/)
- [Holistic AI governance platform](https://www.holisticai.com/ai-governance-platform)
- [Monitaur AI governance](https://www.monitaur.ai/)
- [Galileo Agent Control (open-source AI agent control plane)](https://galileo.ai/blog/announcing-agent-control)
- [Saidot AI Governance Platform](https://www.saidot.ai/product)

---

## 🛠 Operating the live system

The platform runs as `acpgovernance/acp:v58.4-monolith` on `vm-mirofish` (Azure RG-ACP-DASHBOARD), exposed at `https://dashboard.acpgovernance.com`. Every commit on `main` is a candidate deploy — the `acp-deploy.sh` script on the VM pulls, rebuilds, swaps, and health-checks in ~90 s.

### 1. Wake up vm-mirofish (if deallocated overnight)

```bash
# Start the VM (no-op if already running — takes ~30s from deallocated)
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish

# Optional capacity bump for heavy demo load (10+ concurrent viewers):
# az vm resize -g RG-ACP-DASHBOARD -n vm-mirofish --size Standard_B4ms

# Confirm it's up
az vm show -g RG-ACP-DASHBOARD -n vm-mirofish -d --query "{size:hardwareProfile.vmSize, power:powerState}" -o table
```

### 2. Confirm containers + dashboard are healthy

```bash
az vm run-command invoke -g RG-ACP-DASHBOARD -n vm-mirofish --command-id RunShellScript \
  --scripts 'docker ps --filter name=acp-google --format "{{.Image}} | {{.Status}}"' \
  --query "value[0].message" -o tsv

# Then hit health externally
curl -sk https://dashboard.acpgovernance.com/health -o /dev/null -w "health=%{http_code}\n"
# Expect: acpgovernance/acp:v58.4-monolith | Up XXX (healthy)
#         health=200
```

**Standard deploy of any new tag** (v58.x or later) — the script handles git pull, docker build, container swap, alembic upgrade, health-check, and DR sync in one shot:

```bash
ssh -i ~/.ssh/id_rsa azureuser@20.219.134.205 \
  "sudo /usr/local/bin/acp-deploy.sh <new-tag>-monolith"
# e.g. acp-deploy.sh v58.5-monolith
```

### 3. Live dashboards to bookmark

- [/](https://dashboard.acpgovernance.com/) — Overview (33 controls, agent count, heartbeats)
- [/ai-policy](https://dashboard.acpgovernance.com/ai-policy) — Board-Approved AI Policy (Rec 14)
- [/grievances](https://dashboard.acpgovernance.com/grievances) — Consumer grievance register (Rec 18)
- [/bcp-drills](https://dashboard.acpgovernance.com/bcp-drills) — AI BCP drills (Rec 21)
- [/mcp-trust](https://dashboard.acpgovernance.com/mcp-trust) — MCP Server Trust (Q36)
- [/vulnops](https://dashboard.acpgovernance.com/vulnops) — Vuln scanner + in-process refresh
- [/guide.html](https://dashboard.acpgovernance.com/guide.html) — Control reference (hard-refresh Ctrl+Shift+R if stale)

### 4. Rollback lever (if a fresh deploy misbehaves)

The previous tag (e.g. `acpgovernance/acp:v58.3-monolith`) is cached on `vm-mirofish` after every deploy. Swap back in ~25 s:

```bash
ssh -i ~/.ssh/id_rsa azureuser@20.219.134.205 "bash -c '
  docker stop acp-google && docker rm acp-google &&
  docker run -d --name acp-google --restart unless-stopped --network acp-net \
    -p 3000:3000 -p 4000:4000 -p 4001:4001 -p 8080:8080 \
    -v bd58588412588c0ce3b475f39dea9e5bc9849bded5aeea68781810414168b234:/app/acp-license-server/keys \
    -v /var/run/docker.sock:/var/run/docker.sock \
    --env-file /root/acp-google.env \
    acpgovernance/acp:v58.3-monolith &&
  docker network connect loan-origination-agents_loan-network acp-google
'"
```

### 5. Where to read more

- [`docs/q-ciso-brief.md`](docs/q-ciso-brief.md) — 4-page proof brief mapping recent attack patterns (MCP supply-chain compromise, GitHub-token theft via MCP, indirect prompt injection, etc.) to the Q-control that defends against each.
- [`docs/scope-d-audit.md`](docs/scope-d-audit.md) — Scope D verifier story (8-framework conformance matrix).

---

## Quick Start

```bash
git clone https://github.com/mahi80/AgentControl.git
cd AgentControl/deploy/one-click
./setup.sh
```

Dashboard at `https://your-domain:3000` — 50 agents, 36 active controls, no license needed.

---

## Q — the autonomous SOC mascot

**Q** is the Star-Trek-flavoured observer character that lives inside the AEGIS dashboard. Product brand stays AEGIS; Q is the analyst that watches your agents on your behalf. Q narrates locally on a Gemma 3 4B model via an Ollama sidecar — **no external SLM egress** — which is the part banking CISOs care about most.

### What Q watches (10 detector classes, every 30 s)

| Detector | Fires when… |
|---|---|
| `heartbeat_silence` | A running agent stops sending heartbeats for >60 s |
| `fresh_incident` | A P1/P2 `IncidentModel` row appears |
| `control_spike` | An (agent_id, incident_type) burst >3× the 24-h baseline |
| `budget_runaway` | 60-min cost burn >2× rolling hourly average |
| `undeclared_subagent` | Agent invokes a tool that looks like another agent not in `sub_agents_json` |
| `threat_detection_open` | An ATLAS-mapped detection (Q23/Q36 + 4 rules) goes open |
| `cyber_risk_critical` | An agent's blended 0–100 cyber-risk score crosses ≥81 |
| `cyber_risk_jump` | An agent's score jumps ≥20 points inside 60 min |
| `threat_intel_pulse` | Once a day, surface OWASP/ATLAS advisories matched to the agent's framework + BU + tier |
| `relaxation_opportunity` | After 30 calm days, propose relaxing controls operator-set at registration (sacred-set guarded, never auto-applied) |
| `correlated_pattern` | ≥2 detectors fire on the same agent inside a window — meta-alert with named patterns (e.g. `agent_compromised_suspect` = `control_spike` + `budget_runaway`) |

### How Q gets smarter over time

- **RLHF self-evolution** (v56.x) — every operator pause/kill/dismiss on a Q alert becomes a reward signal. Every 6 h, a genetic algorithm replays the last 7 days of alerts vs feedback against candidate detector thresholds, gated by 7 hard safety constraints. Operator-gated promote on every evolution; optional `ACP_MASCOT_AUTO_PROMOTE` env opts into auto-promotion when fitness > baseline × 1.05 with zero safety violations.
- **Live threat-intel ingestion** (v58.3) — daily fetch from the GitHub Security Advisories REST API filtered to the AI ecosystem (langchain / langgraph / crewai / openai / anthropic / …). Off by default; `ACP_THREAT_INTEL_FETCH=1` opts in. Seed JSON wins on id collisions, fetched advisories supplement.
- **Multi-signal correlation** (v58.3) — declarative `CorrelationPattern` data; 5 built-in patterns (compromise suspect, attack-silenced agent, ATLAS-technique-landed, multi-control failure, shadow sub-agent + spike). Extend by adding a dataclass entry.
- **Semantic memory** (v58.3) — `mascot_memory.py` embeds every alert (Ollama `nomic-embed-text` or deterministic SHA-256 hash fallback) and exposes `GET /ai/mascot/recall` so Q can answer "have we seen this before?" via cosine over the last 90 days.
- **Control-relaxation recommendations** (v58.0) — after 30 calm days, propose downgrading non-sacred controls that fired 0× in the window. **Q25 (PII), Q29 (Injection), Q28 (Hallucination), Q13 (Compliance), and Q14 (Fairness on financial BUs) are sacred** — never offered. Q6 (Autonomy) only TIER_1 → TIER_2, never TIER_3. Operator must `[Approve all]` / `[Approve specific]` / `[Reject]`; every applied relaxation writes a `RELAX_CONTROL` `audit_log` row carrying the full proposal payload so re-tightening is one click.

For the CISO-facing version of all this — recent attack patterns mapped to the Q-control that defends against each, plus read-only verification commands — see [`docs/q-ciso-brief.md`](docs/q-ciso-brief.md).

---

## What It Does

ACP wraps any AI agent with runtime governance. The SDK intercepts every tool call and enforces 37 active controls (Q1–Q37) — budget limits, PII scanning, approval gates, bias detection, hallucination checks, MCP-server trust, and more.

**Supported frameworks:** LangGraph, CrewAI, Azure AI, AWS Bedrock, Databricks, MCP, A2A, OpenAI Agents, Copilot Studio

**Compliance:** EU AI Act, GDPR, RBI FREE-AI (77 sub-controls), OWASP LLM Top 10, NIST AI RMF, UK AI Framework

## Architecture

![ACP Architecture](docs/images/acp-complete-architecture.png)

```
  Your Code                          ACP SDK                              Dashboard
  ─────────                          ───────                              ─────────
                                                                     
  from acp import govern      ┌─ pre_check (before tool call) ──┐   
  agent = govern(agent, ...)  │  Q1  Loop Guard                 │   ┌─────────────────┐
       │                      │  Q6  Autonomy Gate               │   │ React 32 pages  │
       │                      │  Q8  Security Scanner            │   │ PostgreSQL      │
       ▼                      │  Q29 Injection Firewall          │   │ Redis           │
  agent.invoke(query)         │  Q30 Tool Permissions            │   └────────┬────────┘
       │                      │  Q33 Rate Limiter                │            │
       │                      │  Q35 Data Flow Control           │            │
       ▼                      └──────────────────────────────────┘            │
  Tool executes                                                              │
       │                      ┌─ post_check (after tool call) ──┐            │
       │                      │  Q11 Cost Budget                 │   ┌───────┴────────┐
       ▼                      │  Q4  Tracing → Langfuse          │   │ Langfuse       │
  Result returned             │  Q7  Quality Metrics             │   │ Prometheus     │
       │                      │  Q28 Hallucination Guard         │   │ Grafana        │
       │                      │  Q32 AI Provenance               │   │ Alertmanager   │
       ▼                      │  Q34 Confidentiality             │   └────────────────┘
  Response to user            │  Q31 Memory Governance           │
                              └──────────────────────────────────┘
```

See [architecture.md](docs/architecture.md) and [architecture-diagrams.md](docs/architecture-diagrams.md) for detailed diagrams.

### System topology (v18)

Higher-level view of the deployed dashboard container, the managed data services behind it, and what the customer agent sends inbound.

```mermaid
flowchart TB
    subgraph CUSTOMER["CUSTOMER AGENT — customer repo, any framework"]
        AGENT["LangGraph / CrewAI / MCP / A2A / Azure / Bedrock / Databricks / Copilot / OpenAI<br/><br/><b>acp-sdk.govern()</b> wraps the compiled graph<br/>32 runtime controls applied in-process<br/>outbound heartbeats every 10s (HTTPS)<br/>batch audit + trace flushes"]
    end

    subgraph DASHBOARD["ACP DASHBOARD CONTAINER — acpgovernance/acp:v58.4-monolith"]
        subgraph FASTAPI["FastAPI · app.py"]
            ALEMBIC["Alembic migrations on boot<br/>(head = 022)"]
            SCHED["APScheduler<br/>6h canary rotation<br/><b>NEW in v18</b> (replaces host cron)"]
            SIGN["report_signer<br/>RSA-PSS-SHA512<br/><b>NEW in v18</b> (uses license-server key)"]
            REVIEW["_maybe_open_review()<br/>auto-populate Review Queue<br/><b>NEW in v18</b> (blocked / PII / bias / injection)"]
            NOTIFY["_send_notification()<br/>Slack · Teams · Telegram · SMTP<br/>(SMTP <b>NEW in v18</b>)"]
        end

        subgraph UI["React SPA · 33 pages"]
            PAGES["Overview · Agents · Controls · Audit · Traces · Cost · Drift<br/>Compliance · RedTeam · Evaluations<br/>Reports (signed + verify v18) · DPIA (full backend v18)<br/>Onboard · OnboardingApprovals · GovernanceMap<br/>Simulation3D (click-to-reprobe v18) · FrameworkConformance<br/>VulnOps · DLP · AIRegistry · ActivityLog<br/>Approvals (agent_id filter v18) · ReviewQueue<br/>Sessions · Memory · Policies · Notifications<br/>License · ClientView · RegisterOrganization"]
        end

        WS["WebSocket /ws — real-time<br/>control_toggled · sandbox_run_* · heartbeat · approval-needed"]
    end

    subgraph AZURE["Azure managed services"]
        PG[("<b>Azure PostgreSQL Flexible</b> · acp-postgres-db (B1ms)<br/><br/>audit_log · trace_spans · agents<br/>(+ canary_enabled, last_canary_at — v18)<br/>onboarding_requests · sandbox_test_runs · canary_runs<br/><b>report_log</b> (v18) · <b>dpia_reports</b> (v18)<br/>alembic_version = 022")]
        REDIS[("<b>Azure Cache for Redis</b> · acp-redis-cache (Basic C0)<br/><br/>heartbeat buffer · session tokens · rate-limit counters<br/><i>ephemeral — nothing persistent here</i>")]
    end

    AGENT -->|outbound HTTPS only<br/>no inbound from ACP| FASTAPI
    FASTAPI <-->|sslmode=require| PG
    FASTAPI <-->|TLS rediss://:6380| REDIS
    FASTAPI --> UI
    FASTAPI --> WS
    UI -.subscribes.-> WS

    classDef newv18 fill:#ede9fe,stroke:#6366f1,stroke-width:2px
    class SCHED,SIGN,REVIEW newv18
```

### Onboarding flow (after CIO approval)

```mermaid
flowchart LR
    A["CIO approves<br/>onboarding"]
    B["1. AEGIS scans<br/>customer repo<br/>(acp-sdk/scanners/<br/>acp_scanner.py +<br/>scan_terraform.py)"]
    C["2. acp_apply.py<br/>injects govern()<br/>at integration points"]
    D["3. Opens branch<br/>acp/govern-{code}<br/>on customer GitHub<br/>— customer merges<br/>when ready"]
    E["4. sandbox_runner<br/>fires 30 probes (Q1…Q35)<br/>against live agent's<br/>audit_log"]
    F["5. Results on<br/>Integration Tests tab;<br/>click-to-reprobe<br/>per sub-agent (v18)"]

    A --> B --> C --> D --> E --> F
```

---

## The 37 Controls

| # | Control | What It Does | Category |
|---|---------|-------------|----------|
| Q1 | Loop Prevention | Iteration caps, circuit breakers, dead-man switch | Safety |
| Q2 | Policy Engine | Business rules enforced in code | Safety |
| Q3 | Version Control | Prompt registry, shadow deploy, rollback | Operations |
| Q4 | Tracing | Full trace capture, deterministic replay | Observability |
| Q5 | Saga Pattern | Partial failure handling, compensating transactions | Reliability |
| Q6 | Autonomy Tiers | Read-only / Supervised / Autonomous | Access Control |
| Q7 | Decision Quality | Business-impact scoring, override rate tracking | Metrics |
| Q8 | Data Security | Zero credential injection, PII detection, BU isolation | Security |
| Q9 | Determinism | Rules for safety decisions, LLM for analytics | Safety |
| Q10 | Drift Detection | Baseline comparison, retraining triggers | Monitoring |
| Q11 | Cost Optimization | Per-agent budgets, 3-tier enforcement, model routing | Finance |
| Q12 | Human Feedback | RLHF data capture, active learning | Learning |
| Q13 | Compliance | 6 regulatory frameworks with gap analysis | Legal |
| Q14 | Bias Detection | Fairness metrics across protected attributes | Ethics |
| Q15 | Explainability | CoT logging, decision rationale, disclosure | Transparency |
| Q16 | Dependency Mgmt | Circuit breakers for upstream services | Reliability |
| Q17 | A/B Testing | Variant assignment, outcome recording | Optimization |
| Q18 | Multi-Tenancy | Business unit isolation, data access control | Isolation |
| Q19 | User Consent | Granular permissions, GDPR-compliant | Privacy |
| Q20 | Agent Auth | Cryptographic identity, intent signing | Security |
| Q21 | Disaster Recovery | State checkpoints, failover | Reliability |
| Q22 | SLA Monitoring | Latency tracking, availability metrics | Operations |
| Q23 | Red Teaming | OWASP LLM Top 10 adversarial testing | Security |
| Q24 | Orchestration | Multi-agent deadlock detection | Coordination |
| Q25 | PII/DLP Scanner | Aadhaar, PAN, credit card, SSN detection | Privacy |
| Q26 | Data Residency | Cross-border data flow blocking | Compliance |
| Q27 | Incident Escalation | P1-P4 severity, SLA timers, auto-escalation | Operations |
| Q28 | Hallucination Guard | Fabricated facts detection, grounding scores | Safety |
| Q29 | Injection Firewall | Semantic prompt injection detection (MCP/A2A) | Security |
| Q30 | Tool Permissions | Per-agent MCP tool allowlist/blocklist | Access Control |
| Q31 | Memory Governance | GDPR Article 17, retention, PII mode, BU isolation | Privacy |
| Q32 | AI Provenance | EU AI Act Article 50 watermark, chain of custody | Transparency |
| Q33 | Rate Limiter | Per-tool/per-agent rate limits, burst detection | Operations |
| Q34 | Confidentiality | AUTO classify PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED | Security |
| Q35 | Data Flow Control | Cross-agent A2A lineage, taint tracking, consent | Compliance |
| Q36 | MCP Server Trust | TOFU pinning, manifest-drift detection, MCP CVE feed | Security |
| Q37 | Infrastructure Guard | Cloud-metadata / link-local deny, destination allowlist, outbound attack + scan-burst detection | Security |

---

## Dashboard (32 Pages)

| Section | Pages |
|---------|-------|
| **Overview** | Home dashboard with agent stats, cost, tool calls |
| **Agent Management** | All Agents (lifecycle control), Processes (workflow view) |
| **Governance** | Approvals (human-in-the-loop), Review Queue |
| **Onboarding** | 4-step wizard, Onboarding Approvals (BU → CIO) |
| **Monitoring** | 35 Controls, Audit Log, Traces, Cost Center, Drift Monitor, Compliance, Red Team, Activity Log |
| **Security** | DLP/PII Scanner, Incidents, AI Registry, VulnOps |
| **Regulatory** | Reports (Word export, 6 frameworks), DPIA (GDPR Article 35) |
| **Analytics** | Sessions, Evaluations, Memory |
| **Admin** | Organization, Global Policies, Notifications, License, Client View |

---

## Onboarding Flow — Full End-to-End

Complete agent lifecycle from first click to live runtime governance.

### Stage 1 — Onboarding (Dashboard UI)

User opens `/onboard` and completes the 4-step wizard.

| Step | What | API call |
|---|---|---|
| **1. Organization** | BU → Process → Sub-Process → Risk Level | `GET /api/enterprise/config` |
| **2. Agent Details** | Git token → repo → branch → subdirectory | `GET /api/git/repos`, `POST /api/onboarding/detect-framework` |
| **3. Governance** | Criticality + 30+ control params + checkbox grid to enable/disable specific controls | *(client-side until submit)* |
| **4. Review** | Confirm all fields → submit | `POST /api/onboarding` |

Live feedback during Step 3:
- Risk Score gauge updates as sliders change
- Monthly cost estimator recalculates
- Inline pipeline preview animates with new config
- "Preview Governance" button opens `/simulation` with current config

On submit:
- Creates `OnboardingRequest` row with status `pending`
- Triggers AEGIS vulnerability scanner on the repo (async, 30-60 sec)
- Triggers ACP integration-point scanner (framework auto-detect + sentinel fallback)
- Returns `{ request_id, status: "pending" }`

#### Framework auto-detection vs `# acp:inject` sentinel

The ACP scanner pattern-matches on known compile-point shapes. Auto-detected frameworks:

| Framework | Pattern |
|---|---|
| LangGraph | `.compile()` on var named graph/builder/workflow/chain/supervisor/app |
| CrewAI | `Crew(...)` instantiation |
| OpenAI Agents | `Agent(...)` / `Runner(...)` |
| FastMCP / MCP | `FastMCP(...)` / `MCPServer(...)` |
| Azure AI Foundry | `create_agent(...)` on `AIProjectClient` |
| AWS Bedrock (Strands) | `Agent(...)` |
| Databricks | classes inheriting `ChatAgent` / `ResponsesAgent` |
| Copilot Studio | classes inheriting `ActivityHandler` |
| Google A2A | `A2AClient` / `A2AServer` / `InMemoryRunner` |
| EvoAgentX | workflow graph build |

**If your framework isn't in the table** (custom orchestrator, in-house DSL, exotic pattern), add a `# acp:inject` comment one line above the assignment you want governance wrapped around:

```python
# acp:inject
supervisor = MyCustomOrchestrator.from_spec(tools=tools, policy="react")
```

The scanner treats the next `Assign` / `AnnAssign` node as an integration point (`framework=custom, method=sentinel`). Additive to framework detection — a LangGraph repo with a sentinel gets both the auto-detected `.compile()` point AND the sentinel-declared one.

Rules:
- Case-insensitive (`# ACP:inject` works)
- Comment must be on its own line
- Trailing text after the keyword is ignored
- Works at module level or inside functions/methods
- Multiple sentinels per file = multiple integration points

### Stage 2 — Approval Workflow

| Role | Page | Action | API call |
|---|---|---|---|
| **BU Head** | `/onboarding` | Reviews AEGIS scan + governance config → Approve | `POST /api/onboarding/{id}/bu-approve` |
| **CIO** | `/onboarding` | Final sign-off (required for HIGH/CRITICAL risk) | `POST /api/onboarding/{id}/cio-approve` |

#### Scan-quality guardrail

Before any human approval, the Approvals detail view renders every
`scan_warnings` entry from the scanner in a prominent Alert banner.
If `NO_INTEGRATION_POINTS` is present (scanner found neither a
recognized framework pattern nor a `# acp:inject` sentinel), **both
approve buttons are disabled** with a tooltip explaining the fix.
Prevents pushing an empty govern() branch that would leave the agent
ungoverned in production.

To unblock: dev adds a `# acp:inject` comment (see Stage 1 above) and
re-submits the onboarding. Other warnings (FRAMEWORK_NOT_DETECTED,
UNKNOWN_FRAMEWORK, NO_EDGES, FALSE_POSITIVE) render in the banner as
informational — they don't block approval.

On CIO approval, backend inserts an `AgentModel` row:
```sql
INSERT INTO agents (
  id, agent_code, name, bu, framework,
  max_iterations, cost_budget, autonomy_tier,
  governance_config_json,     -- full 30+ control config
  status                      -- 'idle' until first heartbeat
) VALUES (...);
```

Agent is now registered and ready to receive heartbeats.

### Stage 3 — Agent Runtime (On client's machine)

After CIO approval, ACP Apply has already pushed a branch
`acp/govern-<agent-code>` to the customer's repo with govern()
injected at every integration point, the full approved governance
config baked into each call, and a pip-installable acp-sdk entry in
`requirements.txt`. The dev just pulls and runs:

```bash
git pull origin acp/govern-len-loa-01
pip install -r requirements.txt        # includes acp-sdk @ git+https://github.com/mahi80/rbi.git#subdirectory=acp-sdk
```

Set environment variables:
```bash
export ACP_DASHBOARD_URL=https://dashboard.yourcompany.com
export ACP_API_KEY=<api_key>
export ACP_AGENT_CODE=LEN-LOA-01             # must match onboarding agent_code
export ACP_AGENT_NAME=lending-loan-processing-disbursement   # optional, uses onboarding name
export ACP_BU=Lending
export ACP_BUDGET=5.0                        # optional, uses onboarding budget
# Plus your own LLM provider keys (ANTHROPIC_API_KEY / OPENAI_API_KEY / Azure / etc.)
```

Run the agent — the injected `govern(..., governance_config={...})`
call wraps it automatically:

```bash
python my_agent.py
```

Air-gapped / private PyPI mirror? Override the SDK install spec at
apply time with `ACP_SDK_INSTALL_SPEC=acp-sdk==0.2.0` (or any pip
spec) — the scanner writes that into `requirements.txt` instead of
the default git URL.

On first invocation, the SDK:
1. Reads env vars + merges them with the baked-in `governance_config`
2. Creates `ACPGuard` with all 30 toggleable + 2 always-on controls
3. Calls `POST /api/agents/register` — idempotent, attaches to the
   pre-created row if agent_code already exists from onboarding
4. Calls `GET /api/agents/{id}/governance-config` to pick up any
   wizard changes since the branch was pushed
5. Spawns background heartbeat thread (every 10s)
6. Wraps every tool call with pre/post checks
7. Emits structured logs with `extra={"event", "acp_control_q", ...}`
   so Splunk/Datadog/Loki can query by Q-number without regex

### Stage 4 — Runtime Governance

Every 10 seconds (heartbeat):
```
POST /api/agents/{id}/heartbeat  →  Redis buffer  →  PostgreSQL (via 30s flush)
                                                  →  WebSocket broadcast  →  Mascot reacts
```

Every tool call (before execution):
```
guard.pre_tool_call(args)
  Q1  Loop Guard       → iterations <= max?
  Q8  Data Security    → scan args for PII
  Q29 Injection        → detect prompt injection
  Q30 Permissions      → tool in allowlist?
  ... 30 controls in priority order (CRITICAL first)
```

Tool executes, then:
```
guard.post_tool_call(cost, tokens, success)
  Q11 Cost             → soft limit 80% / approval 100% / hard block 200%
  Q4  Tracing          → record span to Langfuse
  Q14 Fairness         → track by demographic group
  Q28 Hallucination    → grounding check vs source docs
```

Live dashboard updates:
- `/agents` — status, cost, iterations tick up in real-time
- `/governance-map` — live pipeline stage of each agent
- `/audit` — every tool call logged as ALLOWED / BLOCKED
- `/traces` — full span with tokens + cost breakdown
- `/cost` — BU cost totals
- Mascot (bottom-right) — changes color on alerts/blocks, click navigates to the violating agent

### Smoke test

Run the demo script to verify the full pipeline end-to-end:
```bash
python scripts/demo_agent.py
```

The script registers a mock credit-card-underwriting agent, executes 7 pipeline stages with heartbeats every 3s, and intentionally crosses budget to trigger the mascot. Zero dependencies — pure HTTP.

---

## Live Deployments

| Service | URL |
|---------|-----|
| **ACP Dashboard** | https://dashboard.acpgovernance.com |
| **Grafana** | https://monitor.acpgovernance.com |
| **Langfuse** | https://langfuse.acpgovernance.com |
| **Prometheus** | https://monitor.acpgovernance.com/prometheus/ |
| **Alertmanager** | https://monitor.acpgovernance.com/alertmanager/ |
| **License Server** | https://license.acpgovernance.com |
| **NiveshAI Demo** | https://niveshai.itcdirect.net |

### Infrastructure

| Component | Type | Location |
|-----------|------|----------|
| **PostgreSQL** | Azure Flexible Server (Standard_B1ms, 32GB, auto-backup) | CentralIndia |
| **Redis** | Docker (Redis 7) | CentralIndia VM |
| **Dashboard VM** | Azure Standard_B4ms (4 vCPU, 16GB) | CentralIndia |
| **Monitoring VM** | Azure Standard_B2s (2 vCPU, 4GB) | East US |
| **License Server** | AWS EC2 t2.micro | US East |
| **SSL** | Let's Encrypt (certbot, auto-renew) | All domains |

### Restart after VM auto-shutdown (ops)

`vm-mirofish` auto-shuts down at 9pm IST daily (test-mode cost savings). To bring everything back up:

```bash
# 1. Wake the VM
az vm start -g RG-ACP-DASHBOARD -n vm-mirofish

# 2. SSH in
ssh azureuser@20.219.134.205

# 3. Dashboard (acp-google) auto-restarts via Docker `unless-stopped`.
#    If unhealthy, recreate on the acp-net user-defined network:
docker ps --filter name=acp-google

# 4. Start the loan-agent stack (no restart policy — must start manually)
cd ~/loan-agent/Loan-origination-Agents && docker compose up -d

# 5. Verify
curl -I https://dashboard.acpgovernance.com   # expect 200/307
curl -I https://loan.acpgovernance.com        # expect 200
```

To make the loan stack auto-recover on reboot, add `restart: unless-stopped` to each service in `~/loan-agent/Loan-origination-Agents/docker-compose.yml`.

### Pre-flight deploy check

Before bringing the dashboard up in a **new environment**, run:

```bash
python scripts/deploy_check.py                           # from repo root
# or inside the running dashboard container:
docker cp scripts/deploy_check.py <container>:/tmp/
docker exec -w /app <container> python /tmp/deploy_check.py
```

What it verifies:

| Check | Catches |
|---|---|
| python version ≥ 3.12 | host drift |
| required packages | missing SQLAlchemy / alembic / psycopg2 / docker / redis |
| alembic chain intact | **duplicate revision IDs** (bit us once with `005_placeholder`) and branches |
| PostgreSQL reachable | bad `ACP_DATABASE_URL`, firewall, down DB |
| `alembic_version` populated | schema seeded by `create_all` but never stamped — v9 crash-looped on this |
| Redis reachable | bad `ACP_REDIS_URL`, down container |
| Docker daemon reachable | `docker.sock` missing — blocks `SANDBOX_MODE=docker` |
| Terraform CLI | IaC scanner dependency (WARN if missing) |

Flags: `--strict` (WARN fails exit), `--json` (machine-readable), `--no-db` (skip PG/Redis when credentials aren't available locally).

---

## Deployment Options

### Docker Compose (Recommended)
```bash
cd deploy/one-click && ./setup.sh
```

### Terraform (Azure)
```bash
cd deploy/terraform/azure
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply
```

### Terraform (AWS)
```bash
cd deploy/terraform/aws
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply
```

### Helm (Kubernetes)
```bash
helm install acp infra/helm/acp-dashboard -f infra/helm/values/values-azure.yaml
```

See [Enterprise Installation Guide](docs/enterprise-deployment/01-installation.md) for full details including SSL, SSO/SAML, monitoring, and sizing.

---

## SDK Integration

```bash
pip install acp-sdk
acp-scan /path/to/your/agent -o report.json
acp-apply report.json --bu lending --budget 5.0 --tier TIER_2
```

Auto-detects 9 frameworks and injects `govern()` at the right location:

| Framework | Detected Pattern |
|-----------|-----------------|
| LangGraph | `.compile()`, `create_react_agent`, `create_supervisor` |
| CrewAI | `Crew`, `.kickoff()` |
| Azure AI | `AgentsClient`, `.create_agent()` |
| AWS Bedrock | `strands.Agent`, `.run()` |
| Databricks | `mlflow.sklearn.load_model()`, `.save_model()` |
| MCP | `FastMCP`, `ClientSession`, `.call_tool()` |
| A2A | `A2AClient`, `.send_task()` |
| OpenAI Agents | `agents.Agent` |
| Copilot Studio | Topic JSON definitions |

---

## Project Structure

```
├── acp-sdk/              # Python SDK (37 active controls, scanner, apply)
├── acp-dashboard/        # FastAPI backend + React 19 frontend (32 pages); alembic head 052
├── acp-license-server/   # License generation (RSA-4096 + AES-256-GCM)
├── aegis/                # Agent Q autonomous SOC: orchestrator + 10 specialists, swarm,
│                         #   governance.py, hitl/, persist/, ingest/, response/connectors/,
│                         #   evolve/, dataset/, shadow/, eval/ (CI gate), meta_agent/
├── scripts/verify_acp_integration.py   # Scope D verifier (8 frameworks end to end)
├── clients/niveshai/     # Sample app (LangGraph + Ollama)
├── deploy/
│   ├── one-click/        # Docker Compose + setup.sh
│   ├── terraform/        # Azure + AWS
│   └── monitoring/       # Prometheus + Grafana + Langfuse
├── infra/
│   ├── helm/             # Kubernetes charts
│   ├── docker-compose/   # Full stack config
│   └── air-gapped/       # Offline deployment bundle
└── docs/
    ├── enterprise-deployment/  # Installation, config, SSO, operations
    └── plans/                  # aegis-production-roadmap.md (resume-safe), q37 plan
```

---

## License

**Embedded PRO** (default): 50 agents, 36 active controls, works offline — no key needed.

**Enterprise**: Unlimited agents. Contact msb80@gmail.com.

---

## Roadmap

### Completed
- [x] 36 active controls integrated into SDK runtime (Q1-Q36)
- [x] All 9 framework adapters with scanner auto-detection
- [x] Multi-line function call handling in govern() injection
- [x] Fernet encryption, RBAC middleware, rate limiting
- [x] RBI report with 9 sections (inventory, 77 checklist, vulns, complaints, DLP, performance, controls, incidents)
- [x] Customer complaints API (webhook + manual, RBI Rec 18)
- [x] BU/Process/Agent scoping in report generation
- [x] Embedded PRO license (50 agents, offline)
- [x] One-click deployment (Docker Compose + setup.sh)
- [x] Azure managed PostgreSQL (auto-backup)
- [x] Monitoring stack (Prometheus, Grafana, Langfuse, Alertmanager)
- [x] SSL via certbot (auto-renew)
- [x] Enterprise installation guide (Terraform, Docker, Helm, SSO)
- [x] NiveshAI sample app with Ollama (qwen2.5:1.5b)
- [x] Docker build verified end-to-end
- [x] License E2E tested (generate → validate → heartbeat → revoke)
- [x] Q37 Infrastructure Guard; governance blocks audited; rogue / infra-attack auto-pause; heartbeat 423 stops the agent (Oct 2026)
- [x] AEGIS / Agent Q on `main`: governed SOC brain, HITL via approvals, chains + proposals + receipts persisted, Sentinel/WAF consumers, swarm, live rule feed, dataset export, shadow comparison, vendor connectors with mock tenants (Oct 2026)
- [x] First live-LLM eval of the SOC brain: 20/37 → 32/37 after fixing three live-only bugs; every verdict < 60 s (Oct 2026)

### In Progress
- [ ] Deploy `v60.28` from `main` (alembic → 052, env flags, loanapp SDK pin 0.8.3) — nothing from October is live yet
- [ ] AEGIS 1.2 live smoke against a real WAF tenant / SOAR key → starts the 2-week shadow window (1.5)
- [ ] AEGIS 3.3 fine-tune — waits for prod data (3.2 captures it once `v60.28` runs)
- [ ] Complaints dashboard page (frontend)
- [ ] Helm umbrella chart
- [ ] SDK binary obfuscation (Nuitka + integrity manifest)

### Planned
- [ ] CI/CD pipeline (GitHub Actions)
- [ ] Q28-Q35 dedicated dashboard pages
- [ ] DPIA export to PDF
- [ ] Quarterly comparison in reports
- [ ] Agent memory viewer (Q31)
- [ ] Data flow graph visualization (Q35)
- [ ] Multi-tenant K8s deployment
- [ ] Load testing (k6)

---

## SDK Roadmap

Tracked in detail with full rationale per item in [acp-sdk/README.md#roadmap](acp-sdk/README.md#roadmap).
Status snapshot:

**High priority — closes the adapter test-coverage gap**
- [ ] CrewAI adapter test file (~0.5 day) — last of two adapters with no test gate at CI time
- [ ] A2A adapter test file (~0.5 day) — completes the 9/9 adapter-test matrix

**Medium priority — improves customer experience**
- [ ] Bedrock Gateway interceptor Lambda code (~1 day) — IaC ships the gateway resource but the interceptor body is a stub
- [ ] Reconcile `databricks` ↔ `databricks_mosaic` framework-key naming (~30 min) — scanner emits one, IaC registers the other; breaks Mosaic AI handoff

**Low priority — codebase hygiene**
- [ ] Extract `acp/iac/_hcl.py` shared helpers (~30 min) — ~80 lines of HCL plumbing duplicated across 3 IaC generators

**Gated on external triggers**
- [ ] PyPI upload of `acp-sdk` v0.7.1+ — gated on namespace claim + stable-API decision
- [ ] `mahi80/acp-sdk` public-repo split (~1–2 days) — gated on enterprise-sales motion (a real prospect asking)
- [ ] Real-tenant / real-cloud / real-workspace per-release validation runs (~4 hr + $5–15 each) — gated on audit need + paid-tenant access

---

## Blocked / Deferred

### Waiting on customer-provided agents

Real canary runs for the 8 non-LangGraph frameworks skip gracefully today
and auto-flip to live once a customer registers an agent on that framework
and the corresponding `{FRAMEWORK}_CANARY_TARGET_URL` env var is set.

| Framework | Status | Unblocks when |
|---|---|---|
| CrewAI | skip-only | Customer runs a CrewAI agent, sets `CREWAI_CANARY_TARGET_URL` |
| Copilot | skip-only | Customer runs a Copilot agent, sets `COPILOT_CANARY_TARGET_URL` |
| Databricks (incl. Mosaic AI) | skip-only | Customer runs a Databricks agent, sets `DATABRICKS_CANARY_TARGET_URL` |
| Azure Agent | skip-only | Customer runs an Azure Agent, sets `AZURE_CANARY_TARGET_URL` |
| Bedrock | skip-only | Customer runs a Bedrock agent, sets `BEDROCK_CANARY_TARGET_URL` |
| MCP | skip-only | Customer runs an MCP server, sets `MCP_CANARY_TARGET_URL` |
| A2A | skip-only | Customer runs an A2A agent, sets `A2A_CANARY_TARGET_URL` |
| OpenAI | skip-only | Customer runs an OpenAI agent, sets `OPENAI_CANARY_TARGET_URL` |

No code change needed when an agent arrives — set the env var in
`/root/acp-google.env` on vm-mirofish and restart the `acp-google`
container.

### Deferred infra-dependent work

- **Semantic-embedding policy classification** — the `PolicyLLM` regex path
  in `acp-sdk/acp/controls/policy_llm.py` matches on substrings; intent-level
  matching needs a vector DB. Path forward: enable the `pgvector` extension
  on `acp-postgres-db` (Azure Flexible PG has 32 GB headroom) and add an
  `embedding_classify()` method alongside the current regex. Effort ~1-2
  days once pgvector is live.

---

## Scalability Roadmap

Current setup (PostgreSQL B1ms + single dashboard VM) handles **~1,000 agents**.
Each agent heartbeats every 10s + emits audit/trace events per tool call.

### Option A — Redis write buffer **[IMPLEMENTED on `feat/redis-heartbeat-buffer` branch]**
- Redis container buffers heartbeats (30s flush window)
- Reduces DB writes ~3x per agent
- Enable with `ACP_ENABLE_HEARTBEAT_BUFFER=true`
- **Capacity: ~3,000 agents**

### Option B — TimescaleDB for audit/traces **[TODO]**
- [ ] Install TimescaleDB extension on PostgreSQL
- [ ] Convert `audit_log` and `trace_spans` to hypertables (partition by day)
- [ ] Add retention policy (drop audit > 90 days, traces > 30 days)
- [ ] Upgrade DB SKU to `Standard_D2ds_v5` (+$120/mo, 8 vCPU)
- [ ] Add PostgreSQL read replica for dashboard queries
- **Capacity: ~8,000 agents**
- **Effort: 3 days**

### Option C — Event-driven architecture **[TODO]**
- [ ] Kafka / Azure Event Hubs between agents and dashboard
- [ ] ClickHouse for audit/traces (analytical workload)
- [ ] Cassandra or DynamoDB for heartbeats (write-optimized)
- [ ] PostgreSQL stays for control plane only (agents, approvals, licenses)
- [ ] Horizontal scaling: 3+ dashboard replicas behind load balancer
- [ ] Redis Cluster for session + rate limiting
- **Capacity: 100,000+ agents**
- **Effort: 2 weeks**
- **Cost: +$800/mo**

### Other scalability TODOs
- [ ] Batch-insert syntax for `/api/audit/batch` (single INSERT ... VALUES(...), (...))
- [ ] Connection pooling tuning (currently 20 base + 10 overflow)
- [ ] gRPC between SDK and dashboard (vs HTTP) for lower latency
- [ ] Compress heartbeat payloads (gzip)
- [ ] Move WebSocket to dedicated service (currently same process as API)

---

## Support

Enterprise licenses and deployment: msb80@gmail.com

Built by Mahendra Bhandari | [acpgovernance.com](https://acpgovernance.com)
