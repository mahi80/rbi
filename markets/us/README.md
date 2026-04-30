# United States operator playbook

[**operator-playbook-us.docx**](operator-playbook-us.docx) — full 14-section playbook for operating AEGIS / ACP under US federal + state regulation.

## Headline configuration

- **Jurisdiction:** `US` (sub-regions: `US-CA`, `US-NY`, `US-CO`, `US-VA`)
- **Frameworks enabled:** NIST AI RMF · NIST CSF · OWASP-LLM · ISO 42001
- **State-law overlays:** CCPA / CPRA (CA) · SHIELD (NY) · Colorado AI Act (CO) · VCDPA (VA)
- **Always-on controls:** Q14 Fairness (employment / lending) · Q25 PII (HIPAA-adjacent) · Q28 Hallucination · Q15 Explainability · Q23 RedTeam
- **Sacred set:** Q14 (employment, lending, healthcare) + Q25 + Q29 + Q13 + Q28
- **Hard prereqs:** AI Policy with Board sign-off · NIST AI RMF profile selected (Govern / Map / Measure / Manage) · State-specific overlay if BU operates in CA / NY / CO
- **Currency for risk quantification:** $ (USD)
- **Residency:** US only — `us-east-1`, `us-west-2`, or comparable. State residency for CA / NY / VA where applicable.
- **Trace retention:** 730 days
- **Risk-class framework:** NIST AI RMF + state-law overlay

## Onboarding gates that fire

- **R001** — employment / lending BU + missing Q14 → BLOCK (Colorado AI Act + EEOC)
- **R002** — HIPAA-adjacent data + Q25 disabled → BLOCK
- **R003** — TIER_3 + consumer-facing BU → WARN (NIST AI RMF Govern 1.7)
- **R005** — CA/NY operator + Q19 Consent disabled → WARN
- **R009** — drift > 0.15 + retraining trigger missing → WARN

## Reports specific to the US

- NIST AI RMF profile (Govern / Map / Measure / Manage scorecard)
- OWASP-LLM-10 coverage report
- CCPA / SHIELD personal-data processing register
- SOC 2 Type II evidence pack (Q4 traces + Q12 audit trail)

## Recommended first-day flow

See section 14 of the playbook. Note: no federal AI act yet — anchor the rollout on NIST AI RMF and overlay state laws as needed. The Colorado AI Act (effective 2026) is the most prescriptive single state law.
