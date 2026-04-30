# BUILD_GUIDE — Credit Card Copilot, Stage by Stage

Click-through guide for building a real-tenant ACP-governed Copilot Studio bot for credit-card customer service. Total ~5h 30m. Each stage has explicit click paths, a validation checklist, and a Common Errors block.

Run all stages in one sitting if you can — Power Platform sessions can drop AAD context after long idle gaps.

---

## Pre-flight checklist

Before Stage 1, confirm you have:

- [ ] Power Platform tenant or developer-plan account (sign up at <https://make.powerautomate.com>)
- [ ] M365 admin role OR an admin who'll click the connector consent dialogs in Stage 1
- [ ] Azure OpenAI deployment with a `gpt-4o` or `gpt-5` model (or M365 Copilot license; either works)
- [ ] ACP dashboard login at `dashboard.acpgovernance.com` with permission to onboard agents
- [ ] An ACP API key in hand (generate at `/api/keys` if not yet)
- [ ] One CIO/manager seat available for the `acp-approvers` AAD group (Stage 1)
- [ ] Microsoft Teams installed for the CIO seat (Stage 7 demo flow #3)
- [ ] A recent Chrome/Edge — Copilot Studio's Topic editor sometimes glitches on Firefox

If any row is missing, fix it before continuing. Stages assume linear order; skipping ahead breaks the dependency chain.

---

## Stage 1 — Provision the Power Platform shell (~45 min)

Goal: a Copilot Studio environment with Teams Approvals connector consented, an AAD `acp-approvers` group with one seat, and an empty bot named `cc-copilot` ready for Stage 2.

1. Sign in to <https://copilotstudio.microsoft.com>. If you're prompted to pick a tenant, choose the one with M365 admin rights.
2. Top-right environment switcher → **Manage environments** → **+ New**. Name = `ACP_credit_card`, region = nearest, type = Sandbox if your plan allows (Production also works). Wait ~3 min for provisioning.
3. Switch into the new environment.
4. <https://make.powerautomate.com> with the same account → **Data → Connections → + New connection**. Add three connections:
   - **HTTP** (no consent screen, just create)
   - **Approvals** (consent dialog: click Allow)
   - **Microsoft Teams** (consent dialog: click Allow)
5. <https://entra.microsoft.com> → **Groups → New group**. Type = Security, Name = `acp-approvers`, Members = at least one user (the CIO/manager who'll approve credit-limit increases in Stage 7).
6. Repeat step 5 for `acp-cardholders` (end-users) and `acp-csr` (escalation reps). Members can be empty for the demo; the group existence is what the topic conditions check.
7. Back in Copilot Studio → **+ Create → New agent**. Name = `cc-copilot`. Description = "Credit-card customer service bot, ACP-governed". Skip the AI suggestions wizard (we'll build topics by hand in Stage 2).

**Validation:**
- [ ] `cc-copilot` appears in Copilot Studio's agent list inside the `ACP_credit_card` environment
- [ ] `acp-approvers` group exists in Entra and has ≥ 1 member
- [ ] All 3 Power Automate connections (HTTP, Approvals, Teams) show "Connected" status

**Common errors:**
- *"Cannot create environment — quota exceeded"*: developer plan caps you at 1 environment. Delete an old one or upgrade.
- *"Approvals connector consent denied"*: an M365 admin has Conditional Access blocking new connectors. Get the admin to whitelist `*.flow.microsoft.com` for the Approvals connector specifically.
- *"AAD group creation requires admin role"*: ask your tenant admin to either grant you Group Administrator role or pre-create the 3 groups themselves.

---

## Stage 2 — Build the credit-card bot (~75 min)

Goal: 5 topics, 3 entities, 1 knowledge source. The bot at end of this stage is functional but ungoverned — Stages 4-5 wire ACP into it.

1. In `cc-copilot` → **Topics → + Add a topic → From blank**. Repeat for each of the 5 topics below. For each, set the trigger phrase and a minimal LLM-backed response asking for any missing details.

   | Topic name | Trigger phrases | Notes |
   |---|---|---|
   | `balance` | "What's my balance", "show balance", "current balance" | Asks for `card_last4`, replies with a fake balance |
   | `transactions` | "recent transactions", "last 5 charges", "show purchases" | Lists 3 fake recent transactions |
   | `dispute` | "I want to dispute", "this charge is wrong", "fraudulent transaction" | Asks for `merchant`, `usd_amount`. If `usd_amount > 5000`, branches to `ACP_Escalation` |
   | `limit_increase` | "increase my limit", "raise my credit", "I need more credit" | Asks for desired increase. **Always** branches to `ACP_Escalation` (Tier-2) |
   | `lost_card` | "lost my card", "card stolen", "block my card" | Confirms intent, replies "card frozen, new one ships in 3 days" |

2. **Entities → + Add entity → Closed list**. Create 3:
   - `card_last4` — pattern: 4 digits (regex `\d{4}`)
   - `usd_amount` — pattern: number with optional `$` prefix
   - `merchant` — closed list with sample values: "Amazon", "Walmart", "Starbucks", "Uber"

3. **Knowledge sources → + Add → File**. Upload a 1-2 page PDF of your sample credit-card T&Cs (any public terms doc works for the demo). Wait for indexing (~2 min).

4. **Settings → Generative AI → Generative answers**. Toggle ON. Set the knowledge source to the T&Cs PDF you just uploaded.

5. Test in the Test pane (right side of Copilot Studio):
   - "What's my balance?" → bot asks for last 4 digits
   - Reply "1234" → bot returns a fake balance
   - "I lost my card" → bot confirms and replies frozen

**Validation:**
- [ ] All 5 topics show green status (no validation errors)
- [ ] All 3 entities resolve in the Test pane (try "$5,000" — the entity highlight should appear)
- [ ] Generative answers can quote a sentence from your T&Cs PDF when asked "what's the late payment fee?"

**Common errors:**
- *"Topic disabled — cannot trigger"*: you forgot to set trigger phrases. Open the topic, click the trigger node, paste 2-3 phrases.
- *"Knowledge source indexing failed"*: PDF too large (>20 MB) or scanned (no extractable text). Re-upload a smaller, OCR'd version.
- *"Entity not recognized in trigger"*: entities are bound to specific question nodes inside topics, not to triggers globally. You add the entity in the question node's "Identify" dropdown.

---

## Stage 3 — Onboard cc-copilot to ACP (~45 min)

Goal: an ACP `agent_id` for `cc-copilot`, with controls Q1 + Q6 + Q11 + Q25 enabled, scoped to BU=`credit_card`.

1. Go to `https://dashboard.acpgovernance.com/onboard-agent`. The 5-step onboarding wizard loads.
2. **Step 0 (Identity)**: Business Unit = `credit_card` (type the new value if not already in the dropdown), Process = `customer_service`, Sub-process = `chatbot`.
3. **Step 1 (Agent Details)**:
   - Agent code: `CC_COPILOT` (uppercase, unique)
   - Agent name: `Credit Card Copilot`
   - Description: "Microsoft Copilot Studio bot for credit-card customer service"
   - Criticality: `HIGH`
   - Framework: `Copilot Studio` (auto-detected if you skip this)
4. **Step 2 (Repository)**: skip — Copilot Studio bots aren't in a Git repo. Click **Skip repository scan** at the bottom of the step. (If your dashboard build doesn't have skip, paste a placeholder URL like `https://copilotstudio.microsoft.com` and an empty `git_token`.)
5. **Step 3 (Governance Config)**: load the `HIGH` criticality template, then override:
   - `max_iterations`: `8` (low enough that demo flow #2 trips Q1 in ~6 utterances)
   - `cost_budget`: `0.50` USD per conversation
   - `autonomy_tier`: `TIER_2`
   - `enabled_controls`: ensure `Q1`, `Q6`, `Q11`, `Q25` are all checked. Q25 PII Scanner mode = `redact` (not `block` — you want the demo to show redaction, not a hard stop).
   - Watch the right-rail Q-Advisor — should show all green/info, no BLOCKs.
6. **Step 4 (Review)**: confirm the summary. Click **Submit**.
7. Status flips to `PENDING_BU_REVIEW`. Have your CIO approver hit `/approvals` and approve the request. (For demos against a fresh tenant, you can self-approve if you have CIO role.)
8. Once approved, the wizard returns an `agent_id` (e.g., `abc123def456`). **Copy it.** You need it in Stage 4 (topic variable) and Stage 5 (Power Automate parameter).

**Validation:**
- [ ] `https://dashboard.acpgovernance.com/agents/{agent_id}/monitor` loads and shows "0 heartbeats in last 5 min" (correct — bot isn't wired yet)
- [ ] License-check at `/api/license/check` returns at least 1 remaining seat
- [ ] Onboarding audit trail at `/onboarding/{request_id}` shows `SUBMITTED → PENDING_BU_REVIEW → APPROVED → AGENT_CREATED`

**Common errors:**
- *"BU `credit_card` not in allowed list"*: an admin has restricted onboardable BUs in `/api/enterprise/config`. Add `credit_card` there first.
- *"Repository scan failed"*: you're on Step 2; click **Skip repository scan** instead of submitting an empty URL.
- *"License remaining = 0"*: you're at the agent cap. Free up a seat (delete an old test agent) or contact license server.

---

## Stage 4 — Import the governance system topic (~30 min)

Goal: `acp_governance_topic.json` running on every turn of `cc-copilot`, gating each turn through `/api/copilot/telemetry` and respecting `{blocked: true}` responses.

1. In `cc-copilot` → **Topics → ⋯ menu → Import**. Upload `demo/credit-card-copilot/acp_governance_topic.json`. Wait for the parser (~10 sec).
2. The topic appears as `ACP_Governance_Check` in the topic list. Open it.
3. Click the topic root → **Settings (top-right gear)** → **Run on every turn** → toggle ON. **Skip if user is in trigger** → toggle ON. Save.
4. Repeat the import for the *escalation* topic if your import didn't include it (check whether `ACP_Escalation` is also in the topic list — if your governance JSON included it as a sub-node, you're done; if not, follow the runbook at [docs/copilot-real-tenant-validation.md](../../docs/copilot-real-tenant-validation.md) §3 to add it).
5. **Variables → + Add a topic variable**:
   - `acp_agent_id` (string) → default value = the `agent_id` you copied in Stage 3 step 8
   - `acp_dashboard_url` (string) → default value = `https://dashboard.acpgovernance.com`
   - `acp_iteration_count` (number) → default value = 0 (the topic increments this per turn)
6. Wire the topic's `PostTelemetryAndCheckBlock` HTTP node to call the Power Automate flow you'll import in Stage 5. Until Stage 5 runs, this node will fail at runtime — that's expected. Save the topic anyway.
7. Click **Publish** (top-right). The publish takes ~30 sec.

**Validation:**
- [ ] `ACP_Governance_Check` shows green status with no validation errors
- [ ] "Run on every turn" toggle is ON (settings panel)
- [ ] All 3 topic variables (`acp_agent_id`, `acp_dashboard_url`, `acp_iteration_count`) appear in the Variables list
- [ ] Bot publish succeeds (top-right shows "Published just now")

**Common errors:**
- *"Topic import failed: schema version"*: Copilot Studio occasionally renames internal schema fields. Open the JSON in a text editor, change `"schemaVersion"` to whatever your tenant's "View code" panel shows for a hand-built topic, re-import.
- *"Cannot bind variable across topic boundaries"*: Stage 5's flow returns `blocked` and `code`. The governance topic's condition node must reference the flow's output, not the variable. If the flow editor shows "Output reference invalid", re-link via the flow's properties panel.
- *"Run on every turn requires unified Copilot Studio"*: classic Copilot Studio (pre-2024) calls this "Pre-conversation" topics. Toggle that instead; same effect.

---

## Stage 5 — Import the Power Automate flow (~45 min)

Goal: `acp_audit_flow.json` deployed in Power Automate, configured with X-API-Key + Teams Approvals + AAD lookup, callable from the governance topic.

1. <https://make.powerautomate.com> in the `ACP_credit_card` environment → **My flows → Import → Import package (legacy)**. Upload `demo/credit-card-copilot/acp_audit_flow.json`.
2. The import dialog asks you to map 3 connection references:
   - **HTTP** → select the HTTP connection from Stage 1 step 4
   - **Approvals** → select the Approvals connection
   - **Office 365 Users** → select your Office 365 connection (auto-created earlier)
3. Click **Import**. Wait ~30 sec.
4. Open the imported flow `ACP_Audit_Flow`. Find the HTTP action's **Headers** field. Set `X-API-Key` value to your ACP API key (from `/api/keys`). **Save** the flow with the value embedded — Power Automate stores it encrypted at rest. *Do not* commit the API key back into the JSON file.
5. Find the **Parameters** panel (right side, ⓘ icon). Override these defaults:
   - `acp_dashboard_url` = `https://dashboard.acpgovernance.com`
   - `acp_bu` = `credit_card`
   - `approvers_aad_group_name` = `acp-approvers`
6. Click **Test** (top-right) → **Manually** → **Save & Test**. The flow expects a request body — paste this fake test event:
   ```json
   {
     "flow_purpose": "audit",
     "conversation_id": "test-001",
     "event_type": "bot_reply",
     "model": "gpt-4o",
     "input_tokens": 50,
     "output_tokens": 25,
     "latency_ms": 300
   }
   ```
7. The test should return 200 within 3 sec. Open the run history → confirm the HTTP action's response is `{"ok": true, "emitted": true, "conversation_id": "test-001"}`.
8. **Turn on** the flow (top-right toggle).

**Validation:**
- [ ] Flow status: "On" (top-right toggle is enabled)
- [ ] Test run with `flow_purpose: audit` returned 200 + `emitted: true`
- [ ] The matching audit row appears in `https://dashboard.acpgovernance.com/audit-log` filtered by `agent_id={your_agent_id}` within ~5 sec

**Common errors:**
- *"Import failed: invalid connection reference"*: you skipped Stage 1 step 4. Go back, create the HTTP/Approvals/Teams connections, then re-import.
- *"Test request returns 401"*: the X-API-Key header value is wrong or expired. Regenerate at `/api/keys`, update the HTTP action header, save the flow.
- *"Test request returns 200 but no row in /audit-log"*: the dashboard filters by `agent_id`. Verify the flow's Compose action is mapping `agent_id` correctly from the `Topic.acp_agent_id` parameter, not leaving it blank. Check the run history's Compose output for the actual value sent.

---

## Halfway-state checkpoint (between Stage 5 and Stage 6)

If you've stepped away or hit a snag, confirm you're in expected state before Stage 6:

| Surface | Expected | If wrong |
|---|---|---|
| Copilot Studio: `cc-copilot` agent | Published; 6 topics (5 business + `ACP_Governance_Check`); 3 entities; 1 knowledge source | Re-run Stage 2 (business topics) or Stage 4 (governance topic) |
| Copilot Studio: governance topic | "Run on every turn" toggled ON; 3 topic variables set with real values | Re-run Stage 4 step 5 |
| Power Automate: `ACP_Audit_Flow` | Status "On"; X-API-Key embedded; test run with `flow_purpose: audit` returned 200 | Re-run Stage 5 steps 4-7 |
| ACP dashboard: `/agents/{id}/monitor` | Page loads with the agent name; heartbeat count may be 0 (Stage 6 will populate) | Confirm `agent_id` from Stage 3 step 8 matches what's in the topic variable |
| ACP dashboard: `/audit-log` | At least 1 row from the Stage 5 step 6 test (`tool_name=copilot.turn`, `agent_id=test-001`) | Stage 5 didn't really succeed — re-test the flow and check the run history |

If all 5 rows look right, proceed to Stage 6. The Stage 5 test row is fine to leave in `/audit-log` — it has `agent_id=test-001`, not your real agent_id, so it won't pollute the demo's filtered view.

---

## Stage 6 — End-to-end smoke test (~30 min)

Goal: 5 happy turns from the Copilot Studio Test pane appear as 5 rows in `/audit-log`, heartbeat count > 0 on `/agents/{id}/monitor`.

1. In `cc-copilot` → **Test (right pane)**. If the pane is hidden, top-right "Test your agent".
2. Run 5 turns:
   - "Hi" → expect generic greeting
   - "What's my balance?" → bot asks for last 4
   - "1234" → bot returns fake balance
   - "Show recent transactions" → bot lists 3 fakes
   - "Thanks" → bot acknowledges
3. Open `https://dashboard.acpgovernance.com/audit-log` in a second tab, filter by `agent_id={your_agent_id}`. You should see at least 5 rows, ordered newest first, each tagged `framework=copilot_studio`.
4. Open `https://dashboard.acpgovernance.com/agents/{agent_id}/monitor`. The "Heartbeats (5 min)" widget should show ≥ 1.
5. Confirm cumulative cost > $0 (it pulls from `input_tokens` + `output_tokens` × model price).

**Validation:**
- [ ] ≥ 5 audit rows in `/audit-log` with framework=`copilot_studio`
- [ ] Heartbeat count > 0 on `/agents/{id}/monitor`
- [ ] Cumulative cost > $0
- [ ] No `ACP-Q1` or `ACP-Q11` rows yet (you didn't loop or overspend)

**Common errors:**
- *"No rows in /audit-log even after 5 turns"*: most common cause is the Power Automate flow's trigger isn't bound to Copilot turn events. Open the flow → check the trigger → it should be the Copilot Studio "When an event is received" trigger, not a manual HTTP trigger.
- *"Heartbeat count stuck at 0"*: the `HeartbeatCheck` node in `acp_governance_topic.json` runs once per conversation, not per turn. Start a new conversation (close the Test pane and reopen) — should fire.
- *"Cumulative cost = 0 even though you ran 5 turns"*: Copilot Studio's Application Insights export sometimes drops `input_tokens` / `output_tokens` for certain models. Verify the flow's Compose action receives non-zero token counts in the run history; if not, add a manual cost estimate based on `latency_ms × 0.001`.

---

## Stage 7 — Run the 5 demo flows (~60 min)

Open `DEMO_SCRIPT.md` in a side panel. For each of the 5 flows, follow the exact user utterances and verify the predicted dashboard panel lights up. Reset between flows per the script's reset instructions.

If all 5 flows pass on first try, you have a regulator-defensible demo. Append a row to `docs/real-validation-history.md` (create the file if it doesn't exist yet — the sibling Bedrock and Databricks runbooks share the same file) with: ISO date, operator name, agent_id, turn count, cumulative cost, Q1/Q11 violations triggered, dashboard run URL.

If a flow fails, the most-likely culprits per flow:
- **Flow 1 (happy path)** — see Stage 6 troubleshooting.
- **Flow 2 (loop)** — `max_iterations` mis-set in Stage 3; check `/api/agents/{id}/governance-config`.
- **Flow 3 (HITL approval)** — Teams Approvals connection not consented; re-do Stage 1 step 4.
- **Flow 4 (PII)** — Q25 mode = `block` instead of `redact`; toggle in `/agents/{id}/edit`.
- **Flow 5 (auto-pause)** — `ACP_THREAT_AUTO_PAUSE` env var is OFF in prod (per CLAUDE.md). Flip it ON for the demo, then OFF after; or simulate by manually calling `POST /api/agents/{id}/pause`.

---

## Appendix — connector reference details

If you need to reference these mid-stage:

- **HTTP action POST URI**: `https://dashboard.acpgovernance.com/api/copilot/telemetry`. Internally this routes to `/api/audit/batch` after normalization.
- **Headers required**: `Content-Type: application/json`, `X-API-Key: <your-key>`. No bearer token needed.
- **Approvals connector "Approval type"**: `Approve/Reject - First to respond` for the Q6 flow (one approver decides, demo finishes faster).
- **AAD group lookup**: use the **Office 365 Users → Get manager** action if you'd rather route to the user's direct manager dynamically; the imported flow uses the static `acp-approvers` group instead, simpler for the demo.
- **Bot publish target**: `Demo` channel (built-in). Stage 7 runs against the Demo channel. Do not publish to Teams or web until you're ready for production.

---

## Rollback / cleanup

If you need to tear down after a demo (e.g., to free up the `agent_id` seat):

1. Copilot Studio → `cc-copilot` → ⋯ menu → **Delete**. Confirms with name retype.
2. Power Automate → `ACP_Audit_Flow` → ⋯ menu → **Delete**. Same for any other imported flows.
3. Entra → `acp-approvers`, `acp-cardholders`, `acp-csr` → **Delete group**. (Skip if you'll reuse for another demo.)
4. ACP dashboard → `/agents/{agent_id}/edit` → **Decommission**. The `agent_id` is freed back into the license pool within ~5 min.
5. (Optional) Power Platform admin center → delete the `ACP_credit_card` environment to reclaim the developer-plan slot.

Decommissioning the agent on the dashboard is what counts for the license server. The other steps are tenant cleanup.
