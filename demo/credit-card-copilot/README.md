# Credit Card Copilot — ACP-Governed Demo

A runnable Microsoft Copilot Studio credit-card customer-service bot, governed end-to-end by ACP — every turn audited, high-risk actions HITL-gated, paused on threat.

## What this demonstrates

This is a customer-shippable demo. A sales engineer hands it to a prospect; the prospect spends ~5.5h clicking it together and ends up with a real-tenant Copilot Studio bot whose every conversation lights up the ACP dashboard. The 5 conversation flows in `DEMO_SCRIPT.md` map 1:1 to dashboard panels a regulator would ask to see:

1. **Happy path** — "What's my current balance?" → audit trail in `/audit-log`
2. **Loop trap** — Q1 LoopGuard fires server-side past 8 turns → bot ends conversation gracefully → ACP-Q1 row in `/audit-log` + flagged conversation in `/agents/{id}/monitor`
3. **HITL approval** — "Increase my limit by $5,000" → Q6 Tier-2 gate → Teams approval card to CIO → resolves in `/approvals`
4. **PII redaction** — User pastes a real-format card number → Q25 PII Scanner masks before LLM → redaction event in `/dlp-dashboard`
5. **Auto-pause from threat intel** — v59.5 auto-pauses on framework CVE → `/api/agents/{id}/heartbeat` returns 423 → bot replies "temporarily unavailable" → red banner on `/agents/{id}/monitor`

## Architecture

```
┌─────────────────────┐    every turn    ┌─────────────────────┐
│  Copilot Studio     │─────────────────▶│  Power Automate     │
│  bot: cc-copilot    │                  │  flow: ACP_Audit    │
│  (system topic:     │                  │                     │
│   ACP_Gov_Check)    │◀─────────────────│  HTTP POST          │
└─────────────────────┘  blocked: true   │  /api/copilot/      │
         │                  code: ACP-Q1 │   telemetry         │
         │ Q6 escalation                 └──────────┬──────────┘
         ▼                                          │ X-API-Key
┌─────────────────────┐                             ▼
│  Power Automate     │                  ┌─────────────────────┐
│  flow: ACP_Approval │                  │  ACP Dashboard      │
│  (Teams adaptive    │                  │  /api/audit/batch   │
│   card → CIO)       │─────────────────▶│  /api/agents/{id}/  │
└─────────────────────┘  Approve/Deny    │   heartbeat         │
                                         └─────────────────────┘
                                            │
                                            ▼ visible at dashboard.acpgovernance.com
                                            /audit-log /approvals /dlp-dashboard
                                            /agents/{id}/monitor /incidents
```

Q1 (Loop) and Q11 (Cost) are server-authoritative: the bot POSTs to `/api/copilot/telemetry`, the adapter's `_check_violations` returns `{blocked: true, code: "ACP-Q1"}`, the bot honors the block. Q6 (Autonomy) is bot-mediated: the topic detects high-risk intents and invokes the Power Automate approval flow. Q25 (PII) runs server-side on the telemetry payload.

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| Power Platform tenant (or trial) | Host bot + Power Automate | $0 (developer plan) |
| Microsoft 365 admin access | Approve connectors | $0 |
| Azure OpenAI deployment OR M365 Copilot license | LLM the bot calls | $5–20 per validation pass |
| ACP dashboard access | Receive telemetry POSTs | already at `dashboard.acpgovernance.com` |
| ACP API key | `X-API-Key` header for the webhook | dashboard `/api/keys` |
| Microsoft Teams + AAD `acp-approvers` group (1+ CIO seat) | Receive approval cards for Q6 flow | $0 if you already have Teams |

If you don't have a Power Platform tenant, sign up at <https://make.powerautomate.com/> with your Microsoft account; the developer plan is free and includes one Copilot Studio environment.

## Tenant setup

The demo defaults to BU = `credit_card`, autonomy_tier = `TIER_2` (HITL on writes), `max_iterations = 8`. Swap these in `BUILD_GUIDE.md` Stage 3 if your prospect has different naming. The setup creates:

- **AAD groups**: `acp-cardholders` (end-users who chat with the bot), `acp-csr` (customer service reps escalated to), `acp-approvers` (CIOs who approve Tier-2 actions)
- **ACP agent**: BU=`credit_card`, framework=`Copilot Studio`, criticality=HIGH, controls Q1+Q6+Q11+Q25 enabled — onboard via `/onboard-agent` to receive an `agent_id`
- **API key**: scoped to BU=`credit_card`, used by the Power Automate flow's `X-API-Key` header
- **Power Automate connection references**: one for the HTTP action, one for the Teams Approvals connector, one for AAD group lookup

Stage 3 of `BUILD_GUIDE.md` walks through onboarding click-by-click. The `agent_id` returned after CIO approval is the value you bind to `Topic.acp_agent_id` in Stage 4.

## File index + reading order

Read in this order:

1. **`BUILD_GUIDE.md`** — 7-stage click-through (~5.5h end-to-end). Start here.
2. **`acp_governance_topic.json`** — referenced by Stage 4 (import into Copilot Studio as a system topic with "Run on every turn").
3. **`acp_audit_flow.json`** — referenced by Stage 5 (import into Power Automate as a cloud flow; one definition contains both the audit-batch poster and the Teams approval branch, switched by `flow_purpose`).
4. **`DEMO_SCRIPT.md`** — referenced by Stage 7. The 5 conversation flows you run with the prospect watching the dashboard.

## Time budget

| Stage | Time | What |
|---|---|---|
| 1 | 45 min | Provision Copilot Studio env + Teams Approvals + AAD `acp-approvers` + empty bot |
| 2 | 75 min | Build the credit-card bot (5 topics, 3 entities, 1 knowledge source) |
| 3 | 45 min | Onboard `cc-copilot` to ACP dashboard; receive `agent_id` |
| 4 | 30 min | Import `acp_governance_topic.json`; bind `Topic.acp_agent_id` |
| 5 | 45 min | Import `acp_audit_flow.json`; configure connection references |
| 6 | 30 min | End-to-end smoke test (5 happy turns, verify dashboard rows) |
| 7 | 60 min | Run the 5 `DEMO_SCRIPT.md` flows |
| **Total** | **~5h 30m** | |

Stages 1, 5 are the most click-heavy. Stages 6, 7 are where the prospect first sees the dashboard light up — keep them in the same sitting.

## Troubleshooting + related docs

- **No Power Platform tenant yet?** Run [scripts/copilot_studio_demo.py](../../scripts/copilot_studio_demo.py) — a no-tenant FastAPI receiver paired with `scripts/copilot_studio_simulator.py` that proves the governance plumbing without leaving your laptop.
- **Generic Copilot Studio runbook (not credit-card specific)**: [docs/copilot-real-tenant-validation.md](../../docs/copilot-real-tenant-validation.md). Same shape as this demo's BUILD_GUIDE; useful as a sanity check on Power Platform connector quirks.
- **Recording the validation run for audit**: when Stage 7 passes, append a row to `docs/real-validation-history.md` (create the file if it doesn't yet exist) with date, operator, agent_id, turn count, cost, violations triggered, and dashboard run URL. This is the artifact a regulator audit asks for. The same pattern is used by sibling runbooks ([bedrock-real-cloud-validation.md](../../docs/bedrock-real-cloud-validation.md), [databricks-real-workspace-validation.md](../../docs/databricks-real-workspace-validation.md)) — share the file across frameworks.
- **SDK adapter source of truth**: [acp-sdk/acp/adapters/copilot_studio.py](../../acp-sdk/acp/adapters/copilot_studio.py). Every JSON shape in this demo mirrors the adapter's generators — `generate_governance_topic()` and `get_approval_flow_definition()` — with credit-card-specific nodes added.

## What's different from the generic runbook

[docs/copilot-real-tenant-validation.md](../../docs/copilot-real-tenant-validation.md) proves the plumbing on a synthetic "look up order" bot in ~30 minutes of clicks; this demo is the credit-card-specific, customer-shippable evolution of it. The differences:

- **5 governance flows** vs 1 smoke test: the runbook proves Q1 + Q4 fire; this demo proves Q1 + Q4 + Q6 + Q11 + Q25 + auto-pause all fire on flows a regulator would actually ask to see.
- **Customer-facing voice**: BUILD_GUIDE is written for a sales engineer handing this to a prospect, not for an internal release-validation pass.
- **Hand-curated JSON**: the topic + flow JSONs in this folder include the credit-card high-risk-intent list (`limit_increase`, `account_close`, `dispute_over_5000`) and a Q25-aware redaction reply — neither comes out of the SDK generator today.
- **Pre-built Power Automate flow definition**: importable via `My flows → Import package`, no hand-clicking the audit poster + approval branches step by step.

The runbook stays valid as a 30-minute pre-flight check before committing to this demo's 5.5h click-through. If the runbook fails, this demo will fail too.
