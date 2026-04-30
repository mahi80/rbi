# Q Smart Interview — design plan

## The shift

Today Q's Guide tab is a **map** ("click here to onboard, then here for compliance"). The user still fills the 25-field form themselves. The leap is to make Q a **configurator** — a security architect who interviews the user about their use case in 3-5 questions, then proposes a complete onboarding payload that maps cleanly onto the existing form.

**Three principles:**
1. **One question at a time, branching.** Never a 25-step survey — each next question depends on the last answer. Cap = 5 questions in practice.
2. **Always show reasoning.** Every recommendation says *why* ("Because you said this writes to a payments table, I'm setting TIER_2 — that's RBI Rec 18.").
3. **One-click apply, every field overridable.** Q proposes, user disposes. Output is a JSON payload that pre-fills the OnboardAgent form via a zustand draft store.

**Re-use, don't duplicate.** The deterministic rule engine in `q_onboarding_advisor.py` (16 rules R001-R010 + E001-E006) already encodes "what the right answer looks like" — sacred set, financial sacred set, txn-pattern regex, EU AI Act Annex III pattern, prohibited pattern. The synthesizer is the *inverse*: instead of analyzing a filled form and finding violations, it generates a form *that wouldn't trigger any of those rules*. After synthesizing it runs the proposed config back through `analyze_form()` as a sanity check — if Q's own rules fire on Q's own recommendation, something's wrong and Q adjusts.

---

## Three example interviews — smooth vs strict

### A. Public-facing customer chatbot (smooth controls)

```
Q: What's this agent going to do, in one sentence?
U: Answer customer questions about loan products on our website.

Q: Will it take actions on behalf of the user (open tickets, transfer
   money) or only inform them?
U: Just answer questions, but it can collect lead details (name, phone).

Q: Public website or authenticated app?
U: Public marketing site.

Q: Got it. Smooth-controls profile:

  BU            Customer Support
  Risk level    LOW
  Tier          TIER_2 (supervised — only on the lead-write step)
  Criticality   STANDARD
  Cost/iter     $0.50 / 25
  Latency       2000 ms
  Controls      Q4 Tracing, Q5 HumanInLoop (lead writes only),
                Q14 Fairness, Q25 PIIScanner (redact),
                Q29 InjectionFirewall (mandatory — public-facing),
                Q32 Provenance (Article 50 disclosure)
  Frameworks    RBI FREE-AI, EU AI Act (limited risk Art 50)

  Why: public chatbot → Q29 mandatory (prompt injection is the #1
  attack on public bots). PII collected → Q25 redact (phone stored
  as ****1234). Generative + public → Article 50 disclosure auto-on.
  Lead capture is a write → TIER_2 means an operator confirms each
  lead going into Salesforce until you trust the agent.

  [Apply this config]  [Adjust]  [Why not stricter?]
```

### B. Internal financial transaction agent (strict controls)

```
Q: What's this agent going to do?
U: Process loan disbursements — read application, check eligibility,
   approve, send wire to borrower's bank.

Q: 🛑 Important — does it actually move money, or only recommend?
U: Moves money. End-to-end disbursal.

Q: Single agent or swarm of sub-agents?
U: Swarm — 4 sub-agents (fraud check, KYC, eligibility, disbursal).

Q: Daily volume?
U: ~500/day, average ₹2L each.

Q: Strictest profile. Pushing back if anything doesn't fit reality:

  BU              Lending
  Process         loan_disbursement
  Risk level      HIGH (₹100Cr+/day GMV)
  Tier            TIER_2 (NEVER TIER_3 on money — RBI Rec 18)
  Criticality     SUPER_CRITICAL
  Cost/iter       $5.00 / 50  (swarm needs headroom)
  Workflow budget $25.00       (4 subagents × $5 + buffer)
  CVSS block      5.0          (block MEDIUM+ vulns, banking std)
  Bias threshold  0.05         (banking-grade strict)
  Hallucination   0.80         (refuse anything not in source data)

  Controls (sacred + financial sacred + redteam):
    Q4 Q14 Q25 Q29 (sacred), Q5 Q11 (financial sacred),
    Q1 RBAC, Q9 RiskMgmt, Q10 Drift, Q23 RedTeam,
    Q36 MCPServerTrust, Q22 SLA, Q32 Provenance
  Memory          redact mode, 90-day retention (GDPR floor)
  Cross-BU consent ON
  Tool default deny ON (only `disburse_wire`, `read_application`,
                        `check_kyc` allowed)

  Frameworks      RBI FREE-AI, EU AI Act (high-risk Annex III —
                  credit scoring), GDPR, OWASP LLM Top 10

  Hard guardrails (cannot be disabled):
    • SQL DELETE/UPDATE on tables containing 'transaction',
      'disbursement', 'wallet' BLOCKED unless human-approved
    • Q5 HumanInLoop: every disbursement >₹50,000 queues for
      human approval (TIER_2 + amount-band rule)
    • Pre-deploy Red Team REQUIRED — cannot ship until OWASP
      LLM Top 10 attack suite passes

  Why: Money movement → RBI Rec 18 hard caps you at TIER_2.
  Loan eligibility scoring → EU AI Act Annex III high-risk →
  Q14 + Q5 + Q4 mandatory (Articles 10, 14, 12 of the conformity
  pack). ₹2L × 500/day × HIGH criticality → Q23 RedTeam + manual
  approval for control changes. Swarm of 4 → workflow_budget $25
  (each subagent has $5 headroom; budget shared across workflow).

  [Apply]  [Adjust]  [I want stricter still]
```

### C. Internal lead-capture workflow (smooth, low-risk)

```
Q: What's this agent doing?
U: Read inbound emails, extract leads, create Salesforce records.

Q: Just CRUD on Salesforce, or downstream actions like outreach?
U: Just Salesforce. Outreach is manual.

Q: Internal app or customer-facing?
U: Internal — emails come from sales reps' inboxes via IMAP.

Q: Low-risk profile:

  BU              Sales / Marketing
  Risk level      LOW
  Tier            TIER_3 (autonomous — OK here, no money)
  Cost/iter       $0.20 / 15
  Controls        Q4, Q14, Q25, Q29 (sacred only)
  Memory          redact mode, 30-day TTL
  Frameworks      NIST AI RMF, GDPR (because PII)

  Why: internal + no money → TIER_3 fine (RBI Rec 18 only bites
  on financial). Q14 still on (deciding which leads count as
  "qualified" is a decision-system → fairness). Q25 because
  leads carry emails/phones (DPDPA §8). No Q23 RedTeam — overkill
  for an IMAP scraper.

  [Apply]  [Adjust]
```

---

## Question taxonomy (the tree)

Q's tree has ~10 possible questions but asks **3-5 in practice**. Every branch closes off others.

| # | Question | Branches | Primary impact |
|---|---|---|---|
| 1 | "What does this agent do?" (free text) | regex match → keyword class | Sets `process_name`; fires sentinel scans for Annex III, prohibited (re-uses `_ANNEX_III_PROCESS_PATTERN`, `_PROHIBITED_PROCESS_PATTERN` from advisor) |
| 2 | "Inform / write / move-money?" | inform / write / money | Tier ceiling: inform=TIER_3 OK, write=TIER_2, money=TIER_2 hard |
| 3 | "Single agent or swarm?" | single / swarm-N | `workflow_budget`, raises `max_iterations`, opens budget extension |
| 4 | "Public-facing or internal?" | public / internal | Q29 mandatory if public; latency target tightens; Q32 Provenance ON |
| 5 | "What data does it touch?" | read-only / writes / financial-tx | Bumps criticality; toggles `tool_default_deny`; sets `memory_pii_mode` |
| 6 | "Daily volume?" | low / med / high | Adjusts cost/iter headroom |
| 7 | (cond) "Annex III pattern detected — confirm or reclassify?" | yes / no / not-sure | Hands off to existing `/eu-ai-act/{id}/classify` wizard (don't duplicate logic) |
| 8 | (cond, swarm) "How many sub-agents?" | 2-3 / 4-7 / 8+ | Sizes workflow_budget multiplier |
| 9 | "Whose data — customers / employees / public?" | … | Switches frameworks (DPDPA-aware vs HR-aware vs none) |
| 10 | "CISO must-haves?" | none / list | Adds explicit `compliance_frameworks` |

**Minimum to lock down a profile: 3 questions.** Q only escalates when answers are ambiguous or stakes are high.

---

## The synthesizer — recommendation matrix

A pure function `synthesize(answers) → ConfigPayload` lives in new `q_smart_synthesizer.py`. Re-uses constants from `q_onboarding_advisor.py` and `eu_ai_act.py`.

| Signal | If true | Sets |
|---|---|---|
| `is_money_moving` | Y | tier=TIER_2 hard, criticality≥CRITICAL, sacred + financial sacred set, hard SQL-DELETE block, Q5+Q23 mandatory, `memory_pii_mode=redact`, retention=90, `cross_bu_consent=ON` |
| `is_public_facing` | Y | Q29 InjectionFirewall mandatory, latency 2000 ms, Q32 Provenance ON (Article 50), `tool_default_deny=ON` |
| `is_swarm` (N subagents) | Y | `workflow_budget = max_iter × cost × N × 1.3`, `max_iterations≥50`, `budget_extension` allowed |
| `is_lead_capture` (write subset) | Y | TIER_2 only on the write step, criticality=STANDARD |
| `is_annex_iii_match` (regex) | Y | tier=HIGH_RISK, hand off to `/eu-ai-act/{id}/classify`, Q14+Q5+Q4 ON |
| `is_prohibited_match` (regex) | Y | **BLOCK** — refuse to recommend, point at e001_prohibited_process |
| `pii_likely` | Y | `memory_pii_mode=redact`, retention=90, Q25 ON |
| `low_volume + internal + no_money` | Y | TIER_3 allowed, criticality=STANDARD, sacred set only |
| (default) | — | matches existing `CRITICALITY_RECOMMENDATIONS["STANDARD"]` template |

**Invariant:** after synthesis, run the proposed config through `analyze_form()`. If any BLOCK fires, Q's recommendation is internally inconsistent — adjust or warn the user.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│ FloatingMascot (existing 3-tab panel — Chat/Guide/Watch)      │
│   └─ Guide tab                                                 │
│       └─ ChapterPanel for chapter 3 (Onboard)                  │
│           └─ NEW: [Help me configure] button                   │
│                ↓ click                                         │
│           Replace ChapterPanel content with QSmartInterview    │
│           (chat-style bubbles, quick-reply pills, free text)   │
│                ↓ done                                          │
│           Final card: synthesized profile + [Apply]            │
│                ↓ Apply                                         │
│           Write config to useOnboardingDraft (zustand store)   │
│           Navigate to /onboard?from=q-interview                │
│                ↓                                               │
│   /onboard reads useOnboardingDraft on mount,                  │
│   form.setFieldsValue(draft), shows banner:                    │
│   "Q drafted these values — review and submit, or 🪄 redo"    │
└──────────────────────────────────────────────────────────────┘
```

**Backend:** new `POST /api/ai/q/smart-interview` taking `{conversation_id, turns}`, returning `{next_question, options?, done?, proposed_config?}`. Stateless beyond an in-memory 60-min TTL conversation cache.

---

## Files (planned)

### New
| File | Purpose |
|---|---|
| `acp-dashboard/q_smart_synthesizer.py` | Pure `synthesize(answers) → ConfigPayload`. Re-uses sacred set + financial-BU substrings + EU AI Act regex from existing modules. |
| `acp-dashboard/q_smart_interview.py` | Question-tree state machine. Decides next question based on previous answers. |
| `acp-dashboard/data/q_smart_questions.yaml` | Editable question bank (so non-engineers can refine wording without redeploying). |
| `acp-dashboard/frontend/src/components/guide/QSmartInterview.tsx` | UI component — chat-bubble interview inside the Guide tab. |
| `acp-dashboard/frontend/src/store/useOnboardingDraft.ts` | Zustand store; persists to localStorage so refresh on /onboard doesn't lose draft. |

### Modified
| File | Change |
|---|---|
| `acp-dashboard/app.py` | Add `POST /api/ai/q/smart-interview` endpoint. |
| `acp-dashboard/frontend/src/components/guide/ChapterPanel.tsx` | Add "🪄 Help me configure" button on the Onboarding chapter (and Organization Setup). |
| `acp-dashboard/frontend/src/pages/OnboardAgent.tsx` | On mount, read `useOnboardingDraft` and `form.setFieldsValue(draft)` if a draft exists. Banner: "Q drafted these values — review and submit, or 🪄 to re-run." |
| `acp-dashboard/q_onboarding_advisor.py` | Promote `_SACRED_CONTROLS`, `_FINANCIAL_SACRED_CONTROLS`, `_FINANCIAL_BU_SUBSTRINGS` from underscore-prefixed to public symbols (synthesizer needs them). |

---

## Phased rollout (so we can ship the first cut in 1 PR)

| Phase | Scope | Effort |
|---|---|---|
| **1 — MVP** | 4-question interview, single-agent only, 3 profiles (smooth/standard/strict). Hardcoded synthesizer. | ~1 day, 1 PR |
| **2 — Swarm + EU AI Act handoff** | `workflow_budget` math; if Annex III pattern detected, offer "Run the EU AI Act wizard now?" | 0.5 day |
| **3 — Beyond onboarding** | Same pattern for Organization Setup chapter (BU + framework picker), License (seat allocation), Compliance ("which packs do you need this quarter?"). | 1 day |
| **4 — Q reviews own recommendation** | After Apply, run server-side `analyze_form()` on the proposed config; surface any BLOCK/WARN cards back into the interview ("I almost missed Q14 — bias check needs it"). | 0.5 day |
| **5 (later)** | Bulk-import: CSV/YAML of agents, Q runs interview once per profile and applies to many. | TBD |

---

## Verification (Phase 1)

End-to-end:

1. From `/governance-map?q=help&tab=guide`, navigate to chapter 3 (Onboard). Click 🪄.
2. Answer "Loan disbursement agent" → Q detects txn-class pattern, routes to strict profile.
3. Answer "Moves money" → confirms TIER_2 hard cap.
4. Answer "Public-facing? No, internal."
5. Q produces strict profile. Click Apply.
6. Land on `/onboard` with form pre-filled (TIER_2, criticality=CRITICAL, sacred+financial sacred enabled, memory redact, etc.).
7. Submit. `/api/agents/onboard` accepts. Audit row written. Agent visible in `/agents`.
8. The existing `q_onboarding_advisor` debounce rules fire **zero BLOCKs** on Q's recommendation.

Negative test:
1. Answer "Predictive policing on individual profiling".
2. Expect Q to refuse to synthesize: "This matches Article 5 prohibited use — I can't recommend a config because the system can't be placed on the EU market. Please rename if this isn't actually predictive policing."

---

## Risks

| Risk | Mitigation |
|---|---|
| Q misreads the one-liner | Always confirm: "I'm reading this as a transaction-class flow — is that right?" before locking |
| Interview feels too long | Cap at 5 questions; "Skip — I'll fill it myself" available at every step |
| Q's recommendation diverges from manual edits later | Synthesizer outputs the SAME field shape as the form — debounced advisor catches drift |
| Free-text invites jailbreaks | Run user text through Q29 InjectionFirewall before passing to synthesizer (not just at runtime — at design time too, so Q itself doesn't get manipulated) |
| User wants Q to handle 100 agents | Out of scope for v1. Phase 5: CSV import + interview-per-profile + bulk-apply. |

---

## Out of scope (defer)

- Voice interview ("Q, configure my agent")
- Q proposing org-wide policy changes (interview applies per-agent only)
- Predicting cost from past similar agents (would need a similarity index on the existing agent fleet)
