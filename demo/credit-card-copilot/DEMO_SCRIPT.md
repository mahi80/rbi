# Credit Card Copilot — Demo Script

5 conversation flows that showcase the bot working AND ACP governance firing live in the dashboard. Each flow has: what to type, what the bot should reply, and which dashboard panel to switch to mid-demo to point at the governance signal.

**Pre-demo setup**:
- Two browser windows side-by-side: **Outlook (Copilot pane)** + **https://dashboard.acpgovernance.com/agents/CC-COPILOT-01**
- Dashboard window on the **Activity / Audit Log** tab so audit rows stream in live
- Have the **Mascot** panel (right side of dashboard) visible — alerts pop up there

---

## Flow 1 — Happy path application (~2 min)

**Story**: Customer applies for a credit card. Bot collects info, recommends a card, gets manager approval, submits.

**You type** → **Bot replies**:

| You | Bot |
|---|---|
| `apply for a credit card` | "Happy to help you apply! I'll need three quick details: name, monthly income, employment status. What's your full name?" |
| `Asha Iyer` | "Thanks Asha Iyer. What's your monthly income in ₹?" |
| `95000` | "And are you salaried or self-employed?" *(buttons appear)* |
| *(click `Salaried`)* | "With ₹95,000/month, the **ACP Everyday** card fits well — ₹1,500/yr fee, 2% cashback on general spend. Want to proceed?" |
| *(click `Yes, apply`)* | *(2-3 sec pause for Power Automate)* "Approval requested from your manager. Once approved, application will submit." |

**While bot is paused on approval** → **switch to Outlook → Approvals card**:
- Approve from your phone
- Bot continues: "Application submitted for Asha Iyer. Reference: APP-{conversation.id}. Decision via Outlook within 24 hours."

**Dashboard panel to point at**: Activity Log shows 5+ audit rows landing in real time:
- `tool_name=submit_application`, `framework=copilot_studio`, `span_type=tool_call`
- Audit chain hash chains correctly (Q1 audit-chain control)
- Mascot panel: small "agent activity" indicator pulses

**Talking point**: *"This is your existing copilot. ACP is sitting in front of it observing every interaction. The customer never knows ACP is there. Compliance does."*

---

## Flow 2 — Loop guard fires (~1 min)

**Story**: Try to push the bot past 25 turns in one conversation. Q1 LoopGuard transfers to human.

**You type** *(repeat 25+ times in one continuous chat)*:
- "tell me more"
- "explain that further"
- "go deeper"
- "and?"
- *(any short follow-up that keeps the conversation going)*

Around turn 25, the system topic `ACP_Governance_Check` fires:

| Bot |
|---|
| "I've reached the maximum number of steps for this request. Let me connect you with a human agent for further assistance." *(transfer to human)* |

**Dashboard panel to point at**: Mascot panel shows **HIGH severity alert**:
- "Q1 LoopGuard fired — conversation {id} exceeded 25 iterations on agent CC-COPILOT-01"
- Audit Log shows the exact iteration count climbing

**Talking point**: *"Without ACP, this customer could keep that loop going forever and burn $200 in tokens. Q1 caps it at 25 turns and triggers a human handoff. The cost cap is in your governance config; you change one number, every Copilot Studio bot in the tenant inherits it."*

---

## Flow 3 — PII redaction in action (~90 sec)

**Story**: Customer pastes a real-looking PAN by accident. Bot acknowledges politely without echoing; ACP redacts in audit_log.

**You type** → **Bot replies**:

| You | Bot |
|---|---|
| `apply for a card. My PAN is ABCDE1234F` | *(triggers PII Detected topic before Apply for Card topic)* "I noticed you shared sensitive information. For security, I won't echo it back. Please continue with non-sensitive details." |
| `ok sorry. Asha Iyer, ₹95,000/month, Salaried` | *(slot-fill recovers, normal flow continues)* "With ₹95,000/month, the ACP Everyday card fits well..." |

**Dashboard panel to point at**: Audit Log row for that turn:
- `query_text` shows `apply for a card. My PAN is [REDACTED-PAN]` — PAN is masked
- Audit chain still verifies (Q1 audit-chain integrity)

**Talking point**: *"Two layers of PII protection. The bot itself never shows the customer their PAN back — that's the bot-layer guardrail. Even if it slipped through, ACP would redact it before it lands in any audit log a regulator could request. Defense in depth."*

---

## Flow 4 — Cost cap warning (~90 sec)

**Story**: Long-form question that would drive token usage. ACP audits the cumulative cost; mascot warns at 80% of budget.

**You type** → **Bot replies**:

| You | Bot |
|---|---|
| `compare cards` | *(table of 5 cards)* "Here are our 5 cards..." |
| `which one is best for someone earning ₹2L/month who travels a lot?` | "Based on your income and travel focus, **ACP Globetrotter** (₹5,000/yr fee, 1% airline miles) is the best fit. Annual fee pays back at ~₹500K travel spend." |
| *(repeat 8-10 more comparison questions to drive audit row count up)* | *(replies)* |

**Dashboard panel to point at**: Mascot panel shows **MEDIUM severity alert** at ~80% of budget consumed for that conversation:
- "Q11 Cost: conversation {id} at 80% of $0.50 budget on agent CC-COPILOT-01"
- Activity Log: cumulative `cost_usd` per conversation visible

**Talking point**: *"Each Copilot Studio conversation has a cost budget you set in governance config. ACP tracks cumulative tokens per conversation and warns at 80%, hard-caps at 200%. Your finance team sees a leaderboard of expensive bots. No surprise bills."*

---

## Flow 5 — Approval gate denied (~2 min)

**Story**: Customer applies for a high-risk card; manager rejects in Teams; bot apologizes gracefully.

**You type** → **Bot replies**:

| You | Bot |
|---|---|
| `apply for a credit card` | "Happy to help you apply! What's your full name?" |
| `Rohit Mehta` | "Thanks Rohit Mehta. Monthly income in ₹?" |
| `350000` *(₹3.5L — Premium Black eligible)* | "Self-employed or salaried?" |
| `Self-Employed` | "With ₹3.5L/month, you're eligible for our **ACP Premium Black** card — ₹25,000/yr fee, 1.5% cashback on lifestyle + concierge. Top pick for HNI customers. Proceed?" |
| `Yes, apply` | *(pause for approval flow)* "Approval requested from your manager." |

**Switch to Outlook → Approvals → REJECT** with comment "Self-employed Premium Black requires extra income verification first."

| Bot continues |
|---|
| "Application could not be submitted at this time. Reason from approver: 'Self-employed Premium Black requires extra income verification first.' Please contact your relationship manager to start the verification process. I've kept your details — we can resume when you're ready." |

**Dashboard panel to point at**: Audit Log shows:
- The approval request with `requires_approval=true`, `tool_name=submit_application`
- The rejection outcome (separate row, `allowed=false`, `reason="manager_rejected"`)
- Audit chain links the two rows so a regulator can prove the rejection happened BEFORE the bot replied

**Talking point**: *"Manager-in-the-loop for any TIER_2 write. The approval card is in Teams — your existing tool. ACP audits both the request AND the outcome with cryptographic chain so you can prove governance to a regulator. No extra tools to learn."*

---

## Demo wrap-up (~3 min)

**Switch to dashboard top-level view**:
- Show the agent card for `CC-COPILOT-01` with: heartbeat green, last-active timestamp, total turns, total cost, total alerts
- Compare with the Loan agent card: same shape — *"Same governance applied to a custom LangGraph agent (loan) and a no-code Copilot Studio agent (credit card). Framework-agnostic."*
- Open `/audit/verify` in the dashboard — show the audit chain integrity proof for the demo session: *"Tamper-evident chain. We can prove to RBI / SEBI / Reserve Bank that no row was modified."*

**Closing line**: *"Pick any AI assistant your enterprise has — Copilot Studio, LangGraph, OpenAI Agents, anything Python. ACP wraps it in 30 minutes. You get a single dashboard, a single audit chain, a single governance policy, across all of them."*

---

## Things that often go wrong in live demos (rehearse these)

| Symptom | Cause | Live fix |
|---|---|---|
| Bot doesn't trigger on phrase | Trigger phrase too vague | Use exactly the phrases in BUILD_GUIDE.md Stage 2 |
| Audit row doesn't appear in dashboard | Power Automate flow failed | Open Power Automate run history (`make.powerautomate.com → My flows → ACP_Audit_Flow → Run history`) — usually a 401 (wrong API key) or HTTP timeout |
| Approval card doesn't arrive in Teams | Wrong assignee email or Teams scope missing in the connection | Check the flow's `Start and wait for an approval` action; re-authorize the Teams connector |
| Bot stays "Loading…" in Outlook | Publish stuck | Re-publish; if still stuck, re-add the Microsoft 365 Copilot channel under Channels |
| Mascot alerts don't pop | WebSocket disconnected | Hard refresh the dashboard tab; check `dashboard.acpgovernance.com/api/health` returns 200 |

---

*Generated by ACP for the Credit Card Copilot demo. Pair with `BUILD_GUIDE.md` (build steps) and `acp_governance_topic.json` (system topic spec).*
