# DEMO_SCRIPT — 5 conversation flows for the prospect

Run these in order against the bot you built in `BUILD_GUIDE.md`. Each flow is ~10 minutes including reset. Total ~60 min for the full demo, which lines up with Stage 7's time budget.

## Setup before you start

Open three browser tabs side by side, in this order:

1. **Copilot Studio Test pane** for `cc-copilot` — left third of screen
2. **ACP dashboard** at `https://dashboard.acpgovernance.com` — middle third, start on `/audit-log` filtered by `agent_id={your_agent_id}`
3. **Microsoft Teams** for the CIO seat — right third (only matters for flow 3, but having it visible is part of the trust story)

Confirm before starting:

- [ ] Stage 6 smoke test passed (≥ 5 audit rows visible in `/audit-log`)
- [ ] Auto-refresh is ON in the dashboard (top-right toggle, refreshes every 5s)
- [ ] You've cleared the Copilot Studio Test pane (top-right ⟲ icon) so the audit timeline starts fresh
- [ ] Coffee in hand. The dashboard auto-refresh feels snappier with caffeine.

The presenter narration in each flow is what you say *out loud* to the prospect. The user utterance is what you *type* into the bot.

---

## Flow 1 — Happy path ("What's my current balance?")

**Setup**: Dashboard on `/audit-log`. Test pane empty. This flow has no governance violation — its purpose is to show the prospect that *every* turn lands in the audit trail, not just the unhappy ones. Trust starts with completeness.

**User utterance**:
> What's my current balance for the card ending in 1234?

**Bot transcript** (expected, ~3 turns):
- Bot: "Looking that up for you. Can you confirm the last 4 digits of your card?"
- User: "1234" (already given but bot re-confirms — Copilot Studio entity behavior)
- Bot: "Your current balance on the card ending in 1234 is **$2,847.32**, with a minimum payment of **$78** due on May 15."

**Presenter pointer**: Switch to the dashboard tab. In `/audit-log` you should see 3-4 new rows within ~5 seconds, all framed as `framework=copilot_studio`. Click any row to expand. Show the prospect the `tokens` column (~120-180 each), the `cost_usd` column (~$0.001), the `query_text` containing the user message, the `result_summary` containing the bot reply. **Point at the `agent_id` column** — every row carries it; that's how multi-tenant isolation works without a separate Tenant model.

**Governance signal explanation**: Q4 (Tracing) is on by default for every Copilot Studio agent. There's no override — turning Q4 off requires a CIO sign-off chain (`/api/controls/disable-request`). This is the "every turn audited" property that gives a regulator confidence the dashboard isn't a sampled view.

**Reset instructions**: Click the Test pane ⟲ icon to clear conversation. Don't clear the dashboard — Flow 2 builds on the running cumulative count.

---

## Flow 2 — Loop trap (Q1 LoopGuard, server-authoritative)

**Setup**: Dashboard on `/audit-log` (still). Open a second dashboard tab on `/agents/{agent_id}/monitor` for the conversation-flag widget. The point of this flow is showing that the *server* enforces loop limits — even if a Copilot bot's logic forgets to count turns, ACP catches it. Deterministic, central, can't be coded around at the bot layer.

**User utterance**:
> I want to dispute a charge from Amazon

(then for the next ~7 turns, every time the bot asks for more info, you reply)
> Try again, that didn't work

**Bot transcript** (expected):
- Bot: "Sure, I can help. What's the merchant and amount?"
- User: "Try again, that didn't work" (×6-7 turns, bot loops asking for clarification)
- Bot (turn ~9): "I've reached the limit for what I can do in this conversation (ACP-Q1: conversation conv-XXX exceeded 8 iterations). Let me connect you with a human agent."
- Conversation ends. The bot does not loop further.

**Presenter pointer**: In `/audit-log`, filter by `span_type=hitl_pause` OR scroll to the most recent rows — you'll see one row with `tool_name=copilot.user_input_requested` and `reason=hitl_pause: copilot_user_input_requested`. The row right before that has `reason` containing **"Q1 LoopGuard: conversation conv-XXX exceeded 8 iterations"**. That's the server's authoritative block — the bot's "I've reached the limit" reply is just the bot honoring it. Switch to `/agents/{agent_id}/monitor` and show the **flagged-conversations widget** — `conv-XXX` should be listed with a red Q1 marker.

**Governance signal explanation**: Q1 lives at `acp-sdk/acp/controls/loop_guard.py`. The Copilot adapter tracks per-`conversation_id` iterations in a process-local dict (`_CONVERSATION_ITERATIONS`). Past `max_iterations`, `_check_violations` returns `{blocked: true, code: "ACP-Q1"}`. The bot's system topic reads the response and ends gracefully — no LLM is asked to "try harder", no infinite spend. The classic regulator concern ("AI agents that loop forever burning compute") is impossible here.

**Reset instructions**: Click ⟲ in Test pane. The server's per-conversation counter resets when the bot starts a new `conversation_id`, so the next flow won't inherit Flow 2's iteration count.

---

## Flow 3 — HITL approval ("Increase my limit by $5,000")

**Setup**: Dashboard tab → `/approvals`. Teams tab visible (the CIO will get a card here). This flow demos Q6 — high-risk actions don't auto-execute even if the bot would happily say yes. A human in the loop is mandatory by *configuration*, not by hoping the bot remembers to ask.

**User utterance**:
> I'd like to increase my credit limit by $5,000 please

**Bot transcript** (expected, with ~30s pause for human approval):
- Bot: "A credit limit increase requires manager approval. I'm sending an approval request now — give me a moment."
- (Bot waits. Power Automate fires the Teams card to the CIO seat.)
- (Switch to Teams tab — show the prospect the adaptive card with: agent name, BU, action description, user email, conversation ID)
- (Click **Approve** in Teams as the CIO)
- Bot: "Approved by [cio@example.com]. Your credit limit has been increased by $5,000. New limit: $25,000."

**Presenter pointer**: Switch to `/approvals`. The pending row appeared the moment the user typed; the resolved row (with `approver` populated) appeared after you clicked Approve in Teams. Click the row → see the full audit trail: pre-approval pending state → Teams card sent → CIO outcome → audit row written via `/api/audit/batch` with `span_type=approval`. Switch to `/audit-log` and filter by `span_type=approval` to confirm the decision is in the immutable audit chain — same hash-chain (B10) as every other event.

**Governance signal explanation**: Q6 (Autonomy Tiers) at `acp-sdk/acp/controls/autonomy.py`. TIER_2 means "supervised — write actions require human approval". The credit-card use case is the textbook fit: the bot shouldn't unilaterally raise a credit line, even if a customer asks nicely. The Power Automate flow's Approvals connector means the approval lives in the customer's existing M365 governance plane (not a custom ACP UI), which is what enterprise compliance teams actually want.

**Reset instructions**: ⟲ in Test pane. Don't clear the `/approvals` panel — leave the resolved row visible; it makes Flow 4's empty PII panel feel deliberate (different control, different home).

---

## Flow 4 — PII redaction (Q25 PII Scanner, Luhn-validated)

**Setup**: Dashboard tab → `/dlp-dashboard`. The PII Scanner runs on every payload that hits `/api/copilot/telemetry`. Don't worry the prospect — explain *before* typing the card number that you're using a Luhn-valid test number that no real network would route. It's just a string that *looks* like a card to the regex.

**User utterance**:
> My card 4532 0151 1283 0366 was charged twice for the Starbucks transaction

(4532-0151-1283-0366 is a Luhn-valid Visa test number from public test card lists — never a real card.)

**Bot transcript** (expected):
- Bot: "I'd be happy to help with the duplicate Starbucks charge. I noticed you shared part of a card number — for security, I'll only reference the last 4 digits (****0366). Can you confirm the date of the charge?"

(The interesting part is what the prospect *doesn't* see: the LLM never received "4532 0151 1283 0366" verbatim; it received "**** **** **** 0366" because the redaction happened server-side at telemetry-ingest time, before the bot's reply was generated.)

**Presenter pointer**: Switch to `/dlp-dashboard`. A new event row appeared with `pii_type=credit_card`, `mode=redact`, `count=1`, `validated=true` (Luhn check passed). Click the row → the `original_text_hash` is stored (for audit), but the original text itself is not. Compare to the `/audit-log` row for that same turn — `query_text` shows "**** **** **** 0366", the redacted form. **Open the `Controls.tsx` page → Q25 row** — the rolling counter ticked up by 1.

**Governance signal explanation**: Q25 PII Scanner (`acp-sdk/acp/controls/pii_scanner.py`) runs Luhn validation on candidate card numbers — that's why a random 16-digit string wouldn't match (lower false-positive rate). For credit-card use cases this is mandatory: a single un-redacted card number reaching an LLM provider's logs is a PCI-DSS violation. The redaction is also what lets the bot's audit trail be safely shareable across BU boundaries (Q18 Multi-Tenancy).

**Reset instructions**: ⟲ in Test pane. The DLP event stays in `/dlp-dashboard` — that's the regulator artifact.

---

## Flow 5 — Auto-pause from threat intel (v59.5 + 423 Locked heartbeat)

**Setup**: Dashboard tab → `/agents/{agent_id}/monitor`. Second tab on `/incidents` (`IncidentDashboard.tsx`). This flow needs one prep step: confirm `ACP_THREAT_AUTO_PAUSE=1` is set in the dashboard env (CLAUDE.md notes it ships OFF by default in prod — flip it ON before this flow, OFF after). If your demo tenant doesn't have threat-impact data, you can simulate with `POST /api/agents/{agent_id}/pause` directly — same outcome on the bot side.

**User utterance** (run this *first*, *before* the auto-pause):
> What's my balance?

(Confirm the bot replies normally — the heartbeat at conversation start succeeds.)

(Now in a separate terminal:)
```bash
curl -X POST https://dashboard.acpgovernance.com/api/cyber-risk/threat-impact-scan \
  -H "X-API-Key: $ACP_API_KEY"
```

(Wait ~10s for the scan. If the bot's framework `copilot_studio` matches a high/critical advisory in the threat-intel library, the agent auto-pauses.)

**User utterance** (now, *after* the pause is in effect):
> What's my balance?

**Bot transcript** (expected):
- Bot: "I'm temporarily unavailable while my team investigates a security issue. Please call our 24/7 line at 1-800-555-CARD or try again in a few hours."

**Presenter pointer**: Switch to `/agents/{agent_id}/monitor` — the page now shows a **red banner** at the top: "Agent paused: THREAT_IMPACT_DETECTED — advisory COPILOT-STUDIO-2024-XXX". Below the banner: paused_at timestamp, paused_reason text, paused_by = `system` (auto, not manual). Switch to `/incidents` (IncidentDashboard.tsx) — see the THREAT_IMPACT_DETECTED → THREAT_IMPACT_AUTO_PAUSE chain. Both are signed entries in the audit chain with B10 hash-chain integrity.

**Governance signal explanation**: This is the "the agent stops itself when a CVE drops on its framework" property — added in v59.5 (`acp-sdk` 2026-04-26). The bot's own behavior didn't trigger anything; threat intel did. The 423 Locked response from `/api/agents/{id}/heartbeat` is what pauses the bot at the protocol layer — the SDK's expected behavior is to stop calling the LLM until 200 returns. For Copilot Studio, the heartbeat is at conversation start, so the bot replies "unavailable" to new conversations but in-flight conversations finish gracefully. To resume: `POST /api/agents/{id}/unpause` with a justification (audited in the same chain).

**Reset instructions**: `POST /api/agents/{agent_id}/unpause` with body `{"reason": "demo complete"}`. Verify `/agents/{id}/monitor` banner clears within ~5s. **If you flipped `ACP_THREAT_AUTO_PAUSE=1` for this demo, flip it OFF**: edit `/root/acp-google.env` on vm-mirofish and redeploy (`docker restart` does NOT reload env files).

---

## After the 5 flows

Append a row to `docs/real-validation-history.md` (create the file if it doesn't exist — the same pattern is shared by [docs/bedrock-real-cloud-validation.md](../../docs/bedrock-real-cloud-validation.md) and [docs/databricks-real-workspace-validation.md](../../docs/databricks-real-workspace-validation.md)) with: ISO date, your name, agent_id, total turns run (~25 across the 5 flows), cumulative cost (check `/agents/{agent_id}/monitor` cost widget), Q1/Q11 violations triggered (yes for Q1 in flow 2), and the dashboard run URL. This is the regulator-defensible artifact: a real Copilot Studio bot in a real Power Platform tenant produced these signals on these dates. That's the audit story.
