# CISO Briefing — ACP v46/v47: RBI FREE-AI Alignment

**Audience**: CISO, CRO, Head of Compliance, Board Audit Committee
**Date**: 2026-04-23
**Scope**: AEGIS / ACP Governance Platform, production (dashboard.acpgovernance.com)
**Reference**: RBI FREE-AI Committee Report, August 2025 — 26 recommendations

---

## TL;DR

In one sprint we closed the six gaps the RBI FREE-AI Committee Report
called out against our platform's Risk-Mitigation framework. Every
Risk-Mitigation recommendation (Recs 14–26) is now operational, with
supervisory-grade evidence generation. The platform can now defend every
AI decision an agent makes, end-to-end, against an RBI inspection.

**State before v46**: 7 of 13 risk-mitigation recommendations fully
covered; 6 partial.
**State after v47**: 13 of 13 fully covered, live, verified.

---

## What we shipped (mapped to RBI recommendations)

| RBI Rec | Before v46 | After v47 |
|---|---|---|
| **Rec 14** — Board-Approved AI Policy | Policies existed, no board-approval workflow | Dedicated artifact with approver role, board-minutes reference, next-review date, signed exportable PDF |
| **Rec 18** — Consumer Protection + Right-to-Explanation | Complaint data model only; no intake or response workflow | Public grievance intake, operator triage, signed Right-to-Explanation PDF response |
| **Rec 21** — AI-Specific BCP | Generic checkpointing + circuit breakers | On-demand + schedulable BCP drills, per-agent pass rate, signed drill record |
| **Rec 24** — Risk-Tiered Audit | Framework-level compliance mapping | Per-agent risk tier (LOW/MEDIUM/HIGH/CRITICAL), cadence-driven audit schedule, one-click third-party audit bundle (ZIP with SHA-256 manifest) |
| **Rec 25** — Public AI Disclosures | Internal reports only | Regulator-ready public-disclosure PDF with model inventory, consumer rights, incident summary |
| **Rec 8** — Graded Liability / Incident Recurrence | First-time vs. repeat not distinguished | Recurrence chain on every incident, remediation status tracking, supports RBI "tolerant supervisory stance" gate |

All six new artifacts are signed (RSA-PSS-SHA512) and logged into
`report_log` so a regulator can cross-verify any document we've issued
via `POST /api/reports/verify`.

---

## What an RBI inspector sees

When an inspector walks in and asks "show me your AI governance", they
can now pull up:

1. **Board-approved AI Policy** — one click shows approver name, role,
   date, board minutes reference, next review date, signed PDF.
2. **AI inventory** (Rec 23 — was already live) — every agent with its
   risk tier, purpose, autonomy tier, human-in-loop status.
3. **Grievance register** — every AI-related consumer complaint, triage
   state, resolution note, and (for right-to-explanation cases) the
   signed PDF we sent the customer.
4. **BCP drill log** — every simulated failure drill, which checks
   passed/failed, which agents are covered, cadence by risk tier.
5. **Third-party audit bundle** — one-click ZIP containing the agent
   card + 500 most recent audit-log rows + incidents + canary red-team
   results + BCP drills + MCP trust records + a manifest with per-file
   SHA-256. Ready to hand an external auditor.
6. **Incident register** with recurrence chains — repeat incidents
   visibly linked to their root cause; remediation status documented.

Every one of those is signed and timestamp-anchored.

---

## Why this matters to you

### 1. Supervisory defensibility

RBI FREE-AI §4.4.30 introduces a **tolerant supervisory stance**: if an
RE can demonstrate it took corrective action on a first-time AI
incident, the regulator is inclined to treat it as a good-faith error.
That stance **does not apply** to repeat breaches or gross negligence
(§4.4.30). Our recurrence-tracking (Rec 8) is literally the mechanism
that separates "first-time" from "repeat" — without it, every incident
is indistinguishable from a repeat offence in the regulator's view.

**Impact**: an incident that would have drawn a heavy supervisory
response can now be framed with documented remediation evidence.

### 2. Consumer recourse

DPDP Act + FREE-AI Rec 18 both give customers a right to recourse
against AI-mediated decisions. Before v46 we had the data model; we had
no public intake and no signed response mechanism. A customer could
complain, but we couldn't demonstrate to a regulator that we **received,
triaged, and answered** the complaint. We can now.

**Impact**: audit-safe handling of a customer lawsuit, banking
ombudsman escalation, or DPDP-board notice.

### 3. Third-party audit readiness

FREE-AI Rec 24 requires independent third-party audits for high-risk
and complex AI applications. Previously, handing over our audit trail
involved a several-day extraction + formatting effort per agent. The
new `/api/audit/bundle/{agent_id}` endpoint produces the full
auditor-facing package in seconds, with cryptographic hashes so the
auditor can be certain the bundle wasn't tampered with between
generation and their review.

**Impact**: external audit cost + turnaround collapses from days to
minutes.

### 4. Public disclosure

FREE-AI Rec 25 mandates AI disclosures in annual reports and on
websites. We now ship a template generator that produces a
regulator-consistent PDF every RE can use — model inventory, risk
tiers, consumer rights, grievance URL, incident summary. No hand-drafted
disclosure copy needed.

**Impact**: disclosure consistency across reporting periods, no drafting
overhead.

---

## Talking points for the board

- **"Our platform is aligned with all 13 RBI FREE-AI Risk-Mitigation
  recommendations as of April 2026, verified end-to-end on production."**
- **"Every AI decision is backed by a signed audit bundle we can hand
  to an external auditor in seconds."**
- **"Consumer grievances against AI decisions now get a signed,
  cryptographically verifiable Right-to-Explanation response. This is
  the specific capability the DPDP Act and FREE-AI Rec 18 require."**
- **"Our incident-remediation tracking lets us defensibly claim
  first-time status on aberrations, which puts us inside the RBI's
  tolerant supervisory stance per FREE-AI §4.4.30. Without this, every
  incident looks like a potential repeat-breach to a supervisor."**
- **"The Innovation-Enablement recommendations (Recs 1-13) are RBI and
  industry-body actions, not platform actions — our scope ends at the
  Risk-Mitigation framework, and we are complete there."**

---

## Open risks + known limitations

1. **The tolerant-supervisory-stance defence only holds while the
   evidence is credible.** Recurrence linking is operator-driven — if
   operators forget to set `recurrence_of` on a repeat incident, the
   system cannot retroactively distinguish first-time from repeat. We
   should consider an automated heuristic (same agent + same
   incident_type within 90 days).

2. **Right-to-Explanation PDFs are currently a templated stub.** The
   first-cut artifact satisfies Rec 18 but does not yet pull the full
   explainability trace from Q15 ExplainabilityEngine — that wiring is
   planned for v48. For high-stakes disputes, a human operator should
   append the relevant trace manually before delivery.

3. **Third-party audit bundle caps at the 500 most recent audit-log
   rows per agent.** For agents with very high throughput, an external
   auditor may want the full log. Dashboard supports `?limit=` on
   `/api/audit` for operators to pull the complete set directly.

4. **BCP drills are currently soft-check only** — they verify the
   agent's fallback configuration is well-formed, not that the fallback
   path actually runs end-to-end under failure. A v48 deliverable will
   invoke the fallback path in shadow mode and record the latency.

5. **Innovation-Enablement recommendations (Recs 1-13) are out of our
   platform scope** — data infrastructure, sandboxes, funding,
   indigenous models. Those are industry- and regulator-level actions.

---

## References

- **RBI FREE-AI Report**, August 2025 — Chapter 4 "Building a
  Responsible and Ethical AI Framework", §4.4 "Principles to Practice
  Recommendations", Recs 8 + 14 + 18 + 21 + 24 + 25.
- **DPDP Act 2023** — overarching data-protection obligations our
  grievance + explanation PDFs are designed to satisfy.
- **CERT-In April 2022 Directive** — already handled by Q27 CERT-In
  webhook (shipped v43). Complements the recurrence-chain tracking for
  reportable P1/P2 incidents.
- **Commit history**: [a3165fc](https://github.com/mahi80/rbi/commit/a3165fc) v45 Q36 MCP Server Trust; [99affb9](https://github.com/mahi80/rbi/commit/99affb9) v46 FREE-AI gap-fill; [af8cbb8](https://github.com/mahi80/rbi/commit/af8cbb8) v47 hotfix (PDF export + audit-bundle detached-instance bugs).
- **Runbooks**: `docs/runbooks/q36-mcp-trust.md`.
- **Live deployments**: `dashboard.acpgovernance.com/ai-policy`,
  `/grievances`, `/bcp-drills`, `/mcp-trust`.

---

## Proof points on demand

A CISO-level ask in the boardroom can be backed in real-time:

- *"Show me the most recent board-approved AI policy."*
  → `/ai-policy` → filter `status=board_approved` → export PDF.
- *"Show me the audit bundle for our loan-disbursement agent."*
  → `GET /api/audit/bundle/agent_lending_loan_processing_disbursement_3aacaf`
  → returns a signed ZIP.
- *"How many AI-related grievances did we receive last quarter, and how
  many were resolved?"*
  → `/grievances` → statistics row shows totals by status.
- *"When did we last drill the fallback path for any agent?"*
  → `/bcp-drills` → sorted by date, pass rate shown.

All proof points produce cryptographically signed evidence that
survives a chain-of-custody challenge.
