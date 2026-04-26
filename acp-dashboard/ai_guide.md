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
curl -X POST https://dashboard.acpgovernance.com/api/agents/agent-abc/controls/Q14/toggle \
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

## Dashboard pages that expose controls

- `/governance-map` — live view of all 32 controls across all agents
- `/agents/{id}/monitor` — per-agent runtime monitor, including per-control status
- `/controls` — catalog with framework mappings
- `/compliance` — framework scorecards (EU AI Act, GDPR, OWASP, RBI, NIST, UK)
- `/guide` — full interactive user guide

## Compliance mappings (high-level)

| Framework | Covered by |
|---|---|
| EU AI Act | Q1 (Art 14), Q2 (Art 9), Q4 (Art 12), Q8 (Art 10), Q9/15 (Art 13), Q32 (Art 50), Q23 (Art 15) |
| RBI FREE-AI | Rec 16–24 span Q2, Q7, Q12, Q13, Q14, Q18, Q20–23, Q31 |
| OWASP LLM | LLM01→Q2/Q29, LLM04→Q1/Q11/Q33, LLM06→Q8/Q25/Q34, LLM08→Q6/Q30, LLM09→Q12/Q15/Q28 |
| NIST AI RMF | GOVERN→Q2/Q13/Q34/Q36, MAP→Q6/Q7, MEASURE→Q4/Q10/Q14/Q22, MANAGE→Q1/Q23/Q27 |
| UK AI | Safety/security→Q1/Q23, Transparency→Q4/Q15, Fairness→Q14/Q19/Q25, Accountability→Q13/Q27/Q34 |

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

- **Hosted demo**: `https://dashboard.acpgovernance.com` — already running on Azure (vm-mirofish, RG-ACP-DASHBOARD); operator just logs in. Embedded PRO license for 50 agents, no key needed.
- **Self-host one-click**: `git clone https://github.com/mahi80/AgentControl && cd AgentControl/deploy/one-click && ./setup.sh`. Comes up at `https://your-domain:3000`. Bundles Postgres + Redis + the dashboard container.
- **Self-host on Azure / AWS / GCP**: see `docs/client-installation-guide.md` (Azure VM + managed PG + ACR), `docs/databricks-production-setup.md` (Databricks-side agent), `docs/production-deployment.md` (29 KB end-to-end).
- **Bring an existing agent under governance**: `pip install acp-sdk` (currently `acp-sdk-v0.3.0` git tag — `pip install git+https://github.com/mahi80/rbi.git@acp-sdk-v0.3.0#subdirectory=acp-sdk`). One line in code: `from acp import govern; agent = govern(agent, "my-agent", bu="lending", budget=5.0)`. All 33 controls auto-activate.
- **Onboard via UI** (no code change): operator fills `/onboard-agent` form, AEGIS vuln scanner runs, BU + CIO approve, sandbox tests, PR opens against the agent's repo, operator merges, agent registers on first heartbeat.
- **Deploy a new platform tag**: `ssh azureuser@20.219.134.205 "sudo /usr/local/bin/acp-deploy.sh v58.X-monolith"` — handles git pull, docker build, container swap, alembic upgrade, health check in ~90 s.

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
- **What runs locally vs in the cloud?** → Postgres: local container on vm-mirofish (cutover 2026-04-26). Narration SLM (Gemma 3 4B): local Ollama sidecar. Redis: still Azure Cache. Azure Managed PG retained for 24-48h rollback only.
- **Where's the canary running?** → 6-h cron rotates a 30-probe red-team subset against each agent (Q23) + framework conformance suite per supported framework. Leader-locked.
- **What's the alembic head?** → 034 (mascot_alerts.embedding_json + threat_intel_fetched added in v58.3). Linear chain 029→034.
