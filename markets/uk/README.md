# United Kingdom operator playbook

[**operator-playbook-uk.docx**](operator-playbook-uk.docx) — full 14-section playbook for operating AEGIS / ACP under UK regulation.

## Headline configuration

- **Jurisdiction:** `UK`
- **Frameworks enabled:** UK AI · UK GDPR (DPA 2018) · ISO 42001 · NIST AI RMF · OWASP-LLM
- **Sector overlays:** FCA (financial) · Ofcom (online content / broadcast) · CMA (markets / consumers) — auto-selected by BU type
- **Always-on controls:** Q14 · Q19 · Q25 (UK GDPR) · Q26 (UK residency) · Q31 (right-to-erasure) · Q15 · Q29
- **Sacred set:** Q14 + Q25 + Q29 + Q13 + Q28
- **Hard prereqs:** AI Policy with Board sign-off · ICO AI Auditing Framework checklist completed · DPIA for UK GDPR Art. 35 if PII processing · Pro-innovation regulator alignment (FCA / Ofcom / CMA depending on sector)
- **Currency for risk quantification:** £ (GBP)
- **Residency:** UK only — `eu-west-2` (London) or UK-resident hyperscaler region
- **Trace retention:** 1095 days
- **Risk-class framework:** UK AI sector-led principles (cross-mapped to EU AI Act Annex III)

## Onboarding gates that fire

- **R001** — financial BU + missing Q14 → BLOCK (FCA Consumer Duty)
- **R002** — UK GDPR special-category data + Q25 disabled → BLOCK
- **R004** — TIER_3 + consumer-facing → WARN (DSIT pro-innovation: sector regulator must approve)
- **R005** — Ofcom-regulated content + Q28 Hallucination disabled → BLOCK
- **R006** — DPIA missing for PII processing → WARN
- **R008** — residency not UK for regulated sector → BLOCK

## Reports specific to the UK

- ICO AI Auditing Framework scorecard
- UK GDPR DPIA per agent
- FCA / Ofcom / CMA sector-overlay pack (auto-selected by BU)
- ISO 42001 evidence pack
- Cross-mapping pack: UK AI principles → EU AI Act Annex III (for dual-jurisdiction operators)

## Recommended first-day flow

See section 14 of the playbook. UK takes a "pro-innovation" sector-led approach (DSIT framework, AI White Paper 2023). Pick the right sector regulator (FCA / Ofcom / CMA) up front, then map ICO AI Auditing Framework checklists per BU.
