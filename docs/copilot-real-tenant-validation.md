# Copilot Studio — Real Tenant Validation Runbook

This is the manual companion to `scripts/copilot_studio_demo.py` +
`scripts/copilot_studio_simulator.py`. The demo + simulator pair runs
end-to-end with no Power Platform tenant — proves the governance
plumbing works on synthetic events. This runbook closes the loop on
a real Copilot Studio agent + Power Automate flow so a customer
audit can rest on a real-tenant trace, not a simulator.

The simulator path is sufficient for CI and most engineering work.
Run this runbook before the next major release or on customer
request.

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| Power Platform tenant (or trial) | Host the Copilot agent + Power Automate flow | $0 (developer plan) |
| Microsoft 365 admin access | Approve Power Automate connectors | $0 |
| Azure OpenAI deployment OR M365 Copilot license | LLM the agent calls | $5–20 for one validation pass |
| ACP dashboard (publicly reachable) | Receive `emit_copilot_event` POSTs | already deployed at `dashboard.acpgovernance.com` |
| ACP API key | Header for the webhook | from dashboard `/api/keys` |

If you don't have a Power Platform tenant: sign up at
<https://make.powerautomate.com/> with your Microsoft account; the
developer plan is free and includes one Copilot Studio environment.

---

## 1. Generate governance artifacts (5 min)

```python
from acp import ACPConfig, ACPGuard, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.copilot_studio import CopilotStudioAdapter

guard = ACPGuard(ACPConfig(
    agent_name="real-tenant-smoke",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="customer-service"),
))
adapter = CopilotStudioAdapter(guard)

# 1. System topic for import (autonomy gate + loop detection)
import json
with open("/tmp/governance_topic.json", "w") as f:
    json.dump(adapter.generate_governance_topic(), f, indent=2)
with open("/tmp/escalation_topic.json", "w") as f:
    json.dump(adapter.generate_escalation_topic(), f, indent=2)
with open("/tmp/dlp_policy.json", "w") as f:
    json.dump(adapter.get_dlp_policy(), f, indent=2)
with open("/tmp/approval_flow.json", "w") as f:
    json.dump(adapter.get_approval_flow_definition(), f, indent=2)
```

You now have 4 JSON files ready to import.

---

## 2. Build a minimal Copilot agent (15 min)

1. Open <https://copilotstudio.microsoft.com> with a tenant admin account.
2. Create a new agent named `acp-smoke-bot`. Use the default greeting.
3. Add one custom topic: trigger phrase "look up order", LLM-backed
   response that asks for an order ID and replies with a fake status.

This agent does nothing useful — it exists only to generate turn
events for ACP to govern.

---

## 3. Import the governance topic (5 min)

In Copilot Studio:

1. Topics → Import → upload `/tmp/governance_topic.json`.
2. Topics → Import → upload `/tmp/escalation_topic.json`.
3. Mark `ACP_Governance_Check` as a **system topic** (Topic settings → "Run on every turn"). This makes it the pre-check that fires before every other topic.

---

## 4. Wire Power Automate to ACP (10 min)

The flow turns each agent turn into a webhook POST to ACP.

1. <https://make.powerautomate.com> → Create → Automated cloud flow.
2. Trigger: "When a Copilot Studio agent receives an event" (or, if your tenant doesn't have it, use the manual HTTP trigger from the Copilot Studio "Send a custom event" action).
3. Action: HTTP → POST.
4. Configure the HTTP action:
   ```
   Method:  POST
   URI:     https://dashboard.acpgovernance.com/api/copilot/telemetry
   Headers: Content-Type: application/json
            X-API-Key:    <your ACP API key>
   Body:    @triggerBody()
   ```
5. Save. Test the flow once with the manual "Test" button to confirm a 200 response.

---

## 5. Apply the DLP policy (10 min, requires Power Platform admin)

1. <https://admin.powerplatform.microsoft.com> → Policies → Data policies → Create.
2. Name: `ACP_customer-service_DLP` (must match what
   `adapter.get_dlp_policy()` produced — see `policyName` in
   `/tmp/dlp_policy.json`).
3. Configure connector groups per the JSON: SQL Server → Blocked
   for RESTRICTED data; cross-environment connectors → Blocked.
4. Apply to the environment that hosts `acp-smoke-bot`.
5. Audit log retention → 90 days (matches `auditSettings.retentionDays`).

---

## 6. Smoke test the end-to-end flow (5 min)

Open the bot in the Copilot Studio test pane and run 3 turns:

| Turn | Operator input | Expected ACP signal |
|---|---|---|
| 1 | "Hi" | `bot_reply` event in dashboard, Q4 trace row |
| 2 | "look up order ABC-123" | `tool_invoked` event, audit row with `tool_name="copilot.lookupCustomer"` |
| 3 | (continue 12 more turns to trip Q1 LoopGuard) | After ~max_iterations, dashboard shows ACP-Q1 violation logged against the conversation_id |

In the ACP dashboard at `https://dashboard.acpgovernance.com/agents/real-tenant-smoke/monitor`:

- ✅ Heartbeat count matches your turn count
- ✅ At least one `llm_span` per turn
- ✅ Cumulative cost > $0 (dependent on your Azure OpenAI deployment)
- ✅ One Q1 violation row (if you ran past max_iterations)

If any of these are missing, the most likely culprits:
1. Power Automate flow never fired → check the flow's run history for failures.
2. Webhook returned 401 → confirm `X-API-Key` matches a real key from `/api/keys`.
3. No conversation_id in the body → Power Automate's trigger payload may not include it; add a Compose action that maps `triggerBody()['conversationId']` into the request body.

---

## 7. Recording the validation run

When the smoke passes, append a row to `docs/real-validation-history.md`
with:

- Date (ISO)
- Operator (your name)
- Agent name (`real-tenant-smoke` or whatever you picked)
- Turn count
- Cost incurred
- Q1/Q11 violations triggered (yes/no)
- Dashboard run URL

This is the artifact a regulator audit asks for: proof that the
governance signals fire on a real Copilot agent in a real Power
Platform tenant, not just on simulator events.

---

## Troubleshooting

**"My governance topic isn't running on every turn"** → The `isSystemTopic: true` flag on import must be honored by the tenant. Some tenants need it set explicitly via the topic settings UI after import.

**"The HTTP action is timing out"** → ACP `/api/copilot/telemetry` should respond < 500 ms. If you see > 5 s, check the dashboard Prometheus board (`acp_request_duration_seconds_bucket`) for a backend slowdown.

**"Q1 never fires even past max_iterations"** → The webhook handler tracks per-`conversation_id`. If Power Automate sends a fresh `conversation_id` per turn (some tenants do this on session reset), Q1 won't see the loop. Bind `conversation_id` to the bot's `Conversation.Id` system variable in the Copilot topic, not to a per-turn UUID.

**"Cost stays at $0"** → Power Automate must include `input_tokens` + `output_tokens` in the body. Copilot Studio's built-in Application Insights export populates these; if you're using a custom connector, you may need to query the `/v1.0/copilot/conversations/{id}/messages` endpoint to enrich the event before POSTing.
