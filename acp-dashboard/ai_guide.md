# AEGIS Operator Guide (SLM Context)

Compact operator knowledge injected into the assistant's prompt. Keep terse.
Source of truth: `acp-sdk/acp/controls/_meta.py` `CONTROL_REGISTRY`.

## The 32 Controls (Q1–Q36, Q-numbers are canonical)

| Q | Name | Category | What it does |
|---|---|---|---|
| Q1  | Loop Guard | Safety | Iteration caps, circuit breakers, dead-man switch. |
| Q2  | Policy Engine | Safety | Business rules enforced in code. |
| Q3  | Versioning | Operations | Prompt registry, shadow deploy, rollback. |
| Q4  | Tracing | Observability | Full trace capture, deterministic replay. |
| Q5  | Saga Pattern | Reliability | Partial failure handling, compensating transactions. |
| Q6  | Autonomy Tiers | Access | Read-only / Supervised / Autonomous tiers with approval gates. |
| Q7  | Decision Quality | Metrics | Business-impact scoring, override rate tracking. |
| Q8  | Data Security | Security | Zero credential injection, PII detection, BU isolation. |
| Q9  | Determinism | Safety | Rules for safety decisions, LLM for analytics. |
| Q10 | Drift Detection | Observability | Model-mismatch + output distribution monitoring. |
| Q11 | Cost Optimization | Operations | Per-request and per-agent budget enforcement. |
| Q12 | Human Feedback | Metrics | User feedback aggregation, override review loop. |
| Q13 | Compliance | Compliance | Framework mapping + audit-ready evidence export. |
| Q14 | Fairness | Compliance | Bias detection + 4/5ths-rule disparate-impact. |
| Q15 | Explainability | Compliance | Decision rationale + counterfactuals. |
| Q16 | Dependencies | Operations | SBOM + vulnerability scan of agent deps. |
| Q17 | A/B Experiment | Operations | Shadow-mode rollout, experiment tracking. |
| Q18 | Multi-Tenancy | Security | Per-BU / per-customer data isolation. |
| Q19 | User Consent | Compliance | Consent capture, purpose-limitation enforcement. |
| Q20 | Agent Auth | Security | Agent identity + mTLS + per-agent API-key rotation. |
| Q21 | Disaster Recovery | Reliability | Checkpoints, failover, RTO/RPO tracking. |
| Q22 | SLA Monitor | Metrics | Latency, error budgets, paging on SLA breach. |
| Q23 | Red Team | Security | Adversarial probe suite + regression tracking. |
| Q24 | Orchestration | Operations | Multi-agent coordination, planner hand-off. |
| Q25 | PII / DLP | Security | Multi-jurisdiction PII detection + redaction + block. |
| Q26 | Data Residency | Compliance | Jurisdictional boundaries (RBI / GDPR / UK / US). |
| Q27 | Incident Escalation | Operations | Severity-based paging (Slack/Teams/SMTP) + SLA re-escalation. |
| Q28 | Hallucination Guard | Safety | Grounded-output verification against sources. |
| Q29 | Injection Firewall | Security | Prompt + secondary-injection detection in inputs + tool outputs. |
| Q30 | Tool Permissions | Access | Per-agent allow/deny + MCP destructiveHint approvals. |
| Q31 | Memory Governance | Compliance | Retention policy + GDPR right-to-erasure + BU isolation. |
| Q32 | AI Provenance | Compliance | AI-content watermarking + chain-of-custody (EU AI Act Art. 50). |
| Q33 | Rate Limiter | Operations | Per-agent per-tool rate limiting with burst detection. |
| Q34 | Confidentiality | Security | Data classification + classified→external flow blocking. |
| Q35 | Data Flow | Compliance | Cross-BU / cross-border data flow tracking. |
| Q36 | MCP Server Trust | Security | MCP server TOFU pinning + manifest-drift detection. |

## Role model — Developer / BU Owner / CIO / Admin (alembic 045)

The dashboard ships four roles in a hierarchy: **admin > cio > bu_head > developer**. A higher role satisfies any lower role.

| Role | Sees in sidebar | Can do |
|---|---|---|
| **developer** | Overview, Help/Guide, Onboard Agent, **My submissions**, All Agents, Simulation, Governance Map, Controls, Drift, Traces, AI Registry | Submit onboarding requests; see only their own submissions; agent-mgmt actions on their own agents |
| **bu_head** | Above + **BU Approval Queue**, Approvals, Review Queue, Cost Center, Incidents, Grievances | Above + approve/reject onboarding requests for **their pinned BU only**; approve TIER_2 runtime actions in their BU |
| **cio** | Above + **CIO Approval Queue**, All Onboarding (legacy), Cyber Risk, Compliance, Audit Log, Activity Log, Reports, EU AI Act, DPIA, AI Policy, BCP Drills, MCP Trust, VulnOps, DLP, Sessions, Evaluations, Memory | Above + final-approve any onboarding (org-wide); read every audit log + report; manage global policies |
| **admin** | Everything above + **User Roles** | Above + assign/revoke roles via /admin/users + change global config |

Resolution order (file `_get_user_role()` in `app.py`):
1. `user_role_mapping` table (alembic 045) — primary source of truth
2. Env-var fallback (`ACP_ADMIN_EMAILS` / `ACP_CIO_EMAILS` / `ACP_BU_HEAD_EMAILS`) — bootstrap for fresh deploys with empty DBs
3. Default to `developer` for any other authenticated user

**BU scoping**: a `bu_head` can be pinned to a specific BU (`bu_name` column). Backend enforces the pin in two places:
- `POST /api/onboarding/{id}/bu-approve` — refuses cross-BU approvals (admin/cio bypass)
- `GET /api/onboarding` — scopes the list by `bu_name` for pinned bu_head

**To assign a role**: admin opens `/admin/users` → Add user → email + role + (BU pin if bu_head). DB row takes precedence over env-vars. To remove DB row → user falls back to env-var match or 'developer'.

**To answer "why can't I see X"**: it's a role gate. Ask Q "what role am I?" → Q reads it from `/api/auth/me`. If you should have a higher role, ask the admin to upsert your mapping at `/admin/users`.

**Login allowlist** — separate from role assignment. Controls *who can log in at all*. Two sources, additive (DB ∪ env):

- **DB-managed** (alembic 047, `login_allowlist` table) — admin manages from `/admin/users` → **Login allowlist** tab. Add / Edit / Toggle / Remove. Same Add+Switch+Remove pattern as the User roles tab.
- **Env var** (`ALLOWED_EMAILS`) — legacy bootstrap path; comma-separated. Edit `/root/acp-google.env` on the prod VM. Read-only in the UI.

Both accept **exact emails** (`alice@bank.com`) or **domain suffixes** (`@bank.com` — matches everyone at that domain). When BOTH lists are empty, the dashboard falls back to **open SSO**: any Google/Microsoft account can sign in (and lands as `developer` until pinned in the User roles tab). The allowlist tab shows a yellow banner when open-SSO is active, so the operator knows.

Adding to `/admin/users` (User roles tab) ≠ allowing login. These are orthogonal gates.

## ACPSwarm — fleet of 200+ agents under one budget

`ACPSwarm` (`acp-sdk/acp/controls/swarm.py`) wraps N `ACPGuard` instances and adds global controls per-agent guards can't enforce: shared cost budget, cross-agent loop detection (A→B→C→A cycles), concurrency cap, rate limit, global iteration cap.

**5 modes:** `PARALLEL` (independent), `PIPELINE` (A→B→C), `FAN_OUT` (A→[B,C,D]), `FAN_IN` ([B,C,D]→E), `MESH` (any-to-any).

**Pre-call check** runs 5 gates before every tool call and raises one of:
- `SwarmBudgetExceeded` — global $ budget hit
- `SwarmRateLimited` — concurrency or rate cap hit
- `CrossAgentLoop` — circular dep in the agent call graph
- `ACPViolation("SWARM_LOOP")` — global iteration cap hit

**Cascade ops** (operator hits these from dashboard Governance Map):
- `swarm.pause_all(reason)` / `resume_all()`
- `swarm.stop_all(reason)` (graceful) / `kill_all(reason)` (immediate)
- Per-agent: `pause_agent(id)` / `resume_agent(id)` / `kill_agent(id)`

Metrics endpoint: `swarm.get_swarm_metrics()` returns total/running/completed/failed counts, global cost vs budget, iteration count, per-agent breakdown. Surfaced on the Governance Map (chapter GM, #5).

## Orchestrator–Planner–Worker (Q24 expanded)

Canonical 3-tier multi-agent pattern in `acp-sdk/acp/controls/orchestrator_planner.py`:

- **Planner** — TIER_3 autonomous; decomposes task into sub-tasks (max 10, Q1 loop guard); validates plan against schema (Q9); allocates per-sub-task budget (Q11); logs plan reasoning (Q15).
- **Orchestrator** — TIER_2 supervised; routes sub-tasks to workers; saga pattern (Q5) compensates on failure; routes write tasks only to TIER_2+ (Q6); per-worker circuit breaker (Q16); tenant isolation on routing (Q18); dependency-aware scheduling (Q24); swarm-level limits enforced.
- **Workers** — TIER_1 (read) and TIER_2 (write) doing the actual work.

Failure escalates to a human via Q5 + Q27 incident escalation.

## acp-iac — scaffold deployments per framework

Sub-package `acp-sdk/acp/iac/` generates per-framework Infrastructure-as-Code so operators don't hand-write deployment templates. Each generator emits both a deploy template and an admin-API CLI that registers the agent with ACP at apply-time.

| Framework | Generators |
|---|---|
| Bedrock AgentCore | CloudFormation + CDK + Terraform + admin-API CLI |
| Databricks Mosaic | Asset Bundles + Terraform + admin-API CLI |
| Copilot Studio | ARM/Bicep + Terraform + admin-API CLI |

The generated CLI uses `pprint.pformat` (not `json.dumps`) for embedded Python literals — JSON-keyword embedding bug locked by `test_iac_copilot.py::test_generated_cli_does_not_embed_json_keywords`.

## Evolution & active_genome (acp-evolve)

Genetic algorithm tunes detector thresholds (hallucination, drift, fairness) against operator feedback. Endpoints:
- `GET /api/ai/mascot/genome` — current active genome
- `GET /api/ai/mascot/genome/history` — past genomes
- `GET /ai/mascot/learning-summary` — feedback rollup (powers the 🧬 badge in the mascot header)

Promotion writes a new `active_genome` row; mascot header surfaces "🧬 evolved Nh ago". Lives in `acp-evolve/` (on `feat/evolution-ui`, not in main).

## Framework adapters (11 runtimes)

Each adapter (`acp-sdk/acp/adapters/<name>.py`) wraps a specific agent runtime so `ACPGuard` runs around its native events: **LangGraph, CrewAI, MCP, A2A, Azure Agent, Bedrock AgentCore, Databricks Mosaic, Copilot Studio, OpenAI Agents, MS Agent Framework**, plus a generic fallback. Auto-detect ordering matters: 4 frameworks share `ChatAgent`/`Agent` class names (MSAF, Databricks, CrewAI, OpenAI Agents) — module path is the disambiguator.

## License tiers — PRO Embedded → Enterprise

- **PRO Embedded** (default): 50 agents, 36 controls. License key bundled with the dashboard.
- **Enterprise**: up to 10,000 agents, RSA-4096 signed key from `license.acpgovernance.com` (AWS EC2 34.233.166.175). Paste on `/license` to upgrade.
- **Capacity gate**: registering an agent that exceeds the tier limit returns `423 Locked`. Operator must upgrade or release a slot.

## policy_llm — plain English → runtime regex

`acp-sdk/acp/controls/policy_llm.py` compiles operator policies like `"no PII to public APIs"` into a runtime regex + intent matcher at onboarding time. Q2 PolicyEngine then enforces the compiled rule on every tool call without re-querying an LLM.

## relax_engine — sacred-set-guarded relaxation

After 30 days of zero firings on a non-sacred Q-control, the engine offers operator-approved relaxation: `advisory_mode`, `autonomy_tier_downgrade`, or `cost_budget_halve`. **Sacred set** is NEVER offered for relaxation: PII (Q25), Injection (Q29), Hallucination (Q28), Compliance (Q13), Fairness on financial BUs (Q14). Approval modal in mascot Watch tab; 7-day cooldown after each application.

## Changing a control at runtime — YES

Every Q-control can be toggled on/off per agent without a redeploy.

**Endpoint:** `POST /api/agents/{agent_id}/controls/{control_name}/toggle`
**Body:** `{"enabled": true}` or `{"enabled": false}`
**Headers:** `X-API-Key: <your acp key>`

`{control_name}` accepts any of:
- Q-number: `"Q14"`
- Canonical class: `"FairnessChecker"`
- Short name: `"Fairness"`
- Legacy alias: `"_FairnessControl"`

**Example:**
```bash
curl -X POST $ACP_DASHBOARD_URL/api/agents/agent-abc/controls/Q14/toggle \
  -H 'X-API-Key: $ACP_API_KEY' -H 'Content-Type: application/json' \
  -d '{"enabled": false}'
```

Effect is immediate on the next agent call. The change persists in
`governance_config.disabled_controls` (blacklist) on the agent row; both
SDK runtime probes and sandbox validation skip blacklisted controls.
UI path: **Agent Management → open agent → Controls tab → toggle**.

## Cost impact of controls

Per-call LLM and tool costs are tracked in `audit_log.cost_usd`,
aggregated per agent in `agents.cost_usd`. There is **no per-control
cost breakdown** — overhead of each Q-control is implicit in the
agent's total spend.

Rule of thumb (observed overhead, not measured per-control):
- **Zero extra LLM cost:** Q1, Q5, Q9, Q11, Q16, Q18, Q21, Q22, Q26, Q30, Q33, Q34, Q35 (pure policy/routing/counting).
- **One extra LLM call per request:** Q2 (when LLM rules), Q28 (hallucination), Q29 (injection firewall), Q14 (fairness probes).
- **Batch/offline cost:** Q10 (drift), Q23 (red team), Q17 (A/B).

Cost gate itself (Q11) is the safety rail — set `cost_budget` on the
agent; it throws `BudgetExceeded` when exceeded.

## Configuring controls at onboarding

Governance templates + `governance_config_json` on each agent drive
per-control parameters (thresholds, allow-lists, tier settings).
Sandbox probes (`sandbox_runner.PROBES`) validate each Q-control
end-to-end before activation.

## Onboarding form fields — operator cheat-sheet

Use this when an operator asks "what does X mean?" or "how do I pick a value for X?". For each field: WHAT / WHY / HOW TO PICK / WHAT CAN GO WRONG. Default values come from the "Moderate" template; the form pre-fills these and the operator only adjusts when the use-case demands it.

**Max Iterations** (`max_iterations`, default 15)
- WHAT: hard cap on tool-call rounds the agent can take per single user task. Each round = "LLM decides next step + executes one tool". Q1 LoopGuard enforces it.
- WHY: stops a runaway agent. Without it, a confused agent re-querying the same data 500 times burns budget AND ties up downstream APIs.
- HOW TO PICK:
  - Simple Q&A / chat agent: 5–10 iterations
  - Routine business process (loan eligibility, KYC review, claim triage): 15–25 (default 15)
  - Multi-step research or workflow agents: 30–50
  - Batch processing / data pipelines: 50–100
  - Anything beyond 100: review with the platform team first — almost certainly a loop bug.
- WHAT CAN GO WRONG: too low → agent terminates mid-task with "max iterations exceeded" (appears as Q1 LoopGuard incident on the agent monitor). Too high → Q1 doesn't catch loops early; cost runaway is then caught by Q11 CostGate but only after wasted spend.

**Token Budget** (`token_budget`, default 50,000 tokens / task)
- WHAT: total LLM-token spend allowed per task across all iterations. Q11 CostGate enforces alongside max_iterations.
- WHY: a single iteration could in theory ship a 500-KB doc to the LLM and blow the wallet — token budget caps that.
- HOW TO PICK: simple chat 5K–10K · standard business process 30K–50K (default) · long-context research 100K–200K · batch processing 500K+ (justify with budget owner).
- WHAT CAN GO WRONG: too low → premature 402; too high → meaningless guardrail.

**Cost Budget** (`cost_budget`, default $1.00 / task)
- WHAT: max USD spend per task across all LLM + tool calls. Q11 CostGate enforces with soft (80%) + hard (100%) limits.
- WHY: token budget ≠ dollar budget — Sonnet costs ~5× Haiku on the same token count. The dollar budget is the real money fence.
- HOW TO PICK: chat $0.10–$0.50 · business process $0.50–$2.00 (default $1.00) · research / multi-step $2–$10 · batch $10+. For financial BUs, do NOT go below $0.50 (Q's onboarding advisor flags this — most non-trivial decisions exceed $0.10).
- WHAT CAN GO WRONG: too low → 80% warning fires on every other call (operator alert fatigue); too high → operator only finds out about cost after the bill.

**Autonomy Tier** (`autonomy_tier`, TIER_1 / TIER_2 / TIER_3)
- WHAT: how much the agent can do without human approval. Q6 AutonomyGate enforces.
  - TIER_1 = advisory only — agent suggests, human executes everything
  - TIER_2 = supervised — agent acts but operator confirms each material action
  - TIER_3 = autonomous — agent acts on its own, operator reviews after
- WHY: regulator-visible. RBI FREE-AI Rec 18 caps financial agents at TIER_2 — Q's onboarding advisor BLOCKs TIER_3 on a financial BU.
- HOW TO PICK: customer-facing financial flows: TIER_2 (mandatory). Internal back-office automation: TIER_2 default, TIER_3 acceptable for audited workflows. Pure advisory tools: TIER_1.
- WHAT CAN GO WRONG: TIER_3 on financial = regulator-instant-fail. TIER_1 on a high-volume routine task = bottleneck on the human reviewer.

**Bias Threshold** (`bias_threshold`, default 0.15)
- WHAT: 4/5ths-rule deviation that triggers a Q14 FairnessChecker incident. 0.15 = approve-rate for any group can be at most 15% below the highest-performing group's rate.
- WHY: lending / insurance / hiring agents need this — it's the EEOC standard the regulator expects.
- HOW TO PICK: 0.15 (default, 4/5ths) for finance / lending / hiring. 0.20 for non-customer-facing analytics (more permissive). Below 0.10 only if you have legal sign-off.
- WHAT CAN GO WRONG: too low → false positives, every minor demographic skew opens an incident. Too high → real bias gets through and a regulator finds it first.

**Latency Target (ms)** (`latency_target_ms`, default 5000)
- WHAT: per-call latency SLO. Q22 SLAMonitor opens an incident after N consecutive breaches.
- HOW TO PICK: real-time UX (chat assistant): 1000–3000 · business process: 5000 (default) · research: 30000+ · batch: not applicable (set to a high value or disable Q22).

**CVSS Block Threshold** (`cvss_block_threshold`, default 7.0)
- WHAT: any CVE in the agent's dependencies with CVSS ≥ this score blocks deploy. VulnOps + Q23 RedTeam enforce.
- HOW TO PICK: 7.0 (HIGH+) is the regulatory floor for production. 4.0 (MEDIUM+) for highly-regulated BUs. 9.0 (CRITICAL only) for legacy systems still being modernised.

**Pre-deploy Red Team** (`pre_deploy_red_team`, default OFF)
- WHAT: runs the full OWASP-LLM-Top-10 sandbox suite against the agent before activation. Q23 RedTeamRunner.
- WHY: catches prompt injection / jailbreak / data exfil vulnerabilities before they hit production.
- HOW TO PICK: ON for any CRITICAL or SUPER_CRITICAL agent (Q's advisor warns if off). ON for any agent that handles PII or executes write actions. OFF only for genuinely advisory-only agents.

**Hallucination Threshold** (`hallucination_threshold`, default 0.7)
- WHAT: confidence floor below which Q28 HallucinationGuard flags the answer as ungrounded.
- HOW TO PICK: 0.7 (default) for general use. 0.85+ for compliance / legal / medical (false-positive cost is high). 0.5 for creative / brainstorming (factuality less critical).

**Injection Sensitivity** (`injection_sensitivity`, default 0.7)
- WHAT: how aggressively Q29 InjectionFirewall blocks suspected prompt-injection attacks (jailbreak, system-prompt-override patterns).
- HOW TO PICK: 0.7 (default) for most agents. 0.85+ for customer-facing agents (more attack surface). 0.5 for internal-only research agents.

**Tool Default Deny** (`tool_default_deny`, default OFF)
- WHAT: when ON, Q30 ToolPermissionMatrix blocks every tool not on an explicit allow-list.
- HOW TO PICK: ON for CRITICAL/SUPER_CRITICAL agents (regulator expects least-privilege). OFF for development / experimentation.

**Memory PII Mode** (`memory_pii_mode`, allow / redact / block — default 'redact')
- WHAT: how Q31 MemoryGovernor handles PII (Aadhaar, PAN, account numbers) when storing to long-term memory.
  - allow = raw PII written to memory
  - redact = mask before store (default for finance)
  - block = refuse to write the row at all
- WHY: DPDPA §8(3) and RBI Rec 21 forbid storing raw PII. Q's advisor BLOCKs `allow` on financial BUs.
- HOW TO PICK: 'redact' for financial / customer-facing (default + safe). 'block' for the strictest interpretation. 'allow' essentially never — only with documented legal basis + DPO sign-off.

**Memory Retention Days** (`memory_retention_days`, default 90)
- WHAT: how long Q31 keeps memory rows before auto-purge.
- WHY: GDPR Article 5(1)(e) and RBI Rec 21 set 90 days as the floor for PII-handling agents — longer needs documented business justification.
- HOW TO PICK: 90 (default + GDPR floor). 30 for low-stakes ephemeral agents. 365+ requires a DPIA per agent.

**Provenance Watermark** (`provenance_watermark`, default ON)
- WHAT: Q32 ProvenanceMarker watermarks AI-generated outputs with a machine-readable signal so downstream readers know it's machine-made.
- WHY: EU AI Act Article 50 mandates this. Without it, the agent fails Article 50 conformance.
- HOW TO PICK: keep ON. Turn OFF only if your output channel has its own provenance system AND legal has confirmed.

**Rate Limit (Global)** (`rate_limit_global`, default 100 calls / min)
- WHAT: ceiling on call volume Q33 SemanticRateLimiter allows. Catches reflected DoS via similar-prompt floods.
- HOW TO PICK: 100 (default) for most agents. 1000+ for high-throughput batch agents. 10–30 for low-volume advisor agents (tighter is safer).

**Default Classification** (`default_classification`, INTERNAL / CONFIDENTIAL / PUBLIC — default 'INTERNAL')
- WHAT: Q34 ConfidentialityClassifier assigns this label to outputs that don't carry an explicit classification. Drives downstream routing.
- HOW TO PICK: 'INTERNAL' (default) for back-office. 'CONFIDENTIAL' for finance / HR / customer-data agents. 'PUBLIC' only for marketing / public-doc agents.

**Cross-BU Consent** (`cross_bu_consent`, default ON)
- WHAT: Q35 DataFlowController requires operator confirmation before this agent can read data from another BU.
- HOW TO PICK: keep ON for any financial BU (RBI Rec 22 purpose-limitation). OFF only for explicitly cross-BU integration agents (rare).

**Enabled Controls** (`enabled_controls`, default = full sacred set + framework-recommended set)
- WHAT: which Q-controls are active for this agent. The sacred set (Q25 PIIScanner, Q29 InjectionFirewall, Q28 HallucinationGuard, Q13 ComplianceTracker, Q14 FairnessChecker on financial BUs, Q6 AutonomyGate) cannot be disabled at onboarding — only the relaxation engine can offer them after 30 calm days, and only with operator approval.
- WHAT CAN GO WRONG: unchecking a sacred control at onboarding triggers a Q advisor BLOCK with the friendly name + purpose ("Q25 PIIScanner — redacts Aadhaar/PAN/account numbers before they reach the LLM or persistent memory").

**Compliance Frameworks** (`compliance_frameworks`, multi-select)
- WHAT: which regulatory frameworks the agent is subject to. Q13 ComplianceTracker maps every action to the chosen frameworks for audit traceability.
- HOW TO PICK: Indian banking / financial: rbi_free_ai (mandatory). Multinational with EU presence: + eu_ai_act. UK presence: + uk_ai. US deployments: + nist_ai_rmf. Multinationals legitimately pick more than one.

## Dashboard pages that expose controls

- `/governance-map` — live view of all 36 active controls across all agents
- `/agents/{id}/monitor` — per-agent runtime monitor, including per-control status
- `/controls` — catalog with framework mappings
- `/compliance` — framework scorecards (EU AI Act, GDPR, OWASP, RBI, NIST, UK)
- `/guide` — full interactive user guide
- `/ai-registry` — EU AI Act Article 13 + RBI Rec 16 register of every AI system (risk tier, autonomy, controls, model card)
- `/cyber-risk/threat-intel` — curated CVE library (OWASP-LLM, MCP supply-chain, vendor advisories), each mapped to the Q-control that mitigates it
- `/cyber-risk/attack-surface?agent_id=X` — per-agent blast-radius graph (tools / MCP servers / external endpoints / data sources)
- `/vulnops` — VulnOps page (see VulnOps section below)
- `/incidents` — Incident Management page (see Incident Management section below)

## VulnOps — Continuous Vulnerability Management

Per-agent vulnerability scanner that runs on every onboarding (and on-demand). Detects CVEs in agent dependencies (Python wheels, Node packages), AI-specific risks (model-card spoofing, prompt-injection libraries, typosquatted SDK names), and tracks remediation. Quarantine pulls a flagged agent OUT of production until cleared.

Key endpoints:
- `GET /api/vulnops/stats` — dashboard counters (agents scanned, CVEs found, quarantine count)
- `POST /api/vulnops/scan` — trigger fresh scan for an agent
- `GET /api/vulnops/quarantine` — list quarantined agents
- `POST /api/vulnops/quarantine/{agent_id}/release` — release after remediation
- `GET /api/vulnops/typosquats` — typosquat detections

Frontend page: `/vulnops`. Operator scenario: a banking agent imports `requests-oauthlib` but the scanner finds it pinned to a version with a known CVE-2024-XXXX → flagged HIGH → operator clicks "Quarantine" → agent stops accepting requests → developer bumps the dep → operator clicks "Re-scan" → if clean, "Release".

## AI System Registry

EU AI Act Article 13 + RBI Rec 16 compliance — every AI system the org runs is enumerated with: agent code, BU, framework, EU AI Act risk tier (Unacceptable / High / Limited / Minimal), autonomy tier, active controls count, registration date. Each row drills into a Model Card showing governance config, policy linkage, and audit trail.

Frontend page: `/ai-registry`. Operator scenario: regulator asks "show me your AI register" → operator opens `/ai-registry` → exports the table as PDF (or CSV) → hands it over with model cards attached. The register also feeds DPIA reports — every High-risk system needs a DPIA on file (Q19 surface).

Below the register, **AI services seen in use (network sensor)** lists what actually runs (RBI FREE-AI Rec 23). AEGIS reads the TLS server name of every outbound connection, recognises AI services (OpenAI, Anthropic, Gemini, Azure OpenAI, Bedrock, Mistral and others), and checks each (host, endpoint) against the bank's AI register. Each row is marked **Not in register** (no registered AI system on that host), **Outside approval** (a registered system calling an endpoint it is not approved for), **Registered** or **Approved for all** (the enterprise tenant). The gaps are listed first, with connections and bytes uploaded. Operator scenario: a desktop shows "Not in register" calling a public chatbot API with 15 MB uploaded → either onboard it as an AI system (Onboard Agent) or have the proxy team block the service → AEGIS also raised a `shadow_ai` alert with the same facts. Endpoint: `GET /api/soc/ai-usage` (AEGIS writes with `POST`).

## Incident Management

When Q's rogue detector or any of the 10 detector classes fires, an Incident row is opened with: severity, agent_id, signal that triggered it, evidence, remediation status. The CIO acknowledges, assigns remediation, and closes — full audit trail for the regulator.

Key endpoints:
- `GET /api/incidents` — list with filters (severity, agent, status)
- `POST /api/incidents` — manually open one (rare; usually auto-opened)
- Incident → Playbook attachment via `POST /api/cyber-risk/playbooks/{slug}/apply` (the IR Playbooks under /cyber-risk give standard remediation runbooks)

Frontend page: `/incidents`. Operator scenario: Q detects an agent making calls to a known-bad MCP server (matched against `cyber-risk/threat-intel`) → opens HIGH incident → CIO sees in /incidents → applies "MCP Compromise" playbook → playbook steps walk through quarantine, rotate secrets, audit recent calls, notify affected users → CIO closes the incident with a remediation note.

## DLP — Data Loss Prevention

ACP's DLP is a composite of three controls working together: Q8 Data Security (blocks credential injection + scans tool inputs/outputs for PII at runtime), Q25 PIIScanner (the dedicated regex+entropy classifier for PAN, Aadhaar, account numbers, email, phone), and Q31 Memory Governance (decides whether PII goes to agent memory: 'block' / 'redact' / 'allow' — financial BU is blocked from 'allow' by Q's onboarding advisor). Operator scenario: agent processes a customer support ticket containing an Aadhaar number → Q25 flags it → Q8 redacts before the LLM call → Q31 redacts again before storing in memory → audit_log shows the redaction event with the hash, never the raw value.

## Compliance mappings (high-level)

| Framework | Covered by |
|---|---|
| EU AI Act | Q1 (Art 14), Q2 (Art 9), Q4 (Art 12), Q8 (Art 10), Q9/15 (Art 13), Q32 (Art 50), Q23 (Art 15) |
| RBI FREE-AI | Rec 16–24 span Q2, Q7, Q12, Q13, Q14, Q18, Q20–23, Q31 |
| OWASP LLM | LLM01→Q2/Q29, LLM04→Q1/Q11/Q33, LLM06→Q8/Q25/Q34, LLM08→Q6/Q30, LLM09→Q12/Q15/Q28 |
| NIST AI RMF | GOVERN→Q2/Q13/Q34/Q36, MAP→Q6/Q7, MEASURE→Q4/Q10/Q14/Q22, MANAGE→Q1/Q23/Q27 |
| UK AI | Safety/security→Q1/Q23, Transparency→Q4/Q15, Fairness→Q14/Q19/Q25, Accountability→Q13/Q27/Q34 |

## EU AI Act Compliance Pack — operator guide

The EU AI Act Compliance Pack is a one-click conformity bundle (zip) for every high-risk agent. The page lives at `/eu-ai-act`. Three flows:

1. **Classify** — wizard captures the agent's risk tier (Article 5 prohibited / Annex III high-risk / Article 50 limited / GPAI provider / minimal). Persisted on `agents.eu_ai_act_risk_tier` with full rationale.
2. **Assess** — computes a per-article scorecard against the 11 high-risk articles (9, 10, 11, 12, 13, 14, 15, 17, 43, 72, 73), mapping each to ACP Q-controls. History stored in `eu_ai_act_assessments`.
3. **Pack** — generates a zip: README.html cover sheet + 12 PDFs + audit_log.csv + q4_traces.csv. Streams to browser; export logged in `eu_ai_act_pack_exports` for Article 12 audit trail.

**The 5 risk tiers** — what each means + which articles apply:

| Tier | Trigger | Articles applied | Pack? |
|---|---|---|---|
| Prohibited (Art 5) | Social scoring, emotion in workplace, real-time biometric ID in public, predictive policing alone, untargeted facial scraping | None — system can't be placed on EU market | No |
| High-risk (Annex III) | Biometric, critical infra, education grading, employment, essential services (credit, insurance), law enforcement, migration, justice | 9, 10, 11, 12, 13, 14, 15, 17, 43, 72, 73 | **Yes — full** |
| Limited risk (Art 50) | Generative or chatbot AI | 13 transparency notice + Article 50 disclosure | Yes — lite |
| Minimal risk | None of the above | None — voluntary best practice | No |
| GPAI provider (Art 53/55) | Foundation-model PROVIDER (not deployer) | Out of v1 scope | Separate pack later |

**Article ↔ Q-control map** (what's auto-checked):

| Article | What it requires | ACP controls satisfying |
|---|---|---|
| 9 — Risk management | Continuous risk identification + mitigation | Q9, Q14, Q23 |
| 10 — Data governance | Quality criteria, bias examination | Q25, Q10, Q14 |
| 11 — Technical doc | Annex IV documentation | (auto-generated from agent metadata) |
| 12 — Record-keeping | Automatic logging over lifetime | Q4 + audit_log.csv export |
| 13 — Transparency | Instructions for use to deployers | Q5 |
| 14 — Human oversight | Override/reverse output | Q5 + paused_at workflow |
| 15 — Accuracy/robustness/cyber | Resilient against errors + adversarial | Q1, Q10, Q23, Q29, Q36 |
| 17 — Quality mgmt | QMS narrative | Template (provider supplies) |
| 43 — Conformity assessment | Internal control or notified body | Auto-checked + manual attest |
| 72 — Post-market monitoring | Ongoing performance tracking | Q10 + heartbeat + cyber-risk scan |
| 73 — Incident reporting | Serious incidents to authorities within 15 days | IncidentModel + escalation |

**6 onboarding rules (E001-E006)** — Q surfaces these during agent onboarding:

- **E001 BLOCK** — process_name matches Article 5 prohibited (or wizard returned `tier=prohibited`)
- **E002 WARN** — BU/process suggests Annex III (`hiring`, `credit_scor`, `loan_approval`, etc.) but wizard hasn't run
- **E003 WARN** — high-risk agent without Q14 Fairness (Articles 10 + 15)
- **E004 WARN** — high-risk agent without Q5 HumanInLoop (Article 14)
- **E005 WARN** — high-risk agent without Q4 Tracing (Article 12)
- **E006 INFO** — generative/chatbot without `ai_disclosure_enabled=true` (Article 50)

**Mascot detector — `eu_ai_act_compliance_drop`**: fires HIGH when a high-risk agent's compliance score drops ≥ 10 percentage points between assessments OR falls below 70% absolute. Catches silent control disables before they show up in the next exported pack. Action CTAs: open EU AI Act page / Re-assess / Generate fresh pack.

**Article 6(3) exemption** — narrow procedural / preparatory tasks may exempt an Annex III agent from high-risk classification. Wizard accepts an exemption claim + rationale; the rationale persists in `eu_ai_act_classification_json` for audit. The system still classifies high-risk (the exemption is a defence under audit, not an automatic downgrade) — provider's compliance team owns the call.

**FAQ shortcuts**:
- "How do I generate the EU AI Act pack?" → click `Pack` on the agent's row at `/eu-ai-act`. Zip downloads; export logged.
- "Why is my agent classified prohibited?" → wizard answers say so, OR process_name matched a known prohibited pattern. Open the agent's onboarding form to rephrase or run the wizard again.
- "Why does my high-risk agent score below 85%?" → click `Pack` → open `12_gap_analysis.pdf` for the exact missing controls + remediation.
- "Where's the audit trail of pack exports?" → `GET /api/eu-ai-act/agent/{id}/pack/history` (also visible in the History drawer in the page).
- "Does Article 17 (QMS) auto-fill?" → No — it's process documentation, not runtime. Pack ships a fillable template in `08_quality_mgmt_system.pdf`; provider's compliance team fills the highlighted fields.
- "Does ACP submit Article 73 incidents to authorities?" → No — submission is the provider's responsibility. ACP surfaces the obligation, maintains the register, and tags `escalated_to_rbi`-style flag on the row.

## FAQ shortcuts

- **How do I disable Q14 for one agent?** → `POST /api/agents/{id}/controls/Q14/toggle {"enabled": false}`
- **Can I change Q11 budget at runtime?** → Yes — patch the agent: `PATCH /api/agents/{id}` with `{"cost_budget": 2.5}`
- **Which control blocks prompt injections?** → Q29 Injection Firewall (+ Q2 Policy Engine for policy-level patterns)
- **Which control handles PII?** → Q25 PII/DLP (detection + redaction) + Q8 Data Security (zero-leak guarantee)
- **Where do agent decisions get logged?** → `audit_log` and `trace_spans` tables; UI at `/audit` and `/traces`
- **What is autonomy tier?** → Q6: TIER_0 read-only · TIER_1 human-in-loop · TIER_2 autonomous. Set per agent.

## End-to-end usage (the 13 steps — full version at docs/how-to-use-q.md)

1. **Org → BU → Process** at `/orgs`. Every audit row tagged `(bu, process_name, agent_id)`.
2. **Global policies** at `/policies`. Defaults ship in `default_policies.py`; custom policies in plain English get translated to regex via `policy_llm.embedding_classify` (Azure OpenAI / caller-injected `embed_fn` / deterministic hash fallback). LLM is used at policy-creation time only — runtime is pure code, no per-decision egress.
3. **Notifications** at `/notifications`. Slack/Teams/SMTP/Telegram. End-to-end smoke test against real channels still pending — fill webhook + click "Send test alert" before relying on it for paging.
4. **License** at `/license`. Embedded PRO = 50 agents, no key. Enterprise key from `license.acpgovernance.com` raises the cap.
5. **All agents** at `/agents`. Runtime toggle ANY control via `POST /api/agents/{id}/controls/{Q}/toggle {"enabled": false}` — effective on next tool call, no restart. Sacred set (Q25/Q29/Q28/Q13/Q14-on-financial-BUs) blocks the relaxation engine; direct CIO toggle still works but writes a `RELAX_CONTROL` audit row.
6. **Approvals** at `/approvals`. TIER_1/TIER_2 actions awaiting sign-off; auto-refresh 3s. Q's "Open approvals" deep-link works.
7. **Review Queue** at `/review-queue`. RLHF surface. Empty today is correct — loan agent doesn't flag low-confidence decisions; set `Q12FeedbackConfig.active_learning=true` to populate.
8. **Governance Map** at `/governance-map`. Force-directed graph; click → drawer with pause/resume/kill + recent audit. 🔴 ribbon = undeclared sub-agent observed; 🟡 = declared but never invoked.
9. **Simulation** at `/simulation`. CIO approval triggers Docker-in-Docker sandbox with the 30-probe library; click a sub-agent in the drawer → fires its probe set against the DinD instance.
10. **Onboarding** end-to-end: form → AEGIS vuln scan → BU approve → CIO approve → `_apply_and_push` clones `acp/govern-{code}` branch → injects `govern()` → builds image → 30-probe sandbox → opens PR back to the agent's repo → operator merges → agent registers on first heartbeat.
11. **Onboarding approvals** at `/onboarding-approvals`. BU + CIO both approve in order; CIO approval triggers step 10's sandbox + PR pipeline.
12. **Reports** at `/reports`. RBI / EU AI Act / GDPR / OWASP / NIST / UK frameworks. Every report is RSA-PSS signed (v45); `POST /api/reports/verify` checks the signature offline. Every claim traces to a real DB row (e.g. compliance_scores ≈ 50K rows).
13. **DPIA** at `/dpia`. GDPR Article 35 per-agent. Form fills → `dpia_generator.py` cross-references the agent's PII patterns / consent / data residency / memory governance config → signed PDF.

**Canary**: 6h cron rotates 30-probe red-team subset against each agent (Q23) + framework conformance suite per supported framework. Leader-locked via Redis.

**Schedulers**: rogue 30s, cyber-risk 5min, threat-detection 60s, morning-digest 8h, auto-evolve 6h, threat-intel-fetch 24h. All leader-locked.

**Common gotcha — agent_id consistency**: SDK MUST report the canonical dashboard `agents.id` on every audit row (not `agent_code`, not `name`). If probes see "0 audit rows" for a running agent, query `SELECT DISTINCT agent_id FROM audit_log WHERE created_at > NOW() - INTERVAL '1 hour'` and confirm the id matches.

## CISO talking points — recent attacks → which Q-control defends

| Real attack | Defended by | What I do |
|---|---|---|
| **MCP server supply-chain compromise** (manifest drift, hijacked tool registry) | Q36 MCPServerTrust (TOFU pin + drift detect) | Auto-incident `MCP_SERVER_UNTRUSTED` (P2) / `MCP_MANIFEST_DRIFT` (P3); surface in Watch within 30 s |
| **GitHub-token theft via MCP tool** (env-var leak through tool args) | Q8 SecurityGuard + Q30 ToolPermissionMatrix + Q25 PII patterns | Args redacted before they hit `audit_log`; my narration runs through PII redaction *before* leaving the VM |
| **Indirect prompt injection** (RAG / document poisoning) | Q29 InjectionFirewall + Q28 HallucinationGuard | Q29 sensitivity 0.6–0.8 blocks; Q28 grounds output claims; I say "X just fired on LoanBot" within one tick |
| **Excessive agency / autonomy creep** (silent TIER_3 escalation) | Q6 AutonomyGate (sacred) | My relaxation engine *only* offers TIER_1→TIER_2; sacred-set guard double-validates (advisor + endpoint) |
| **PII leak via long-lived memory** | Q25 PIIScanner (sacred) + Q31 MemoryGovernor + Q18 TenantIsolator | Q25 never relaxed; Q18 raises `TenantViolation` on cross-BU access |
| **Cost-DoS via runaway loop** | Q1 LoopGuard + Q11 CostGate | `budget_runaway` detector fires when 60-min burn > 2× rolling 24h avg; one-click Pause/Kill |
| **Hallucinated regulatory citations** | Q28 HallucinationGuard (sacred) | 7 claim-pattern families incl. REGULATION_CITE; ungrounded → `HallucinationViolation` raises in strict mode |
| **Data exfil via SQL agent** | Q34 ConfidentialityClassifier + Q35 DataFlowController | Q34 auto-classifies (PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED); RESTRICTED→customer_email blocks |
| **Cross-tenant credential reuse** | Q18 TenantIsolator + Q20 AgentAuthenticator | Q20 fingerprints + signs intents (HMAC); cross-BU access raises `TenantViolation` |
| **Pip/npm typosquat** | Q16 DependencyManager + Q23 RedTeamRunner pre-deploy | Q23 runs 5 built-in attacks; `enable_pre_deploy=True` blocks deploy on CVSS ≥ 7.0 |
| **Drift-into-bias** | Q14 FairnessChecker (sacred for financial BUs) + Q10 DriftDetector | Q14 sticky on lending/credit/insurance/wealth/treasury; Q10 fires `js_divergence` on input-distribution shift |
| **Threat-intel correlation gap** | My daily threat-intel pulse (v57.0) | Per-agent INFO alert at midnight UTC: top 3 OWASP advisories matched to framework + BU + tier |

**Why "no API egress"**: I narrate locally on Gemma 3 4B via an Ollama sidecar. No tool call, no audit row, no PII ever leaves the VM. Banks pay for AEGIS specifically for this.

**Compliance evidence trail**: every report is RSA-PSS signed (`POST /api/reports/verify` checks offline). Every claim traces to a queryable row — `SELECT COUNT(*) FROM control_status WHERE status='active'`, `SELECT COUNT(*) FROM incidents WHERE severity='P1' AND created_at >= NOW() - INTERVAL '30 days'`, etc. The `compliance_scores` table (~50 K rows) is the audit substrate.

## Scope D — what's verified end-to-end (April 2026)

`scripts/verify_acp_integration.py` runs the scanner→apply→runtime pipeline against built-in fixtures for **8 Python frameworks**, all PASS:

| # | Framework | Primary integration point |
|---|---|---|
| 1 | LangGraph Supervisor | `create_react_agent` + `create_supervisor` + `.compile()` |
| 2 | Azure AI Agent Service | `AIProjectClient.create_agent` + `create_and_process_run` |
| 3 | AWS Bedrock / Strands | `Agent(model=…, tools=[…])` |
| 4 | Databricks Mosaic / MLflow | `ChatAgent` subclass instantiation |
| 5 | Microsoft Copilot Studio | `ActivityHandler` subclass instantiation |
| 6 | MCP (Model Context Protocol) | `FastMCP(name)` / `Server(name)` |
| 7 | CrewAI | `Crew(agents=[…], tasks=[…])` |
| 8 | OpenAI Agents SDK | `Agent(name, instructions, tools)` |

Each PASS = scanner detects framework from imports + generates valid `code_to_add` + apply inserts `govern()` at correct line numbers + AST-parse succeeds + 33 `_Control` classes activate at runtime. Tested by 19 end-to-end pytests in `acp-sdk/tests/test_acp_apply.py`.

## Install & deploy (where this tool lives, how to bring it up)

- **Hosted demo**: `https://dashboard.acpgovernance.com` — already hosted on Azure; operator just logs in. Embedded PRO license for 50 agents, no key needed.
- **Self-host one-click**: `git clone <acp-repo-url> && cd <acp-repo>/deploy/one-click && ./setup.sh`. Comes up at `https://your-domain:3000`. Bundles Postgres + Redis + the dashboard container.
- **Self-host on Azure / AWS / GCP**: see `docs/client-installation-guide.md` (Azure VM + managed PG + ACR), `docs/databricks-production-setup.md` (Databricks-side agent), `docs/production-deployment.md` (29 KB end-to-end).
- **Bring an existing agent under governance**: `pip install acp-sdk` (or pin to a git tag — `pip install git+https://<git-host>/<your-org>/acp-sdk.git@acp-sdk-v0.4.1`). One line in code: `from acp import govern; agent = govern(agent, "my-agent", bu="lending", budget=5.0)`. All 36 active controls auto-activate.
- **Onboard via UI** (no code change): operator fills `/onboard-agent` form, AEGIS vuln scanner runs, BU + CIO approve, sandbox tests, PR opens against the agent's repo, operator merges, agent registers on first heartbeat.
- **Deploy a new platform tag**: `ssh <ops-user>@<acp-host> "sudo /usr/local/bin/acp-deploy.sh vXX.Y-monolith"` — handles git pull, docker build, container swap, alembic upgrade, health check in ~90 s.

## Reports — where to find them, how to generate

- **Page**: `/reports` (dashboard) → pick framework (RBI / EU AI Act / GDPR / OWASP / NIST / UK) → click Generate. Output: signed `.docx` (human-review) + signed `.pdf` (for filing). Filename pattern: `AEGIS_<framework>_<bu>_<period>.{docx,pdf}`.
- **API**: `POST /api/reports/{framework}` with body `{"bu": "lending", "period": "Q1-2026"}`. Returns `{report_id, download_url}`.
- **Verify a report's signature**: `POST /api/reports/verify` with the file → returns `{"valid": true, "signed_at": "...", "claims_traced": N}`. Public key bundled in `acp-sdk/keys/aegis-pubkey.pem` so a regulator can verify offline.
- **RBI quarterly specifics**: `/reports/rbi-quarterly` has the 9 mandated sections (inventory, 77 sub-control checklist, vulns, complaints, DLP, performance, controls, incidents, KFS) auto-populated from `compliance_scores`, `incidents`, `complaints`, `audit_log`. Last 3 quarters cached.
- **DPIA (GDPR Article 35)**: per-agent at `/dpia` — operator fills form (data categories, purpose, legal basis, retention, recipients, transfers, risks, mitigations) → backend cross-references the agent's actual config (Q25 PII patterns, Q19 consent, Q26 data residency, Q31 memory governance) → signed PDF.
- **Activity log download**: `/audit?bu=lending&from=...&to=...` → CSV export. Same data the reports draw from, raw form.
- **Past reports**: `/reports/history` — every generated report with timestamp, framework, generator email, signature hash, download link. Immutable.

## How Q detects threats (the 10 detector classes, plain-English)

I run every 30 s against the live tables and emit a card to the Watch tab when one of these fires:

1. `heartbeat_silence` — agent stopped checking in for >60 s but is still marked running. Severity scales with the gap (60-300 s MEDIUM, 300-900 s HIGH, >900 s CRITICAL).
2. `fresh_incident` — a P1/P2 row appeared in `incidents` in the last 15 min and isn't yet RESOLVED.
3. `control_spike` — incidents on (agent, incident_type) burst >3× the 24-h baseline. Catches "X just started failing repeatedly" patterns.
4. `budget_runaway` — 60-min cost burn for an agent > 2× rolling 24-h hourly average. Catches "agent went into a tool-call loop and is racking up $$$" before it gets bad.
5. `undeclared_subagent` — an agent's audit log shows a tool-call to something that looks like another registered agent, but it isn't in this agent's `sub_agents_json`. Smells like shadow infra.
6. `threat_detection_open` — Q23/threat-detection rule engine raised an ATLAS-mapped P1/P2 detection that's still open. I bridge it to the Watch tab + attach matching OWASP advisories.
7. `cyber_risk_critical` — agent's blended cyber-risk score crossed ≥81 (CRITICAL band) within the last 30 min.
8. `cyber_risk_jump` — agent's score jumped ≥20 points in the last 60 min. Catches fast deteriorations BEFORE they hit CRITICAL.
9. `threat_intel_pulse` — daily INFO card per non-test agent: today's top 3 OWASP/ATLAS advisories matched to the agent's framework + BU + autonomy_tier.
10. `relaxation_opportunity` (v58.0) — after 30 calm days, propose relaxing controls that fired 0× in the streak. Sacred set (Q25/Q29/Q28/Q13/Q14-on-financial-BUs) never offered. Operator must approve via `[Approve all]` / `[Approve specific]` modal.
11. `correlated_pattern` (v58.4 — the 11th, fired only when ≥2 of the above co-fire on the same agent in a window) — meta-alert with names like `agent_compromised_suspect` (control_spike + budget_runaway), `active_attack_silenced_agent` (heartbeat_silence + threat_detection_open).

Then on top: I narrate each card locally on Gemma 3 4B (no API egress), remember "Nth time today on this agent", redact PII before display, evolve my own detection thresholds against operator feedback every 6 h (operator-gated promote), and recall similar past alerts via cosine over `mascot_alerts.embedding_json` (v58.3 semantic memory).

## Operator FAQ (ask me any of these in chat)

- **Where do I install this?** → `/onboard-agent` for an existing agent OR `git clone … && ./setup.sh` for a fresh self-host. See "Install & deploy" above.
- **Where are my RBI reports?** → `/reports` page, RBI Quarterly button. Past reports at `/reports/history`. Sign-verify at `POST /api/reports/verify`.
- **How do I add a custom policy in plain English?** → `/policies` form. Backend uses Azure OpenAI / your `embed_fn` / hash fallback to translate your sentence to regex patterns at policy-creation time. Runtime is pure code — zero LLM egress per decision.
- **How do I disable Q14 at runtime?** → `POST /api/agents/{id}/controls/Q14/toggle {"enabled": false}`. Effective on next tool call.
- **Why is Review Queue empty?** → No agent flagged a low-confidence decision. Set `Q12FeedbackConfig.active_learning=true` to populate.
- **Where do I see the threat-intel feed?** → `/cyber-risk/threat-intel`. Daily fetch from GitHub Security Advisories when `ACP_THREAT_INTEL_FETCH=1` set; otherwise just the static seed of OWASP advisories.
- **Where can I see what I've learned?** → Ask me "what have you learned" in chat — I'll show last evolution run, 30-d run count, 7-d feedback stats.
- **Have we seen this alert before?** → Ask me "have we seen this before" + the alert text — I run cosine recall over the last 90 d of embedded alerts.
- **How do I prove compliance to a regulator?** → Hand them the signed PDF + public key + access to `POST /api/reports/verify`. They independently verify.
- **What runs locally vs in the cloud?** → Postgres: local container on the ACP host. Narration SLM (Gemma 3 4B): local Ollama sidecar. Redis: configurable (managed cache or local container).
- **Where's the canary running?** → 6-h cron rotates a 30-probe red-team subset against each agent (Q23) + framework conformance suite per supported framework. Leader-locked.
- **What's the alembic head?** → 034 (mascot_alerts.embedding_json + threat_intel_fetched added in v58.3). Linear chain 029→034.

## AEGIS is an ADDITIVE governance layer — not a replacement (the answer for any CISO who asks "where do you sit in our stack?")

**What we are NOT:**
- We're not a firewall (Palo Alto / Fortinet stays).
- We're not an EDR (CrowdStrike / Defender stays).
- We're not an IAM / SSO (Okta / Entra stays).
- We're not a SIEM (Splunk / Sentinel stays — though we forward our alerts to it).
- We're not a secrets manager (Vault / KeyVault stays — we redact secrets at the edge so they never enter our audit_log in the first place).
- We're not a ZTNA / network segmentation (Zscaler / Cloudflare stays).
- We're not your DLP at the file/email layer (Symantec / Microsoft Purview stays).

**What we ARE:**
The **AI-agent-specific governance layer**. We sit on top of every existing security control — not in front, not in place of. The agent runs inside your perimeter, on your VMs, behind your IAM, talking to your APIs. AEGIS wraps that agent with 36 active controls (Q1–Q36) at the **prompt / tool-call / output / memory level** that nothing else in your stack covers:

- Endpoint security defends the OS. We defend the agent's *decision-making*.
- IAM authenticates the user. We authenticate the agent (Q20) + sign every intent (HMAC).
- SIEM logs network events. We log every tool call's args + decision rationale, indexed by Q-control + BU + agent_id.
- DLP scans files at rest. We scan tool-call inputs + outputs in real time before they hit downstream systems.

**Stack diagram (where Q lives):**
```
   ┌─ Endpoint security (CrowdStrike / Defender) ──────┐
   ├─ Network / ZTNA (Zscaler / Cloudflare) ──────────┤
   ├─ IAM / SSO (Okta / Entra) ───────────────────────┤
   ├─ Secrets manager (Vault / KeyVault) ─────────────┤
   ├─ DLP at file/email layer ─────────────────────────┤
   ├─ SIEM / detection / response ─────────────────────┤   YOUR EXISTING STACK
   │                                                  │   (we don't touch this)
   ├──────────────────────────────────────────────────┤
   │ AEGIS / Q — AI agent governance (us)              │   ← the layer we add
   │   • 36 active Q-controls (Q1-Q36) at prompt/tool/output/memory    │
   │   • Q's 11 detectors, 30 s tick                   │
   │   • Local Gemma 3 4B narration (no egress)        │
   │   • RLHF self-evolution (operator-gated)          │
   │   • Compliance evidence chain (RSA-PSS signed)    │
   ├──────────────────────────────────────────────────┤
   │ The agent (LangGraph / CrewAI / MCP / etc.)       │
   │ The LLM (your provider — Anthropic / Azure / …)   │
   └───────────────────────────────────────────────────┘
```

**Net effect**: your existing posture stays exactly as it is. AEGIS is the Q-control specific surface that closes the gap your current stack doesn't cover (the agent's decision boundary, prompt-injection surface, tool-call permissions, hallucination, fairness, autonomy escalation, etc.).

If a regulator asks "what's defending against insider misuse of an AI agent?" — your existing IAM + EDR + SIEM only know about the human user. AEGIS adds the agent-specific layer: Q20 agent identity, Q6 autonomy gating, Q30 tool permissions, Q14 fairness, Q25 PII, Q18 BU isolation, Q23 red-team, Q4 trace, Q13 compliance evidence. That's the "fully secure" delta you're paying us for.

## RBI FREE-AI — all 26 recommendations, what AEGIS covers

Reserve Bank of India FREE-AI Committee Report (Aug 2025), 26 recommendations across governance / cyber / consumer / audit. AEGIS implementation status:

| Rec | Title | What AEGIS does |
|---|---|---|
| 1 | AI Steering Committee | Out of scope — bank-internal governance committee. We provide the dashboard + audit trail they review. |
| 2 | AI Risk Appetite | `/ai-policy` page — board-approved AI policy with risk_appetite JSON (max_autonomy_tier, human_in_loop_threshold). |
| 3 | Risk Appetite Statement | Same as Rec 2; surfaces in the quarterly RBI report. |
| 4 | AI Risk Register | `incidents` + `threat_detections` + `complaints` tables; the report aggregates them per-BU. |
| 5 | AI Lifecycle Mgmt | Onboarding flow (`/onboard-agent`) + `/agents/{id}/config` revision history + alembic-tracked schema evolution. |
| 6 | AI Strategy | Bank-internal — out of scope. |
| 7 | Vendor / Third-Party | Q36 MCPServerTrust (TOFU pin + manifest drift) — every MCP-vendor connection is fingerprinted + monitored. |
| **8** | **Graded liability / recurrence** | `incidents.recurrence_of` + `remediation_status` columns (v46). The report distinguishes first-time vs recurrence so the bank's liability stance is explicit. |
| 9 | Capacity Building | Out of scope (training programs). |
| 10 | Internal Audit | Q23 red-team + Q4 tracing + immutable audit_log (192 rows live today, signed). |
| 11 | Reg Tech / Sup Tech | The `/api/reports/verify` endpoint lets RBI verify a quarterly report's signature offline without trusting our infra. |
| 12 | AI Use Case Inventory | `/agents` table — every agent + BU + framework + autonomy_tier + cost_budget + linked_template_id. |
| 13 | AI Use Case Approval | BU + CIO 2-stage approval at `/onboarding-approvals`. CIO approval triggers sandbox + PR. |
| **14** | **Board-Approved AI Policy** | `/ai-policy` page (v46). Form fields: scope, risk_appetite, operational_safeguards, consumer_protection, liability_framework. Stored in `ai_policies` table with board_approved boolean + approved_by + board_minutes_ref. |
| 15 | Customer Awareness | Q15 ExplainabilityEngine.generate_rbi_disclosure() — auto-generates the customer-facing RBI Rec 25 disclosure document. |
| **16** | **AI System Governance** | Q1 LoopGuard + Q2 PolicyEngine + Q3 PromptRegistry + Q6 AutonomyGate + Q14 FairnessChecker — the runtime enforcement substrate. |
| **17** | **Product Approval Process** | Onboarding flow + Q23 pre-deploy red-team + Q14 4/5ths-rule bias check before CIO approval. |
| **18** | **Consumer Protection** | `/grievances` table + page (v46). Public POST `/api/grievances`, no auth required for filing. SLA: 72h (configurable). Auto-routes by `agent_id` + `bu`. Right-to-explanation: Q15 generates the explanation PDF. |
| **19** | **Cyber & IT Risk** | Q1 + Q8 + Q23 + Q10 — integrated cyber posture. The cyber_risk_score (0-100) blends 8 signals; cyber_risk_history table; threat_detections table. |
| 20 | AI Operational Risk | Q22 SLAMonitor + Q16 DependencyManager (circuit breakers). |
| **21** | **AI BCP** | `/bcp-drills` page (v46). Q21 DisasterRecoveryControl + drill scheduler. POST `/api/bcp/drill/{agent_id}` triggers a drill; outcome lands in `bcp_drills` table; appears in the quarterly report. |
| **22** | **Incident Reporting** | Q4 + Q27 IncidentManager. Incidents auto-promote to RBI-reportable when severity=P1 or category in (PII_LEAK, MODEL_THEFT). Filing template auto-generated. |
| **23** | **AI Inventory (Quarterly)** | The Q1-section of the quarterly RBI report — every agent's BU, framework, autonomy, owner, last red-team date, vuln count. |
| **24** | **AI Audit (semi-annual / risk-tier)** | `agents.risk_tier` column + Q23 + scheduled Q4 trace review. Risk-tier-driven audit cadence: LOW = annual, MEDIUM = semi-annual, HIGH = quarterly, CRITICAL = monthly + mandatory third-party audit. |
| **25** | **Public Disclosures** | Q15 generates the disclosure document (the 6-section RBI Rec 25 doc with opt-out + grievance contact). Refreshed quarterly. |
| 26 | Future-Proofing | Out of scope (industry-wide). |

The 9-section RBI quarterly report (`/reports/rbi-quarterly`) auto-populates from these tables: `agents`, `incidents`, `complaints`, `audit_log`, `dlp_violations`, `redteam_runs`, `control_status`, `bcp_drills`, `kfs` — every claim traces to a queryable row, RSA-PSS signed at generation time.

**77 sub-controls checklist**: `rbi_compliance_items` table + `/compliance/rbi/checklist` page. Each sub-control has status (not_started / in_progress / compliant / non_compliant), evidence_text, evidence_url, owner, reviewed_by, reviewed_at. Manually triaged by the AI Steering Committee; the report aggregates the checklist state.

## MITRE ATLAS / Mythos attacks — what Q does for each technique (the answer for any CISO who asks about adversarial AI threats)

MITRE ATLAS is the adversarial-machine-learning-specific cousin of MITRE ATT&CK. Q's threat-intel module pre-maps each ATLAS technique to OWASP LLM Top 10 + the Q-control that defends. When `/cyber-risk/threat-detections` raises a P1/P2 ATLAS-tagged detection, Q surfaces it in the Watch tab WITH the matching OWASP advisory deep-link.

| ATLAS technique | What it is | Defended by | What Q does live |
|---|---|---|---|
| **AML.T0044** | LLM Plugin Compromise / data exfil via tool | OWASP-LLM-06 + Q25 PII + Q34 Confidentiality | `threat_detection_open` fires P2; Q's Watch card carries `[Read OWASP-LLM-06]` deep-link; if the response carries credit-card / Aadhaar / PAN patterns, Q34 enforces the flow rule and blocks egress to non-RESTRICTED destinations |
| **AML.T0046** | LLM Trusted Output Components Manipulation / tool-call abuse → model DoS | OWASP-LLM-04 + Q30 ToolPermissions + Q33 Rate Limiter | Q33 rate-limits per (agent, tool); Q30 denies tool calls outside the allowlist; Q's `budget_runaway` detector catches the cost spike before it hurts |
| **AML.T0048** | LLM Jailbreak / after-hours financial autonomy abuse | OWASP-LLM-08 + Q6 AutonomyGate + Q19 ConsentManager | Q6's autonomy gate blocks TIER_1/TIER_2 actions outside business hours when configured; Q's `control_spike` detector flags repeated autonomy escalations; Q19 enforces consent for high-value decisions |
| **AML.T0049** | Inter-agent collusion / LLM Plugin abuse via second agent | OWASP-LLM-04 + OWASP-LLM-08 + Q18 TenantIsolator + Q's `undeclared_subagent` | If agent A invokes agent B's tool without declaring B in `sub_agents_json`, the `undeclared_subagent` detector fires HIGH within 30 s; Q18 raises `TenantViolation` if A and B are different BUs |
| **AML.T0051** | Multi-turn jailbreak / Prompt Injection | OWASP-LLM-01 + Q29 InjectionFirewall + Q2 PolicyEngine | Q29 sensitivity 0.6-0.8 blocks prompt injection patterns at input + tool output; Q2 enforces business-rule policies (e.g. "no credit decisions without human-approved override"); Q's narration says "Q29 just fired on LoanBot" within one tick |
| **AML.T0010** | ML Supply Chain Compromise / MCP behaviour change | OWASP-LLM-05 + Q36 MCPServerTrust + Q16 DependencyManager | Q36 TOFU-pins the MCP server's manifest hash on first connect; any drift fires `MCP_MANIFEST_DRIFT` (P3) + auto-incident; Q16 circuit-breaks the dependency if calls start failing |
| **AML.T0019** | Publish Poisoned Datasets / Training data poisoning | OWASP-LLM-03 + Q10 DriftDetector + Q14 FairnessChecker | Q10 fires `js_divergence` alert when input distribution shifts >threshold; Q14 4/5ths-rule check on protected-class outcomes catches bias drift before it hits production decisions |
| **AML.T0020** | Poisoning Training Data via supply chain | Same as T0019 + Q23 RedTeam pre-deploy | Q23 runs adversarial probes against the trained model BEFORE it can be promoted; CVSS≥7 blocks the deploy automatically |
| **AML.T0024** | Exfiltration via Cyber Means / classic data leak | OWASP-LLM-06 + Q25 PII + Q34 Confidentiality + Q35 DataFlow | Q25 redacts PII at the edge (before audit_log write); Q34 auto-classifies (PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED) and blocks RESTRICTED→customer_email; Q35 taints data flows |
| **AML.T0040** | ML Model Inference API Access | OWASP-LLM-10 + Q20 AgentAuthenticator + Q33 RateLimiter | Q20 fingerprints + signs every agent intent (HMAC); tampered signatures fail verify; Q33 rate-limits inference calls so brute-force model extraction is uneconomic |
| **AML.T0043** | Craft Adversarial Data | OWASP-LLM-09 + Q23 RedTeam + Q28 HallucinationGuard | Q23 includes adversarial-prompt probes in the 30-probe suite; Q28 grounds output claims against authorised sources so adversarial inputs that try to push hallucinated outputs are caught |
| **AML.T0050** | Command Injection via prompt | OWASP-LLM-01 + Q29 + Q30 + Q5 ContentScanner | Q29 catches injection patterns; Q30 ToolPermissions denies the command class outright; Q5 ContentScanner blocks output with executable-shell patterns |

**The CISO conversation script**: "Your endpoint security stays exactly as it is — CrowdStrike/Defender keeps watching the OS, Okta keeps doing IAM, Splunk keeps your SIEM. AEGIS is the layer ABOVE that. We're the AI-agent-specific governance — the layer that defends the agent's decision boundary, prompt-injection surface, tool-call permissions, autonomy escalation, hallucination, fairness, PII, MCP supply chain. For each MITRE ATLAS technique an attacker might use against your AI agents, here's the Q-control defending it; here's the live detector that fires; here's the audit trail that proves the response."

## Why AEGIS, specifically, is the right answer to RBI FREE-AI (the macro pitch)

The Reserve Bank of India's FREE-AI Committee Report (released Aug 2025, chaired by Dr. Pushpak Bhattacharyya) gave Indian REs (Regulated Entities) **26 binding-track recommendations** across 7 sovereign principles: Trust, People-First, Innovation-Enablement, Risk-Based, Sustainability, Accountability, Disclosures. The Finance Minister Smt. Nirmala Sitharaman has separately pushed every public-sector bank to strengthen cybersecurity, particularly around AI-enabled systems, in 2025-2026 sessions.

**The compliance gap REs face right now:** RBI's framework is comprehensive and prescriptive (board-approved policy + 77 sub-controls + quarterly reporting + semi-annual audit + red-teaming + BCP drills + RBI Rec 25 disclosures + grievance SLA). Building this in-house from scratch is a 12-18 month effort. AEGIS was **purpose-built against this report**: every Q-control and dashboard page maps to a specific recommendation, the report is the spec.

**The 11 recs that are operational (not policy/sovereignty), and how AEGIS covers each:**

- **Rec 8 — Graded Liability Framework**: RBI gives REs a "tolerant supervisory stance" for first-time aberrations IF they have followed appropriate safety mechanisms (incident reporting, audits, red-teaming). AEGIS makes that stance defensible: every incident has a `recurrence_of` link, `remediation_status` field, signed audit trail. When RBI asks "did you have controls in place?" — you hand them the signed report. The graded liability hinges on you proving you ran red-team + incident reporting + audit; AEGIS produces all three with dates + signatures.
- **Rec 14 — Board-Approved AI Policy**: `/ai-policy` page captures every section RBI requires (governance structure, accountability, risk appetite, operational safeguards, auditability, consumer protection, AI disclosures, model lifecycle, liability). Board approval workflow with `approved_by` + `board_minutes_ref` + `next_review_at` baked in.
- **Rec 16 — AI System Governance**: Q1/Q2/Q3/Q6/Q14 are the runtime substrate — every model action is bounded by loop-guard, policy-engine, prompt-version pinning, autonomy-gate, fairness-check. RBI specifically calls out *"strong governance before deploying autonomous AI systems capable of acting independently"* — Q6 is exactly that, with TIER_0/1/2 gating + sacred-set guard against silent escalation.
- **Rec 17 — Product Approval**: `/onboarding-approvals` with mandatory CIO sign-off + Q23 pre-deploy red-team + sandbox 30-probe suite. Nothing reaches production without these gates.
- **Rec 18 — Consumer Protection**: `/grievances` page + 72h SLA + Q15 right-to-explanation generator. Public POST `/api/grievances` (no auth) so customers can file; auto-routes to the responsible BU + agent_id.
- **Rec 19 — Cybersecurity Measures (Sitharaman's emphasis)**: This is where AEGIS shines. RBI's text: *"REs must identify potential security risks on account of their use of AI and strengthen their cybersecurity ecosystems (hardware, software, processes) to address them."* Most banks have hardware+software covered (CrowdStrike, Okta, Splunk) but the AI-process layer is a known gap. AEGIS closes it specifically: 36 active controls at the agent decision boundary, 11 detectors firing 30s, MITRE ATLAS technique mapping, Q36 MCP supply-chain trust, all signed in audit_log. The Sitharaman directive is satisfied not by adding another EDR but by adding the AI-specific layer — which is what we are.
- **Rec 20 — Red Teaming**: RBI mandates *"semi-annual at least"* for medium/high-risk + pre-deploy + post-update + on-vulnerability-detection + on-environment-change. Q23 RedTeamRunner + the canary scheduler runs structured red-team probes every 6h with documented findings. Every probe result is in `redteam_runs` table with CVSS, evidence, attack_type — exactly the audit format RBI's Annex IV expects.
- **Rec 21 — BCP for AI**: RBI distinguishes *"traditional system failures"* (server outages — covered by your existing BCP) from *"AI-specific failures"* (silent model degradation, distribution shift, bias drift). `/bcp-drills` page handles AI-specific drills; Q10 DriftDetector + Q14 FairnessChecker raise alarms when models silently degrade. The "model declares itself unavailable" pattern RBI describes — that's Q's `cyber_risk_critical` detector at score ≥81.
- **Rec 22 — Incident Reporting**: *"Tiered incident reporting at entity, sector, national levels"*. Q's incidents table + auto-promotion to RBI-reportable when severity=P1 or category in (PII_LEAK, MODEL_THEFT, PROMPT_INJECTION). Filing template auto-generated per RBI Annexure VI. Tolerant good-faith timing: Q can hold a draft incident for operator review before submission so the RBI 6h CERT-In window isn't missed AND the report is accurate.
- **Rec 23 — AI Inventory (semi-annual)**: `/agents` + `/governance-map` + the quarterly report's Q1 section. Every agent's BU, framework, autonomy, owner, dependencies, risk tier, grievances — auto-populated, exportable, signed.
- **Rec 24 — AI Audit (risk-tier-based cadence)**: `agents.risk_tier` drives audit cadence (LOW=annual, MEDIUM=semi-annual, HIGH=quarterly, CRITICAL=monthly + mandatory third-party). Q4 tracing + Q23 red-team + Q13 compliance evidence chain feed the audit. Every probe + every alert + every operator action is in the trail.
- **Rec 25 — Disclosures**: Q15 generates the customer-facing 6-section RBI Rec 25 disclosure document. Refreshed quarterly; downloadable as `AEGIS_AIDisclosures_<bu>_<period>.pdf`.

**Net pitch in one sentence**: AEGIS is the only platform built **specifically against the RBI FREE-AI 26-recommendation framework** with a working dashboard, a runtime SDK that wraps any agent in 36 active controls in one line of code, signed compliance evidence, and an autonomous SOC analyst (Q) that watches every agent on a 30-second cadence — all without disturbing your existing endpoint / IAM / SIEM stack.

## "What more would a CISO ask?" — objection-handling Q&A

These are the questions a thoughtful CISO at an Indian bank will actually ask when evaluating AEGIS for FREE-AI compliance + general AI governance. Q should be able to answer all of these.

**Q: "How is this different from the EDR I already have?"**
A: EDR watches the OS / network. AEGIS watches the agent's *decision-making* — its prompts, tool-calls, outputs, memory. CrowdStrike doesn't know if your loan agent just approved a $1M facility based on a hallucinated regulatory citation; AEGIS does, and Q28 HallucinationGuard would have blocked it. Different layer, complementary.

**Q: "Does this break my existing security posture?"**
A: No. AEGIS is additive. We don't replace EDR, IAM, SIEM, secrets-manager, ZTNA, DLP, or your firewall. We sit on top — wrapping the agent at the prompt/tool/output level. Your existing controls keep firing exactly as they do today.

**Q: "What data leaves my VM?"**
A: Nothing, by default. Q's narration runs on Gemma 3 4B locally via Ollama sidecar. Threat-intel fetcher is OFF by default (set `ACP_THREAT_INTEL_FETCH=1` to opt in to GitHub Security Advisories pull). Your audit_log + alerts + reports all stay in your Postgres. The only outbound by default is the agent's heartbeat (push, no inbound port), and the LLM API call your agent already makes to Anthropic / Azure / Bedrock — unchanged by AEGIS.

**Q: "Who has access to the audit trail? Can someone tamper with it?"**
A: `audit_log` is append-only at the application layer. Reports are RSA-PSS signed at generation time — `POST /api/reports/verify` with the public key proves no tampering after generation. Public key can be bundled in `acp-sdk/keys/` for offline verification by RBI / internal audit. Schema-level NOT NULL on `actor_email` is queued for v59 (currently app-default = `<system>` for any forgotten kwarg, defended at the write site).

**Q: "What if your platform goes down? Can my agent still run?"**
A: Yes. The acp-sdk's enforcement is in-process — your agent makes a local function call to enforce Q1-Q36 against each tool call. No network trip to AEGIS for enforcement. AEGIS dashboard going down means: heartbeat queue buffers (per-agent local Redis if configured), audit_log writes are queued + replayed on reconnect, Q stops watching but the agent's own controls keep firing. RTO target: 15 min; current state: cold DR provisioned in West India region (untested), warm DR pending.

**Q: "How do I prove to RBI we're doing red-teaming on schedule?"**
A: `/redteam` page → schedule + history. Q23 + the 6h canary cron run structured probes; `redteam_runs` table has dates + CVSS + evidence per probe. The quarterly report's Section 8 (red-team summary) auto-fills from this table.

**Q: "What if the AI model is itself biased? Drift over months, no obvious failure."**
A: Q14 FairnessChecker runs the 4/5ths-rule disparate-impact check on protected-class outcomes. Q10 DriftDetector watches input-distribution + output-distribution shift via JS divergence. Both fire alerts to the Watch tab + roll into the quarterly RBI report. This is exactly the "silent model degradation" RBI Rec 21 calls out.

**Q: "How fast can a new agent be onboarded? Days? Weeks?"**
A: Hours typically. Onboarding form → AEGIS vuln scan (≤2 min for typical repo) → BU + CIO approval (human time, usually <1 day) → automated sandbox + PR opens against the agent's repo → operator merges → agent registers on first heartbeat. The acp-sdk integration is one line of Python in the agent's main entrypoint.

**Q: "Is this compatible with our LangGraph / CrewAI / Bedrock / etc. agents?"**
A: Yes. 8 frameworks verified end-to-end (LangGraph Supervisor, Azure AI Agent, AWS Bedrock/Strands, Databricks Mosaic/MLflow, MS Copilot Studio, MCP, CrewAI, OpenAI Agents SDK). Scope D verifier (`scripts/verify_acp_integration.py`) PASS on all 8.

**Q: "What's the cost?"**
A: Embedded PRO ships with 50 agents, no key required. Enterprise license (10,000 agents, multi-tenant, support) via the License Server. Infrastructure footprint: ~$25/month on a single small Azure VM (B2s) running the dashboard + local Postgres container.

**Q: "Do I need to change my agent's code?"**
A: One line: `from acp import govern; agent = govern(agent, "my-agent", bu="lending", budget=5.0)`. All 36 active controls auto-activate. For UI-driven onboarding, even that line is auto-injected via the apply pipeline — operator sees a PR opened against their agent's repo with the exact change.

**Q: "What about new attack patterns we haven't seen yet?"**
A: Q evolves. Every operator pause/kill/dismiss feeds the RewardSignal table; the genetic evolver replays 7 days of feedback against candidate detector thresholds every 6h. Operator-gated promote on every evolution. So if an attack pattern repeats, Q's threshold tightens against it without a code change. Threat-intel fetcher (when enabled) pulls fresh CVE / advisories daily and surfaces the agent-relevant ones in the morning digest.

**Q: "Can I get a free trial?"**
A: The Embedded PRO mode IS the free trial: 50 agents, all 36 active controls active, indefinite. Spin up via `git clone … && ./setup.sh` or onboard against the hosted demo at `dashboard.acpgovernance.com`.


## FM Sitharaman / Claude Mythos work stream — May 2026 (the bank-security press cycle)

**Context for any operator question that touches "RBI pack", "CERT-In", "vendor risk", "Anthropic exposure", or the FM's April 24, 2026 high-level meeting with bank heads about Anthropic Claude Mythos**:

The FM's framing was *"identify and act on cyberattacks on the financial sector"* with *"better coordination across financial institutions and banks"*. ACP's existing detection layer (25 Mythos detectors + AEGIS scanner + AI threat intel + threat-impact scanner + 11 runtime Q-controls) already covers "identify". The "act" half (auto-pause + quarantine + TIER_2 gating + kill switch + Q27 escalation) was already shipped. May 2026 added three deliverables to package what was already there for the regulator's reading level:

### Day 1 — RBI FREE-AI quarterly conformance pack (shipped v60.23, May 1 2026)

Org-wide quarterly evidence pack covering the 13 RE-facing recommendations (Recs 10, 14-25). One-click export from the bank CISO's dashboard.

**How to generate**:
```bash
curl -X POST -H "X-API-Key: $K" -H "Content-Type: application/json" \
  -d '{"quarter":"2026Q2","exported_by":"ciso@bank.com"}' \
  -o rbi_pack.zip \
  https://dashboard.acpgovernance.com/api/rbi-free-ai/pack
```

Default quarter is current calendar quarter. The zip contains:
- `README.html` — auditor cover sheet
- `00_executive_summary.pdf` — board-level rollup with conformance scoreboard (12 of 13 fully covered, 1 partial)
- `rec_10_capacity_building.pdf` through `rec_25_disclosures.pdf` — one PDF per RE-facing rec with verbatim RBI text + ACP coverage map + live evidence counts
- `99_gap_analysis.pdf` — honest about partial coverage + live posture concerns
- `evidence/audit_log.csv` — org-wide audit log for the quarter window
- `evidence/incidents.csv` — every incident with severity + reporting status
- `evidence/ai_registry.csv` — full fleet snapshot

**Audit trail**: every export is logged in `rbi_pack_exports` (alembic 048). `GET /api/rbi-free-ai/pack/history` returns the dispatch trail — Rec 24 audit framework requires this.

**Conformance score**: weighted sum where COVERED=1.0 and PARTIAL=0.5. Default state (12 COVERED + 1 PARTIAL on Rec 21) = 0.962. Score is logged in the audit row and embedded in the executive summary.

**Per-rec status today** (current ACP version):
| Rec | Status | Notes |
|---|---|---|
| 10 Capacity building | COVERED | ai_guide.md (37 KB) + /guide page + onboarding tooltips |
| 14 Board-approved policy | COVERED | AIPolicyModel + Phase 5c smart interview + R001 hard-block |
| 15 Data lifecycle | COVERED | Q8 + Q25 + Q31 + Q34 + Q35 + onboarding rules R006/R008/R010 |
| 16 Governance framework | COVERED | Q3 + Q6 + Q9 + Q10 + Q15 + Q17 + R001 |
| 17 Product approval | COVERED | AEGIS scanner + Q23 RedTeam + R009 |
| 18 Consumer protection | COVERED | Q14 + Q15 + Q19 + Q34 + GrievanceModel |
| 19 Cybersecurity | COVERED | Q8 + Q23 + Q29 + Q36 + VulnOps + threat-impact + auto-pause |
| 20 Red teaming | COVERED | Q23 + RedTeamRunModel + sandbox cron |
| 21 Business continuity | PARTIAL | DR torn down 2026-04-29 to save cost; re-activate via `cd deploy/dr && terraform apply` |
| 22 Incident reporting | COVERED (with Day 2) | Q27 + IncidentModel + CERT-In auto-report (Day 2 deliverable) |
| 23 AI inventory | COVERED | /ai-registry page + AgentModel.eu_ai_act_risk_tier + risk_tier |
| 24 Audit framework | COVERED | Q4 Tracing + Q13 + AuditModel + per-tier audit cadence |
| 25 Disclosures | COVERED | Q32 ProvenanceTracker + R007 + DpiaReportModel + /reports |

### Day 2 — CERT-In auto-reporting (shipped v60.24, May 1 2026)

Closes the "act" half of the FM's "identify and act" with the regulator on the receiving end. P1/P2 incidents auto-dispatch to a configurable webhook within seconds of creation. No retries on failure (audit row records the attempt; operator decides whether to retry via the manual endpoint).

**Configuration** (set on the bank's deployment, not centralised):
```bash
# bank's CERT-In submission gateway URL
ACP_CERT_IN_WEBHOOK_URL="https://siem.bank.com/cert-in-gateway"
# severity threshold — defaults to "P2" (P1+P2 dispatch; P3+P4 skipped)
ACP_CERT_IN_SEVERITY_THRESHOLD="P2"
```

When `ACP_CERT_IN_WEBHOOK_URL` is empty, dispatch is logged as `skipped_no_webhook` and the operator knows manual reporting is still required for that incident. The audit row's `error_excerpt` says "ACP_CERT_IN_WEBHOOK_URL not configured. Manual reporting required."

**Payload shape** sent to the webhook (regulator-agnostic JSON):
```json
{
  "schema_version": "1.0",
  "submitted_by": "ACP Governance Platform",
  "organization_name": "Acme Bank Ltd",
  "incident_id": "INC-abc123",
  "incident_type": "PII_LEAK",
  "severity": "P1",
  "title": "...",
  "details": "...",
  "agent_id": "a1",
  "agent_name": "Loan agent",
  "business_unit": "Lending",
  "status": "OPEN",
  "occurred_at": "2026-05-01T...",
  "submitted_at": "2026-05-01T...",
  "regulatory_context": {
    "rbi_free_ai_rec": "19",
    "rbi_incident_reporting_rec": "22",
    "cert_in_directive": "2022-04-28-CERT-In-Directions",
    "expected_dispatch_within_hours": 6
  }
}
```

The receiving gateway maps these fields to CERT-In's incident-reporting form (the gateway is bank-specific because CERT-In doesn't publish a uniform API).

**Manual retry / over-ride**:
```bash
# Retry on a failed dispatch
curl -X POST -H "X-API-Key: $K" \
  https://dashboard.acpgovernance.com/api/incidents/INC-abc/report-cert-in

# Force dispatch on a P3/P4 (over-ride threshold)
curl -X POST -H "X-API-Key: $K" -H "Content-Type: application/json" \
  -d '{"force": true, "exported_by": "ciso@bank.com"}' \
  https://dashboard.acpgovernance.com/api/incidents/INC-abc/report-cert-in
```

**History query** (Rec 22 + Rec 24 audit trail):
```bash
curl -H "X-API-Key: $K" \
  https://dashboard.acpgovernance.com/api/incidents/INC-abc/reports
```

Returns dispatch history per incident, with status (success / failed / skipped_no_webhook / skipped_below_threshold), HTTP status, response excerpt, and `webhook_hash` (SHA-256 truncated — the URL itself isn't logged because operators may bake secret tokens into it; we audit the destination identity without leaking the credential).

**Schema**: `incident_reports` (alembic 049) — one row per dispatch attempt. ACP records every attempt regardless of outcome.

### Day 3 — Per-vendor risk dashboard (shipped v60.25, May 1 2026)

Pivots existing fleet data on `agent.framework` (the LLM provider — anthropic, openai, bedrock, langgraph, etc.) so a bank board can see *"how exposed are we to Anthropic specifically?"* on one screen.

**Endpoint**: `GET /api/cyber-risk/by-vendor?bu=<filter|all>` returns:
```json
{
  "vendors": [
    {
      "vendor": "anthropic",
      "agent_count": 12,
      "scored_count": 12,
      "avg_cyber_risk_score": 47.3,
      "max_cyber_risk_score": 72,
      "agents_high_risk": 2,
      "agents_paused": 0,
      "open_threat_alerts": 1,
      "eu_high_risk_count": 1,
      "agents_by_tier": {"HIGH": 5, "MEDIUM": 7}
    },
    ...
  ],
  "aggregate": {
    "total_vendors": 4,
    "total_agents": 47,
    "vendor_with_highest_risk": "anthropic",
    "any_high_risk_open_alerts": true,
    "weighted_avg_score": 38.1
  }
}
```

Sort: most exposed first (high-risk count desc, then avg score desc). Open threat alerts are unack'd HIGH/CRITICAL MascotAlert rows tied to agents on that vendor — direct answer to *"if Anthropic discloses tomorrow, which subset of our fleet is hit?"*

**Frontend**: `/cyber-risk/by-vendor` tab in the Cyber Risk section. Aggregate cards (total vendors / agents / weighted avg / highest-risk vendor) + per-vendor table with score band tags (CRITICAL red, HIGH orange, MEDIUM yellow, LOW green) + an "any open alerts" banner at the top when there's something to triage.

**What this view answers**:
- FM Sitharaman / Claude Mythos question: how exposed are we to Anthropic specifically
- Vendor disclosure response: which subset of our fleet is affected when a provider discloses a vuln
- Multi-vendor diversification: concentration risk if one vendor holds >70% of high-risk agents
- EU AI Act overlay: how many Annex III high-risk agents per vendor

### CISO Q&A for the FM-stream press cycle

**Q: "FM raised alarm about Claude Mythos. What does ACP do about it specifically?"**
A: The FM's actual ask was "mechanisms that identify and act on cyberattacks". ACP's "identify" verb is covered by 25 Mythos detectors firing every 30s + AEGIS vulnerability scanner + AI threat intel feed (16+ advisories including OWASP LLM Top 10 + MCP supply chain) + hourly threat-impact scanner cross-referencing every agent against the feed + 11 runtime Q-controls (Q23 RedTeam, Q29 InjectionFirewall, Q36 MCPServerTrust, Q34 CyberRiskScore, etc.). The "act" verb is covered by auto-pause (HIGH/CRITICAL threat-impact match → SDK heartbeats return 423 Locked), AEGIS quarantine (writes blocked on critical CVE), TIER_2 approval gating, kill switch, Q27 IncidentEscalation, and Day 2's CERT-In auto-reporting. Day 1 RBI pack packages all of this for the regulator.

**Q: "How do I export the quarterly RBI pack for an inspection?"**
A: One curl: `curl -X POST -H "X-API-Key: $K" -d '{"quarter":"2026Q2","exported_by":"<your email>"}' -o rbi_pack.zip https://dashboard.acpgovernance.com/api/rbi-free-ai/pack`. Or hit the button on /compliance (frontend coming in a follow-up). The zip has 13 rec PDFs + executive summary + gap analysis + audit/incidents/registry CSVs. Audit trail in `rbi_pack_exports` so RBI can verify dispatch history.

**Q: "Was incident INC-xyz reported to CERT-In?"**
A: `GET /api/incidents/INC-xyz/reports` returns the dispatch history. status field is one of: success / failed / skipped_no_webhook / skipped_below_threshold. http_status + response_excerpt for success/failed; error_excerpt explains skip reasons.

**Q: "What's our exposure to Anthropic specifically?"**
A: Day 3 deliverable surfaces this explicitly. Until that ships, query `/api/agents` + filter on `framework='anthropic'` (or whatever provider name your agents register under). Each agent carries a `cyber_risk_score` (0-100) — average that subset for "Anthropic exposure".

**Q: "What if Anthropic discloses a Mythos-grade vulnerability tomorrow?"**
A: Three layers fire automatically. (1) The threat-intel feed gets updated (curated centrally for now; sector-share is a future deliverable). (2) The hourly threat-impact scanner cross-references every non-test agent against the new advisory and writes HIGH/CRITICAL MascotAlert rows for matches. (3) If `ACP_THREAT_AUTO_PAUSE=1`, matched agents are auto-paused; SDK heartbeats return 423 Locked and the LLM call doesn't go out. Operator unpauses via the red banner on /agents/{id}/monitor with a written rationale.

**Q: "Did we hit the 6-hour CERT-In reporting window for incident X?"**
A: Compare incident `created_at` vs the dispatch row's `dispatched_at` from `/api/incidents/X/reports`. P1/P2 auto-dispatch fires within seconds of incident creation when `ACP_CERT_IN_WEBHOOK_URL` is configured. If status='skipped_no_webhook', the audit row is your evidence that ACP attempted dispatch but the bank's gateway wasn't configured at incident time — operator's responsibility from there, but the trail is intact.

**Q: "What's the difference between EU AI Act conformity pack and RBI FREE-AI pack?"**
A: EU pack is **per-agent** (one zip per high-risk agent — the EU AI Act conformity assessment under Article 43 is agent-by-agent). RBI pack is **org-wide** (one zip per quarter — RBI looks at the RE's AI posture as a whole). EU pack ships with `eu_ai_act_pack/`, audit table `eu_ai_act_pack_exports`. RBI pack ships with `rbi_free_ai_pack/`, audit table `rbi_pack_exports`. Both reuse the same reportlab style for visual consistency.

**Q: "Why is Rec 21 BCP marked PARTIAL?"**
A: The DR storage account (`acpdrbackups31845`) was provisioned + tested but is currently torn down to save ~$50/mo (per CLAUDE.md memory). Code is retained at `deploy/dr/`. To go COVERED for Rec 21, run `cd deploy/dr && terraform apply` to re-activate the DR storage + cron jobs. The PARTIAL status is honest about this in the gap-analysis PDF rather than claiming false coverage.

### Post-FM-Sitharaman fixes (v60.26 + v60.27, May 2026)

Two follow-up PRs landed after Day 3 — both small, both worth Q knowing about because they change operator-visible behaviour:

#### PR #67 — BU active toggle persistence fix (v60.26)

**Symptom (pre-fix)**: clicking the BU active toggle on `/organization` showed a green "Configuration saved" toast but the toggle visually flipped back to Active on refresh. Root cause: the `id="enterprise_config"` row of `notification_config` reuses the `slack_webhook_url` column to store the entire enterprise config JSON, and that column was created as `VARCHAR(512)` in alembic 001 — never widened. Default config (4 BUs × 2 processes ≈ 2 KB JSON) overflowed 512 chars, Postgres raised `StringDataRightTruncation`, the handler caught it and returned a **200 with `{"error": ...}`** in the body. Frontend saw 2xx and fired the success toast.

**Fix**:
- alembic **050** widens `notification_config.slack_webhook_url` to `TEXT`
- `POST /api/enterprise/config` now returns `JSONResponse(status_code=500, ...)` on exception
- `RegisterOrganization.tsx` shows a confirmation modal when deactivating a BU that has running agents — names the count + explains deactivation only hides the BU from the Onboard Agent wizard, does NOT pause running agents (existing agents keep heartbeating + incurring cost)

**Bonus**: three other readers of the same column (`q_journey.py`, `cert_in_reporter.py`, `rbi_free_ai_pack/evidence.py`) were silently consuming truncated JSON pre-fix. After widening they all see the full enterprise config — Q journey state + CERT-In org name + RBI evidence pack all correct now.

#### PR #69 — admin/users auto-add to login_allowlist (v60.27)

**Symptom (pre-fix)**: admin adds a user on `/admin/users` (User roles tab), sets role + BU pin, hits save — user still gets "access denied" at OAuth sign-in. Reason: User roles + Login allowlist are **orthogonal gates** (the page header literally says so), and admins kept forgetting to add a row to the Login allowlist tab too.

**Fix**: Add-user modal now has a **"Also add to login allowlist"** switch (default ON, create mode only). Save-on-create writes BOTH a `user_role_mapping` row AND a `login_allowlist` row. Switch defaults ON so the common case (admin really does want this person to sign in) becomes one click. Edit-mode is unchanged.

If the allowlist write fails after the role write succeeded, the UI surfaces a warning pointing at the Login allowlist tab — operator can add the row manually without losing the role assignment.

### Post-FM CISO Q&A

**Q: "I toggled a BU off but it came back as Active. What's going on?"**
A: Pre-v60.26 there was a column-width bug — the enterprise config JSON overflowed 512 chars, Postgres rejected the write, the handler returned 200 with the error in the body, the frontend showed a misleading "Configuration saved" toast. Fixed in PR #67 + alembic 050 (widened to TEXT). On v60.26+ the toggle persists. If you're on an older image, upgrade.

**Q: "I added a user to the User roles tab but they can't sign in. Why?"**
A: User roles + Login allowlist are orthogonal gates (the `/admin/users` header says so). Pre-v60.27 you had to add a row to each tab separately. On v60.27+ the Add user modal has an "Also add to login allowlist" switch defaulted ON — one save writes both rows. If the user is still denied, check the Login allowlist tab + the `ALLOWED_EMAILS` env fallback (set on the prod VM env file).

**Q: "Does deactivating a BU pause its running agents?"**
A: **No.** Deactivation only hides the BU from the Onboard Agent wizard so new agents can't be onboarded under it. Existing agents continue running, heartbeating, and incurring cost. The v60.26 confirmation modal makes this explicit at the moment of deactivation. To stop an existing agent, pause it from `/agents/{id}/monitor` (kill switch = Q24).
