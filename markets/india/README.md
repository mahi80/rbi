# India operator playbook

[**operator-playbook-india.docx**](operator-playbook-india.docx) — full 14-section playbook for operating AEGIS / ACP under Indian regulation.

## Headline configuration

- **Jurisdiction:** `IN`
- **Frameworks enabled:** RBI FREE-AI · NIST AI RMF · OWASP-LLM · ISO 42001
- **Always-on controls:** Q14 Fairness · Q19 Consent · Q25 PII (DPDPA) · Q26 Residency (IN) · Q31 Memory · Q32 Provenance · Q29 Injection
- **Sacred set:** Q14 (financial BUs) + Q25 + Q29 + Q13 + Q28
- **Hard prereqs:** AI Policy with Board sign-off · BU jurisdiction = IN · Q19 enabled before any PII tool
- **Currency for risk quantification:** ₹ (INR)
- **Residency:** India only — Mumbai (`ap-south-1`) or Hyderabad
- **Trace retention:** 730 days (3× for audit log)
- **Risk-class framework:** RBI FREE-AI Rec 14 + EU AI Act mapping

## Onboarding gates that fire

- **R001** — financial BU + missing Q14 → BLOCK
- **R002** — DPDPA-eligible data class + Q25 disabled → BLOCK
- **R004** — TIER_3 + retail BU → WARN (FREE-AI Rec 14 wants supervised)
- **R006** — DR posture missing for production agent → WARN
- **R007** — retention <730 days for financial BU → WARN
- **R008** — residency not IN for financial BU → BLOCK

## Reports specific to India

- RBI FREE-AI quarterly conformance scorecard (all 26 recommendations)
- DPDPA processing register (Section 5–7)
- MITRE ATLAS coverage matrix (CISO Q&A pack)
- CISO talking points: how AEGIS responds to recent adversarial-AI incidents

## Recommended first-day flow

See section 14 of the playbook. Starts with `/license` → `/organization` (jurisdiction = IN) → `/ai-policy` → BU setup → onboard one TIER_1 test agent → `/simulation` → generate the RBI quarterly report → mascot Q smoke check → repeat with the real production agent at TIER_2.
