# Market-specific operator playbooks

Self-contained Word-document playbooks for operating AEGIS / ACP in each major regulatory market. Each playbook has the **same 14-section spine** but is tuned for that market's jurisdiction, frameworks, sacred-control set, hard prerequisites, and reports.

| Market | Folder | Frameworks |
|---|---|---|
| India | [india/](india/operator-playbook-india.docx) | RBI FREE-AI · NIST AI RMF · OWASP-LLM · ISO 42001 (DPDPA + MeitY AI Advisory) |
| United States | [us/](us/operator-playbook-us.docx) | NIST AI RMF · NIST CSF · OWASP-LLM · ISO 42001 (CCPA / SHIELD / Colorado AI Act overlays) |
| European Union | [eu/](eu/operator-playbook-eu.docx) | EU AI Act · GDPR · ISO 42001 · NIST AI RMF · OWASP-LLM |
| United Kingdom | [uk/](uk/operator-playbook-uk.docx) | UK AI · UK GDPR · ISO 42001 · NIST AI RMF · OWASP-LLM (FCA / Ofcom / CMA sector overlays) |

## Sections in every playbook

1. Quick orientation
2. License activation
3. Organization setup
4. AI Policy (Board-level, hard prereq)
5. Business Unit setup
6. Cost configuration
7. Onboarding an agent — three paths (4-step wizard / Git URL / Zip upload)
8. **Market-specific configuration** (jurisdiction, frameworks, sacred set, hard prereqs, gates, reports)
9. The 36 Q-controls quick reference + ACPSwarm
10. Monitoring stack (16 surfaces)
11. **Cyber modules — full stack** (Cyber Risk dashboard, Attack Surface, Threat Detections, IR Playbooks, AI Threat Intel, Risk Quantification, VulnOps, MCP Server Trust, Threat Impact Detector, Mythos rogue scanner)
12. Reports & compliance pack
13. Lifecycle ops (pause, swarm cascade, auto-pause, heartbeat)
14. Recommended first-day flow

## Regenerating

```bash
node scripts/make_market_playbooks.js
```

Source of truth: [`scripts/make_market_playbooks.js`](../scripts/make_market_playbooks.js). Edit the `MARKETS` object to adjust per-market data; common content lives in the `section_*` factories. Run the script and the four `.docx` files are rewritten in place.

Requires `npm install -g docx`.
