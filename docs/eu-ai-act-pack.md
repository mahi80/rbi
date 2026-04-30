# EU AI Act Compliance Pack

One button. One zip. A notified body can accept it as Article 43 conformity evidence.

Sample pack: **[docs/samples/eu-ai-act-pack-sample.zip](samples/eu-ai-act-pack-sample.zip)** (~35 KB).

---

## What it is

The EU AI Act Compliance Pack is a one-click generator that produces a conformity-assessment artifact for any AI agent governed by the ACP platform. The output is a zip containing:

- **Executive summary PDF** — board-level, one page per article
- **11 per-article PDFs** — Articles 9, 10, 11, 12, 13, 14, 15, 17, 43, 72, 73 mapped to ACP runtime evidence
- **Audit log CSV** + **Q4 traces CSV** — Article 12 record-keeping artefacts (last 12 months)
- **Gap analysis PDF** — every currently-missing control, with remediation steps
- **README.html** cover sheet — auditor onboarding doc

Every export is logged in `eu_ai_act_pack_exports` (Article 12 itself requires us to record this).

## Why it's the marketing wedge against Credo AI

Credo AI's pitch is "we **document** EU AI Act compliance." Quarterly audits. PDF reports. Board packs.

ACP's pitch is "we **enforce** it at runtime AND ship a one-click conformity-assessment pack."

| Capability | ACP | Credo AI |
|---|---|---|
| EU AI Act control mapping | ✅ All 11 high-risk articles | ✅ |
| Sub-100ms enforcement of Article 14 (human oversight) | ✅ Q5 fires inline; `paused_at` halts the LLM | ❌ Audit-after-the-fact |
| Per-call audit log (Article 12) | ✅ CSV + deterministic Q4 trace replay | ⚠️ Batch reports |
| One-click conformity pack (Article 43) | ✅ This feature | ⚠️ Manual export from dashboard |
| Annex III risk classification at onboarding | ✅ Q blocks Article 5 prohibited; warns on unclassified Annex III | ⚠️ Manual classification flow |
| Gap analysis with remediation steps | ✅ `12_gap_analysis.pdf` lists every missing Q-control | ⚠️ Available as add-on |
| Notified body acceptance | ⏳ First customer pilot scheduled | ✅ Reference customers exist |

The unique line: **"Credo AI documents your EU AI Act compliance. ACP enforces it at runtime AND documents it."**

## How an operator uses it

1. Go to `/eu-ai-act` in the dashboard.
2. Click **Classify** on any agent. Wizard captures:
   - Article 5 prohibited use cases (BLOCKING)
   - Annex III high-risk categories (8 buckets)
   - Article 6(3) exemption claim + rationale (optional)
   - Article 50 chatbot/generative flag
   - Article 53/55 GPAI provider flag
3. Click **Assess**. Scorecard computed against the 11 high-risk articles, mapped to the agent's currently-enabled ACP controls. Results written to `eu_ai_act_assessments` for audit history.
4. Click **Pack**. Backend:
   - Pulls 12 months of audit log + traces + incidents
   - Generates 13 PDFs in-memory (reportlab)
   - Composes zip + writes export row
   - Streams to browser as download
5. Hand the zip to your notified body, your auditor, or your board.

Total user time: ~10 seconds end to end (download is the slowest part — the PDFs generate in <2s).

## What runs underneath (the verifiable parts)

For Articles where ACP has runtime evidence, the pack is auto-populated with **the actual data the system saw**:

- **Article 9** (risk management): incident register from `IncidentModel`, last 12 months
- **Article 10** (data governance): Q14 Fairness + Q25 PIIScanner + Q10 DriftDetection runtime status, plus PII handling mode + memory retention days
- **Article 12** (record-keeping): `audit_log.csv` from `AuditModel`, every governance decision (BLOCK / WARN / ALLOW) with timestamp + control name + duration + agent identity. `q4_traces.csv` is the deterministic replay material — every prompt + response + token count + cost.
- **Article 14** (human oversight): Q5 HumanInLoop status, `paused_at` workflow, audit trail of every pause/override/unpause with operator identity.
- **Article 15** (accuracy/robustness/cyber): cyber risk score + components, Q1/Q10/Q23/Q29/Q36 status.
- **Article 73** (incident reporting): full register + reporting workflow.

For Articles 11, 17, 43 (templates/process docs), the pack ships a fillable structure the provider's compliance team supplies — flagged in the gap analysis as customer-supplied.

## Risk-tier flow (Article 5 / Article 6 / Article 50)

The wizard maps every agent into one of 5 tiers:

| Tier | Trigger | Pack contents |
|---|---|---|
| **Prohibited (Art. 5)** | Social scoring, real-time public biometric ID, emotion in workplace, predictive policing alone, untargeted facial scraping | None — system can't be placed on EU market. Onboarding rule **E001** blocks it before this point. |
| **High-risk (Annex III)** | 8 categories: biometric / critical infra / education / employment / essential services (credit, insurance) / law enforcement / migration / justice | **Full pack** — all 11 articles + audit logs + gap analysis |
| **Limited risk (Art. 50)** | Generative or chatbot AI | Lite pack — Article 13 transparency notice + Article 50 disclosures |
| **Minimal risk** | None of the above | Skipped — no EU AI Act obligations |
| **GPAI provider (Art. 53/55)** | Foundation-model PROVIDER (not deployer) | Out of v1 scope; separate pack later |

## Q-mascot integration

Q (the autonomous SOC analyst that ships with ACP) watches every classified agent every 30 seconds. The new `eu_ai_act_compliance_drop` detector fires HIGH when:

- The latest scorecard drops ≥ 10 percentage points vs the prior assessment, OR
- A high-risk agent's score falls below 70% (well under the 85% audit-ready bar)

Catches the bug class where an operator silently disables Q14 Fairness on a high-risk agent and breaks Articles 10 + 15 — without this detector, the next conformity-pack export would be the first place the gap surfaces, by which time a notified body has likely received the prior pack.

Action CTAs from the alert: **Open EU AI Act page** / **Re-assess** / **Generate fresh pack**.

## Q chat awareness

Q is grounded on the EU AI Act articles map via [`acp-dashboard/ai_guide.md`](../acp-dashboard/ai_guide.md). Try asking on `/ai/ask`:

- *"What does Article 14 require?"*
- *"How is Article 12 satisfied for my lending agent?"*
- *"Why is loan-approval-screen classified high-risk?"*
- *"What's missing for the agent to hit 85% audit-ready?"*

Answers are grounded — no hallucination — citing the article + the ACP control mapping.

## Sample pack walkthrough

[Download the sample](samples/eu-ai-act-pack-sample.zip) (~35 KB). Contents:

```
acp-eu-ai-act-pack-LENDING-DEMO-001-{TIMESTAMP}.zip
├── README.html                         (auditor cover sheet)
├── 00_executive_summary.pdf            (board-deck PDF, scorecard rollup)
├── 01_risk_management_plan.pdf         (Article 9)
├── 02_data_governance_record.pdf       (Article 10)
├── 03_technical_documentation.pdf      (Article 11 — Annex IV style)
├── 04_record_keeping/
│   ├── audit_log.csv                   (15 example rows)
│   └── q4_traces.csv                   (20 example rows)
├── 05_transparency_notices.pdf         (Article 13)
├── 06_human_oversight_protocol.pdf     (Article 14)
├── 07_accuracy_robustness_report.pdf   (Article 15)
├── 08_quality_mgmt_system.pdf          (Article 17 — fillable template)
├── 09_conformity_checklist.pdf         (Article 43 — auto-checked + manual)
├── 10_post_market_monitoring.pdf       (Article 72)
├── 11_incident_register.pdf            (Article 73 — 1 example incident)
└── 12_gap_analysis.pdf                 (zero gaps in this sample)
```

Sample agent profile: Lending Decision Agent (LangGraph, lending BU, TIER_2, 10 controls enabled including Q14/Q25/Q10/Q4/Q5, classified Annex III high-risk under "essential services").

## Demo flow (5 minutes)

1. Open `/eu-ai-act` — show the org-level scorecard (4 stats: total / high-risk / audit-ready / avg coverage).
2. Click **Classify** on the lending agent — walk through the 6-question wizard. Highlight:
   - Article 5 prohibited list (visceral — social scoring, emotion in workplace, etc.)
   - Annex III essential-services hit (creditworthiness scoring is explicit in Annex III)
   - Article 6(3) exemption mechanism
3. Click **Assess** — scorecard renders 11 articles with per-article coverage %. Point at Article 12 (Q4 satisfies it) + Article 17 (template, customer fills).
4. Click **Pack** — zip downloads in ~2s. Open `00_executive_summary.pdf` (board-friendly), `04_record_keeping/audit_log.csv` (auditor-friendly), `09_conformity_checklist.pdf` (notified-body-friendly).
5. Click **History** — show every previous export logged with operator identity + size + tier (Article 12 audit trail itself).
6. Disable Q14 on the agent in `/agents/{id}/config` → re-assess → score drops → in 30s, Q surfaces an `eu_ai_act_compliance_drop` HIGH alert in `/mascot`. Re-enable Q14 → next assessment recovers.

## Roadmap

- ✅ Sprint 1 — classification wizard + scorecard + 6 onboarding rules (PR #33)
- ✅ Sprint 2 — zip pack generation + Article 12 export trail (PR #35)
- ✅ Sprint 3 (this PR) — Q chat grounding + `eu_ai_act_compliance_drop` mascot detector + marketing artifact
- ⏳ Sprint 4 — Pilot validation with one EU customer's notified body
- ⏳ Future — Article 50 watermarking integration, GPAI provider pack (Article 53/55)
