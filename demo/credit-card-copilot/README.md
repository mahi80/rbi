# Credit Card Copilot — Enterprise demo with Microsoft Copilot Studio + ACP Governance

A full-stack enterprise copilot demo: a **native Microsoft Copilot Studio bot** that lives in Outlook + Teams, with **every interaction governed and audited live by the ACP Governance Platform**.

This directory holds the artifacts you need to build it. No code runs here — everything lives in your tenant's Copilot Studio + Power Automate, plus the existing ACP dashboard at `dashboard.acpgovernance.com`.

## What you'll show in the demo

A customer chats with a credit-card assistant inside Outlook. The bot collects their info, recommends a card, asks the manager for approval via Teams, and submits the application. Side-by-side, the ACP dashboard lights up in real time showing every turn, every PII redaction, every loop-guard trip, every cost-cap warning — proving "your existing copilot, governed."

## Files in this directory

| File | What it's for | Audience |
|---|---|---|
| **[BUILD_GUIDE.md](BUILD_GUIDE.md)** | Step-by-step click-through to build the bot from scratch in 7 stages (~4-6 hours) | The person doing the build (you) |
| **[acp_governance_topic.json](acp_governance_topic.json)** | Conceptual spec for the ACP_Governance_Check system topic — used as a checklist while clicking through Stage 7 | Build reference |
| **[acp_audit_flow.json](acp_audit_flow.json)** | Conceptual spec for the ACP_Audit_Flow Power Automate flow — used as a checklist while clicking through Stage 3 | Build reference |
| **[DEMO_SCRIPT.md](DEMO_SCRIPT.md)** | 5 conversation flows mapped to specific governance signals, with the exact dashboard panels to point at mid-demo | The person running the demo |

## Quick start

1. Read [BUILD_GUIDE.md](BUILD_GUIDE.md) end-to-end first (~10 min) so you know what's coming.
2. Click through Stages 1 → 7 in order. Each stage is independently testable.
3. Once Stage 5 verifies (bot working in CS Test pane + dashboard showing audit rows), rehearse [DEMO_SCRIPT.md](DEMO_SCRIPT.md) flows 1-5 once before showing anyone.
4. Stage 6 publishes to Outlook + Teams — only do this after rehearsal.

## Architecture (one diagram)

```
       USER in Outlook / Teams chat
                │
                ▼  natural language
   ┌──────────────────────────────────────┐
   │  Microsoft Copilot Studio bot        │
   │  (lives in your ITC tenant)          │
   │                                      │
   │  Topics:  Apply / Servicing / Info   │
   │  System:  ACP_Governance_Check ←──── │ Q1 / Q6 enforced in-bot
   │  Entity:  PII Detected (regex)  ←─── │ Q8 / Q25 client-side mask
   └──────────────┬───────────────────────┘
                  │ on every tool call
                  ▼
   ┌──────────────────────────────────────┐
   │  Power Automate: ACP_Audit_Flow      │
   │   1. POST /api/audit/batch           │ ←── audit row to ACP
   │   2. (optional) Teams approval card  │ ←── Q6 manager-in-loop
   │   3. Return {audit_logged, approved} │
   └──────────────┬───────────────────────┘
                  │ HTTPS + X-API-Key
                  ▼
   ┌──────────────────────────────────────┐
   │  ACP Dashboard (vm-mirofish)         │
   │  https://dashboard.acpgovernance.com │
   │                                      │
   │  - Live activity log                 │
   │  - Audit chain integrity (Q1)        │
   │  - Mascot alerts on Q1/Q11 trips     │
   │  - Per-conversation cost tracking    │
   │  - Cross-agent leaderboard           │
   └──────────────────────────────────────┘
```

## What "governed" means here, concretely

| Control | What ACP enforces | Where it fires |
|---|---|---|
| **Q1 LoopGuard** | Conversation can't exceed 25 turns | In-bot via system topic; alerted on dashboard via mascot |
| **Q4 Tracing** | Every tool call audited to ACP | Power Automate flow → /api/audit/batch |
| **Q6 Approval gate** | Write actions (submit application, dispute) require Teams approval | Power Automate Teams approval card |
| **Q8/Q25 PII redaction** | PAN / Aadhaar masked in audit log | Bot regex topic + ACP-side redaction |
| **Q11 Cost cap** | Per-conversation token cost tracked, soft-warn at 80% | Audit rows accumulate; mascot triggers when budget breached |
| **Q1 Audit chain** | Every audit row hash-chained, RSA-signed checkpoints | Backend, automatic |

## Required tenant setup

- **Tenant**: `Information Tech Consultants` (ITC) — `2b32b1fa-7899-482e-a6de-be99c0ff5516`
- **Power Platform environment**: Default — `Default-2b32b1fa-7899-482e-a6de-be99c0ff5516`
- **Licenses needed**:
  - Microsoft 365 Copilot (Basic or Enterprise) — gives you Copilot Studio access
  - Power Automate Premium — for the HTTP connector in the audit flow
  - (Optional) Teams Premium — for nicer approval card UX
- **ACP dashboard access**: live at `dashboard.acpgovernance.com`. ACP_API_KEY in `/root/acp-google.env` on vm-mirofish.

## Costs (rough)

- M365 Copilot Enterprise: ~$30/user/month (already provisioned)
- Power Automate Premium: ~$15/user/month (verify in your tenant)
- ACP dashboard: free (your own deployment)
- Per-conversation runtime cost: ~$0.001 (audit POST + approval card if write action)

## Out of scope (deferred to v2)

- Real CIBIL/Experian credit bureau integration — demo uses deterministic mock scores
- SharePoint grounding for card product PDFs — could add via Copilot Studio's "Knowledge" tab
- Multi-language (Hindi for Indian banking customers)
- True streaming responses (Power Automate flows are turn-based)
- Cross-bot governance dashboard view (would need ACP enhancement for Copilot Studio agent type)

## Troubleshooting fast-path

See [BUILD_GUIDE.md § Troubleshooting](BUILD_GUIDE.md#troubleshooting) for the 4 most common failure modes and their fixes.

## Contact

This demo was scaffolded by ACP. The bot lives in your tenant — you own it. ACP provides the governance plumbing.

For governance-side questions: kmsb80@gmail.com (Mahendra).
For Copilot Studio-side questions: Microsoft Power Platform support in the M365 admin center.
