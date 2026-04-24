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
