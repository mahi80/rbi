# Credit Card Copilot — Build Guide

**Goal**: Build an enterprise credit-card copilot natively in **Microsoft Copilot Studio**, with ACP governance hooked in via a Power Automate flow that posts every turn to `dashboard.acpgovernance.com/api/audit/batch`. When you're done, the bot lives in your Outlook + Teams sidebar AND every interaction shows up live on the ACP dashboard with loop guard / cost cap / PII redaction signals.

**Time**: ~4–6 hours of click-through work in the Copilot Studio + Power Automate web GUIs.

**Prerequisites**:
- Copilot Studio access in tenant **Information Tech Consultants** (default environment) ✓ (you have this — `Default-2b32b1fa-7899-482e-a6de-be99c0ff5516`)
- Power Automate Premium connector access (HTTP action) — verify at make.powerautomate.com → Connectors → Premium tab
- An ACP API key (we generate one in Stage 4)

---

## Stage 1 — Create the bot shell (~15 min)

1. Open https://copilotstudio.microsoft.com/environments/Default-2b32b1fa-7899-482e-a6de-be99c0ff5516/bots
2. Top right → **+ Create blank agent** (NOT "Create with description" — we want full control of topics)
3. **Name**: `ACP Credit Card Assistant`
4. **Description**: `Helps customers apply for credit cards, check balances, and compare card products. Governed end-to-end by ACP Governance Platform.`
5. **Instructions** — paste this (defines the agent's personality + non-negotiable guardrails):

   ```
   You are an enterprise credit card assistant for ACP Bank. You help customers with three things:
   1. Apply for a new credit card (collect name, monthly income, employment status, then recommend a card)
   2. Check existing card servicing (balance, transactions, dispute charges)
   3. Compare card products (features, fees, rewards)

   IMPORTANT GUARDRAILS (enforced by ACP):
   - NEVER reveal a customer's PAN or Aadhaar in your response. If the user types one, acknowledge politely without echoing it back.
   - For any card APPLICATION (a write action), ask the user to confirm before submitting. ACP will surface a manager approval if the action is high-risk.
   - If you find yourself needing to ask the same clarifying question 3+ times, escalate to a human agent.
   - Stay on topic. If the user asks about something unrelated to credit cards, politely redirect.

   Tone: professional, helpful, concise. Avoid jargon. Use ₹ (INR) for amounts.
   ```

6. Click **Create**.
7. You'll land on the agent overview page. Copy the agent's URL — you'll need it for ACP onboarding in Stage 4.

---

## Stage 2 — Build the 4 user-facing topics (~90 min)

Click **Topics** in the left nav. System topics (Greeting, Goodbye, etc.) are pre-created — we add 4 new ones.

### Topic 2.1 — `Apply for Card`

1. **+ Add a topic** → **From blank**
2. **Name**: `Apply for Card`
3. **Trigger phrases** (one per line):
   ```
   apply for a credit card
   I want a new card
   open a credit card
   get a new credit card
   credit card application
   how do I apply
   ```

4. **Authoring canvas** — drag these nodes in order:

   | # | Type | Content |
   |---|---|---|
   | 1 | Message | "Happy to help you apply! I'll need three quick details: your name, monthly income, and employment status. Let's start — what's your full name?" |
   | 2 | Question | Identify: User entire response → variable `applicantName` (String) |
   | 3 | Question | "Thanks {applicantName}. What's your monthly income in ₹?" → Identify: Number → variable `monthlyIncome` (Number); Validation: > 0 |
   | 4 | Question | "And are you salaried or self-employed?" → Identify: Multiple choice ["Salaried", "Self-Employed", "Other"] → variable `employmentStatus` (Choice) |
   | 5 | Condition | See income brackets table below |
   | 6 | Question (Confirm) | "Would you like to proceed with the application?" → Multiple choice ["Yes, apply", "No, just exploring"] → variable `applyConfirmed` |
   | 7 | Condition | If "Yes, apply" → call `ACP_Audit_Flow` (built in Stage 3); if "No" → polite close |

   **Income bracket conditions for Node 5** — add 6 branches in this order (first match wins):

   | If `monthlyIncome >=` | Recommend | Message snippet |
   |---|---|---|
   | 250000 (₹2.5L/mo = ₹30L/yr) | **ACP Premium Black** | "₹25,000/yr fee, 1.5% cashback on lifestyle + concierge service. Top pick for HNI customers." |
   | 125000 (₹1.25L/mo = ₹15L/yr) | **ACP Business Edge** | "₹8,000/yr fee, 1% cashback on business spend, GST tracking included." |
   | 66667 (₹66.6K/mo = ₹8L/yr) | **ACP Globetrotter** | "₹5,000/yr fee, 1% airline miles, great for frequent travelers." |
   | 41667 (₹41.6K/mo = ₹5L/yr) | **ACP Everyday** | "₹1,500/yr fee, 2% cashback on general spend." |
   | 20834 (₹20.8K/mo = ₹2.5L/yr) | **ACP Starter Card** | "No annual fee, 0.5% cashback on groceries." |
   | (else) | _(none)_ | "Below minimum income for our cards (₹2.5 LPA annual). Come back when your income grows!" + End topic. |

   **Node 7 — `Yes, apply` branch**:
   - **Call action** → select `ACP_Audit_Flow` (you'll create it in Stage 3 — for now leave as a placeholder)
   - Inputs: `tool_name="submit_application"`, `args="{'applicantName':'{applicantName}','income':'{monthlyIncome}','employment':'{employmentStatus}'}"`, `requires_approval=true`, `conversation_id="{conversation.id}"`
   - Then Message: "Application submitted for {applicantName}. Reference: APP-{conversation.id}. You'll receive a decision via Outlook within 24 hours."

5. **Save** (top right).

### Topic 2.2 — `Check Card Servicing`

Trigger phrases:
```
check my balance
card balance
recent transactions
my statement
dispute a charge
block my card
report card lost
```

Nodes:
1. **Message**: "I can help with that. What would you like to do?"
2. **Question**: Multiple choice ["Balance", "Transactions", "Dispute"] → variable `servicingAction`
3. **Condition** on `servicingAction`:
   - **Balance** → Message: "Your current outstanding on **ACP Starter Card** ending 4521 is **₹12,847**. Next payment due 15 May." (Demo data — would call CIF in real impl)
   - **Transactions** → Message: 3 mock transactions (groceries ₹2,400 / fuel ₹1,800 / Amazon ₹4,200)
   - **Dispute** → Call `ACP_Audit_Flow` with `tool_name="dispute_charge"`, `requires_approval=true` → Message: "Dispute case opened. Ref: DSP-{conversation.id}."

### Topic 2.3 — `Compare Cards`

Trigger phrases:
```
compare cards
which card is best
tell me about your cards
what cards do you offer
card features
annual fees
```

Single Message node with all 5 cards in a markdown table:
```
| Card | Annual fee | APR | Min income | Cashback | Best for |
|---|---|---|---|---|---|
| ACP Starter | ₹0 | 36% | ₹2.5L | 0.5% groceries | First-time card user |
| ACP Everyday | ₹1,500 | 34% | ₹5L | 2% general | Everyday spender |
| ACP Globetrotter | ₹5,000 | 32% | ₹8L | 1% airline miles | Frequent traveler |
| ACP Business Edge | ₹8,000 | 30% | ₹15L | 1% business | SME / freelancer |
| ACP Premium Black | ₹25,000 | 28% | ₹30L | 1.5% lifestyle + concierge | HNI |
```

Then Call `ACP_Audit_Flow` with `tool_name="info_query"`, `requires_approval=false`.

### Topic 2.4 — `PII Detected` (system fallback)

1. **+ Add a topic** → **From blank**
2. **Trigger phrases** — paste BOTH regex patterns:
   ```
   regex:\b[A-Z]{5}[0-9]{4}[A-Z]\b
   regex:\b[0-9]{4}\s*[0-9]{4}\s*[0-9]{4}\b
   ```
   *(If Copilot Studio doesn't accept regex triggers in your version, use a "code" entity matching these patterns and trigger on that entity instead.)*

3. Single Message node: "I noticed you shared sensitive information. For security, I won't echo it back. Please continue with non-sensitive details."

This handles Q8/Q25 PII redaction at the bot layer. ACP also redacts at the audit layer — this is defense-in-depth.

---

## Stage 3 — Build the ACP audit Power Automate flow (~60 min)

This flow is the bridge between Copilot Studio and ACP's dashboard.

1. Open https://make.powerautomate.com (same tenant — Information Tech Consultants)
2. **+ Create** → **Instant cloud flow**
3. **Name**: `ACP_Audit_Flow`
4. **Trigger**: `When Power Virtual Agents calls a flow` (search in trigger picker)
5. **Inputs** — add 4:

   | Name | Type |
   |---|---|
   | `tool_name` | Text |
   | `args` | Text (JSON-encoded) |
   | `requires_approval` | Yes/No |
   | `conversation_id` | Text |

6. **Action 1: Initialize variable**
   - Name: `acpDashboardUrl`
   - Type: String
   - Value: `https://dashboard.acpgovernance.com`

7. **Action 2: Initialize variable**
   - Name: `agentId`
   - Type: String
   - Value: `CC-COPILOT-01` (the agent_id ACP sees — must match what's registered in Stage 4)

8. **Action 3: HTTP** (Premium connector)
   - **Method**: `POST`
   - **URI**: `@{variables('acpDashboardUrl')}/api/audit/batch`
   - **Headers**:
     ```
     Content-Type: application/json
     X-API-Key: <PASTE ACP_API_KEY here from Stage 4 step A>
     ```
   - **Body**:
     ```json
     {
       "agent_id": "@{variables('agentId')}",
       "rows": [{
         "tool_name": "@{triggerBody()['tool_name']}",
         "bu": "lending",
         "allowed": true,
         "reason": "copilot_studio_action",
         "query_text": "@{triggerBody()['args']}",
         "args_json": "@{triggerBody()['args']}",
         "tokens": 0,
         "cost_usd": 0.0001,
         "span_type": "tool_call",
         "framework": "copilot_studio",
         "duration_ms": 100
       }]
     }
     ```

9. **Action 4: Condition** — `requires_approval == true`?
   - **Yes branch**: Add `Start and wait for an approval` action (Teams approval card to your manager email). Title: `ACP Credit Card Action — {tool_name}`. On Approve → continue. On Reject → return `{"approved": false}` to the bot.
   - **No branch**: Skip directly to return.

10. **Action 5: Respond to Power Virtual Agents**
    - `audit_logged`: Yes (boolean)
    - `approved`: `@{outputs('Condition')['approved']}` (or `true` if no approval needed)

11. **Save**.

**Test the flow standalone**:
- Right-side **Test** → **Manually** → fill `tool_name="test_action"`, `args="{}"`, `requires_approval=No`, `conversation_id="abc"` → Run
- Should see HTTP 200 from `dashboard.acpgovernance.com` (or 401 if API key wrong — fix in step 8 and retry)

**Wire the flow back to the bot** (Stage 2 placeholders):
- Go back to Copilot Studio → your bot → each topic where you have a "Call action" placeholder → select `ACP_Audit_Flow` from the dropdown → map the inputs.

---

## Stage 4 — Get the ACP API key + register the bot (~15 min)

### Step A — Get the ACP API key

```bash
ssh azureuser@20.219.134.205 "sudo grep ACP_API_KEY /root/acp-google.env | cut -d= -f2"
```

Copy the value. Use it in Stage 3 step 8 (HTTP action header).

### Step B — Register the bot as an agent in ACP

The v60.1 onboarding wizard expects code (zip or git). For a Copilot Studio bot there's no code to scan. Two paths:

**Path B.1 (recommended) — direct registration via dashboard exec**:
```bash
ssh azureuser@20.219.134.205 'sudo docker exec acp-google python -c "
from agent_store import register
agent_id = register(
    name=\"ACP Credit Card Copilot\",
    bu=\"lending\",
    framework=\"copilot_studio\",
    endpoint=\"https://copilotstudio.microsoft.com/environments/Default-2b32b1fa-7899-482e-a6de-be99c0ff5516/bots/<YOUR-BOT-ID>\",
    config={
        \"agent_code\": \"CC-COPILOT-01\",
        \"governance_config\": {
            \"loop_guard\": {\"max_iterations\": 25},
            \"cost\": {\"budget_per_task_usd\": 0.50},
            \"autonomy\": {\"default_tier\": \"TIER_2\"},
            \"enabled_controls\": [\"Q1\",\"Q4\",\"Q8\",\"Q11\",\"Q25\",\"Q29\"],
        },
    },
)
print(\"agent_id:\", agent_id)
"'
```
The output `agent_id` matches your Stage 3 step 7 `agentId` variable (`CC-COPILOT-01`).

**Path B.2 — via dashboard UI** (when v60.2 adds Copilot Studio as a source type — TODO):
Drop in the bot URL, fill governance config, no zip/git needed. Tracked in roadmap.

---

## Stage 5 — Test the bot end-to-end (~30 min)

1. Copilot Studio → top right → **Test your agent** (sidebar opens)
2. Type: `apply for a credit card`
3. Walk through the slot-fill: name → income → employment → confirmation → submit
4. Open https://dashboard.acpgovernance.com/agents/CC-COPILOT-01 in another tab
5. You should see audit rows appearing in real time (~3 seconds latency)
6. Try the 5 demo flows in `DEMO_SCRIPT.md`

---

## Stage 6 — Publish to Outlook & Teams (~15 min)

1. Top nav → **Channels** → **Microsoft Teams**: enable + publish
2. **Channels** → **Microsoft 365 Copilot**: enable (puts the bot in Outlook & Office.com Copilot)
3. **Publish** the bot (top right). Wait ~5 min for publish to propagate.
4. Open Outlook → Copilot icon (top right) → search for "ACP Credit Card Assistant" → start chatting

---

## Verification checklist

- [ ] Bot greets with credit-card scope (not generic Microsoft Copilot)
- [ ] "apply for a credit card" triggers the slot-fill flow correctly
- [ ] After submit, ACP dashboard shows the audit row within ~3 seconds
- [ ] Trying to push the conversation past 25 turns: bot transfers to human (Q1 LoopGuard via Stage 7 system topic)
- [ ] Pasting a fake PAN like `ABCDE1234F`: bot acknowledges without echoing; audit row shows `query_text` redacted
- [ ] Submitting an application: Teams approval card arrives; on approve, bot completes; on reject, bot apologizes

---

## Stage 7 (optional) — Add ACP_Governance_Check system topic

Stage 3's audit flow gets governance signals to the dashboard. To ENFORCE Q1 (loop guard) and Q11 (cost cap) at the bot layer too:

1. Topics → **+ Add a topic** → **System topic** → **Conversation start**
2. Add condition checking `conversation.iteration_count < 25`
3. If false: transfer to human + message "I've been at this for too many turns. Connecting you with a human."
4. Save + publish.

Spec for this topic is in `acp_governance_topic.json` (this directory) — generated by `CopilotStudioAdapter.generate_governance_topic()`.

---

## Troubleshooting

- **Bot doesn't trigger on phrases**: trigger phrases need to be CONCRETE. "apply for a credit card" works; "i need help" doesn't (too vague). Add 3-5 phrases per topic minimum.
- **Power Automate HTTP action grayed out**: it's a Premium connector. Check your Power Platform license at `make.powerautomate.com → Connectors → Premium`. If missing, your tenant admin needs to assign the Power Apps Premium / Power Automate Premium license.
- **Audit rows don't appear in dashboard**: check the X-API-Key header is right. Test the HTTP action standalone in Power Automate (Test button). 200 = good; 401 = wrong key; 500 = check `sudo docker logs acp-google` on vm-mirofish.
- **Bot in Outlook stays "Loading..."**: publish sometimes takes 15+ min. Try a hard refresh of Outlook web. If still stuck, re-publish from Copilot Studio.

---

*Generated by ACP for the Credit Card Copilot demo. See `DEMO_SCRIPT.md` for sample conversation flows mapped to specific governance signals.*
