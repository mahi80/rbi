# European Union operator playbook

[**operator-playbook-eu.docx**](operator-playbook-eu.docx) — full 14-section playbook for operating AEGIS / ACP under EU regulation.

## Headline configuration

- **Jurisdiction:** `EU` (sub-regions: `EU-DE`, `EU-FR`, `EU-IT`, `EU-NL`, `EU-IE`)
- **Frameworks enabled:** EU AI Act · GDPR · ISO 42001 · NIST AI RMF · OWASP-LLM
- **Always-on controls:** Q14 · Q19 · Q25 (GDPR) · Q26 (EU residency) · Q31 (right-to-erasure) · Q32 (Art. 50 watermarking) · Q15 · Q29
- **Sacred set:** Q14 + Q25 + Q29 + Q13 + Q28 + Q31
- **Hard prereqs:** AI Policy with Board sign-off · EU AI Act classification before LIVE (Annex III check) · GDPR Art. 35 DPIA if PII processing · Q32 enabled for any generative output
- **Currency for risk quantification:** € (EUR)
- **Residency:** EU only — `eu-west-1` (Ireland), `eu-central-1` (Frankfurt), or comparable
- **Trace retention:** 1095 days (longer than US/IN due to EU AI Act + GDPR audit windows)
- **Risk-class framework:** EU AI Act Annex III risk-tier classification

## Onboarding gates that fire

- **R001** — Annex III high-risk + missing Q14 / Q15 / Q23 → BLOCK
- **R002** — PII flow + Q25 disabled → BLOCK
- **R003** — generative output + Q32 disabled → BLOCK (Art. 50 watermarking)
- **R005** — TIER_3 + high-risk → BLOCK (Art. 14 human oversight)
- **R006** — DPIA missing for PII processing → WARN (escalates to BLOCK after 14 days)
- **R008** — residency not EU for high-risk → BLOCK (Art. 9 risk management)
- **R010** — drift > 0.10 (tighter than US) → WARN

## Reports specific to the EU

- **EU AI Act Compliance Pack** — zip with 12 PDFs + audit CSV + traces CSV (Article 43 conformity). Generated at `/eu-ai-act → "Generate Pack"`.
- GDPR DPIA template (Art. 35) per agent
- Article 50 transparency notice (auto-generated for generative agents)
- ISO 42001 AI Management System evidence pack
- `eu_ai_act_compliance_drop` mascot detector — fires when high-risk audit-readiness drops below 85%

## Recommended first-day flow

See section 14 of the playbook. EU operators face the most prescriptive AI regulation in the world — start at `/eu-ai-act` for the classification wizard before anything else if you have agents already running.
