"""Recommendation data — verbatim RBI text + ACP coverage map.

Source: RBI _Framework for Responsible and Ethical Enablement of
Artificial Intelligence (FREE-AI)_, Report of the Committee, August
2025 — 26 recommendations. ACP covers the 13 RE-facing ones (Recs
10, 14-25); Recs 1-9, 11-13, 26 are regulator/government/industry
responsibilities and out of scope by design.

Each entry carries:
  num            — RBI rec number (10 / 14-25)
  title          — short title
  rbi_summary    — verbatim RBI text (paraphrased to 2-3 sentences)
  acp_coverage   — what ACP ships against this rec
  acp_modules    — files / Q-controls / endpoints to point an auditor at
  evidence_keys  — keys in the org-wide evidence dict that prove coverage
  status         — "COVERED" | "PARTIAL" | "NOT_APPLICABLE"
  pdf_filename   — filename inside the zip

Source-of-truth table is also reproduced in
``docs/rbi-free-ai-conformance.md``; if you change one update the
other.
"""
from __future__ import annotations

from typing import Any


RBI_RECS: list[dict[str, Any]] = [
    {
        "num": 10,
        "title": "Capacity building within REs",
        "rbi_summary": (
            "Regulated entities should invest in capacity building of "
            "personnel — board, senior management, risk, audit, and IT — "
            "on AI risks, controls, and governance. Internal training "
            "and external thought-leadership engagement both expected."
        ),
        "acp_coverage": (
            "Q chat operator-question intent answers from a curated "
            "37 KB knowledge base (`ai_guide.md`) covering every Q-"
            "control, every regulatory framework, and every operational "
            "playbook. Per-field help tooltips on /onboard explain the "
            "regulatory rationale. /guide page provides a 12-chapter "
            "operator walk-through with live mascot narration."
        ),
        "acp_modules": [
            "ai_assistant.py — Q chat operator-question intent",
            "ai_guide.md — 37 KB curated knowledge base",
            "frontend/src/pages/Guide3D.tsx — 12-chapter walkthrough",
            "frontend/src/pages/OnboardAgent.tsx — per-field tooltips",
        ],
        "evidence_keys": ["ai_guide_size_bytes", "guide_chapters_count"],
        "status": "COVERED",
        "pdf_filename": "rec_10_capacity_building.pdf",
    },
    {
        "num": 14,
        "title": "Board-Approved AI Policy",
        "rbi_summary": (
            "REs must establish a board-approved AI policy covering "
            "governance structure, accountability, risk appetite, "
            "operational safeguards, auditability, consumer "
            "protection, AI disclosures, model lifecycle framework, "
            "and liability framework."
        ),
        "acp_coverage": (
            "AIPolicyModel persists one row per (BU, version) so "
            "supersession history is preserved. /ai-policy page lets "
            "the board draft / approve / version policies. v59.1 hard-"
            "block — Q's onboarding advisor refuses agent registration "
            "when no board-approved policy is on file (R001 "
            "NO_POLICY_EXISTS). Phase 5c smart-interview drafts a "
            "board-ready policy from 4 questions."
        ),
        "acp_modules": [
            "AIPolicyModel (db.py:1439)",
            "/ai-policy page (frontend/src/pages/AIPolicy.tsx)",
            "q_onboarding_advisor.py R001 NO_POLICY_EXISTS hard-block",
            "q_smart_synthesizer.synthesize_ai_policy() (Phase 5c)",
        ],
        "evidence_keys": ["board_approved_policy_count", "draft_policy_count"],
        "status": "COVERED",
        "pdf_filename": "rec_14_board_approved_policy.pdf",
    },
    {
        "num": 15,
        "title": "Data Lifecycle Governance (DPDPA-aligned)",
        "rbi_summary": (
            "REs should implement data-lifecycle governance covering "
            "collection, processing, retention, and deletion of data "
            "used by AI systems. Data minimization, purpose limitation, "
            "and PII protection per the Digital Personal Data "
            "Protection Act (DPDPA, 2023) are floor requirements."
        ),
        "acp_coverage": (
            "Q8 DataSecurity (PII/credential scanning), Q25 PII/DLP "
            "(multi-jurisdiction PII detection on tool outputs — "
            "block/redact/log), Q31 MemoryGovernance (PII handling "
            "in agent memory with retention TTL), Q34 CyberRiskScore, "
            "Q35 DataFlow (cross-BU transfer tracking). Onboarding "
            "rules R006 (PII_ALLOW_FIN — block 'allow' on financial "
            "BU), R008 (NO_CROSSBU_CONSENT — warn), R010 "
            "(LONG_RETENTION_PII — info card for >90d retention)."
        ),
        "acp_modules": [
            "Q8/Q25/Q31/Q34/Q35 (acp-sdk/acp/guard.py)",
            "q_onboarding_advisor.py rules R006, R008, R010",
            "frontend/src/pages/OnboardAgent.tsx memory_pii_mode field",
        ],
        "evidence_keys": ["agents_with_q25", "agents_with_q31",
                          "redact_mode_agents", "block_mode_agents"],
        "status": "COVERED",
        "pdf_filename": "rec_15_data_lifecycle.pdf",
    },
    {
        "num": 16,
        "title": "AI System Governance Framework",
        "rbi_summary": (
            "REs should establish a governance framework for AI systems "
            "covering ownership, model lifecycle, change management, "
            "vendor risk, and continuous monitoring."
        ),
        "acp_coverage": (
            "Q3 PromptRegistry (prompt version control), Q6 OutputScan "
            "(always-on output content scanning), Q9 Determinism "
            "(JSON schema validation), Q10 DriftDetection (silent "
            "quality degradation), Q15 AgentAuth (always-on identity "
            "+ API key verification), Q17 Experiments (A/B testing). "
            "Onboarding rule R001 (NO_POLICY_EXISTS) anchors every "
            "agent to a board policy."
        ),
        "acp_modules": [
            "Q3/Q6/Q9/Q10/Q15/Q17 (acp-sdk/acp/guard.py)",
            "q_onboarding_advisor.py R001",
        ],
        "evidence_keys": ["total_agents", "agents_with_q10",
                          "agents_with_q15"],
        "status": "COVERED",
        "pdf_filename": "rec_16_governance_framework.pdf",
    },
    {
        "num": 17,
        "title": "Product Approval Process",
        "rbi_summary": (
            "REs should subject AI systems to a formal product-"
            "approval process before deployment, including risk "
            "assessment, vulnerability scanning, red-teaming, and "
            "board sign-off for high-risk use cases."
        ),
        "acp_coverage": (
            "AEGIS vulnerability scanner (vuln_scanner/) runs on "
            "agent onboarding — pip-audit + behavioural scan + "
            "typosquat detection + auto-quarantine. Q23 RedTeam "
            "(OWASP LLM Top 10 attack suite) is mandatory pre-deploy "
            "for HIGH/CRITICAL agents (onboarding rule R009 "
            "CRIT_NO_REDTEAM warns when off). Q smart-interview "
            "(Phase 1+2) drafts the governance config; submission "
            "queues for BU/CIO approval (RBAC, alembic 045)."
        ),
        "acp_modules": [
            "vuln_scanner/ (ai_vuln_scanner, behavioral_scanner, etc.)",
            "Q23 RedTeam + RedTeamRunModel (db.py)",
            "q_onboarding_advisor.py R009 CRIT_NO_REDTEAM",
            "BU/CIO approval queue (frontend/src/pages/OnboardingApprovals)",
        ],
        "evidence_keys": ["agents_with_q23", "redteam_runs_quarter",
                          "vuln_scans_quarter"],
        "status": "COVERED",
        "pdf_filename": "rec_17_product_approval.pdf",
    },
    {
        "num": 18,
        "title": "Consumer Protection",
        "rbi_summary": (
            "REs must ensure AI systems are fair, explainable, and "
            "non-discriminatory toward consumers. Grievance redressal "
            "for AI-affected decisions is mandatory."
        ),
        "acp_coverage": (
            "Q14 Fairness (bias detection across demographics — sticky "
            "for any financial-BU agent), Q15 AgentAuth, Q19 Consent "
            "(data processing consent management), Q34 CyberRiskScore "
            "(quantifies blast radius). GrievanceModel + /grievances "
            "page captures consumer complaints with audit trail. "
            "TIER_2 hard-cap on financial BUs (R001 FIN_TIER3) "
            "ensures human in loop for every consumer-affecting write."
        ),
        "acp_modules": [
            "Q14/Q15/Q19/Q34 (acp-sdk/acp/guard.py)",
            "GrievanceModel + /grievances",
            "q_onboarding_advisor.py R001 FIN_TIER3",
        ],
        "evidence_keys": ["agents_with_q14", "grievances_open",
                          "grievances_resolved"],
        "status": "COVERED",
        "pdf_filename": "rec_18_consumer_protection.pdf",
    },
    {
        "num": 19,
        "title": "Cybersecurity Measures",
        "rbi_summary": (
            "REs must apply cybersecurity controls to AI systems "
            "covering prompt injection, model poisoning, supply "
            "chain, data exfiltration, and adversarial inputs. "
            "Material incidents must be reported to CERT-In within "
            "the regulatory timeframe."
        ),
        "acp_coverage": (
            "Q8 DataSecurity, Q23 RedTeam, Q29 InjectionFirewall "
            "(semantic prompt injection, sub-50 ms), Q36 "
            "MCPServerTrust (TOFU pinning + manifest-drift on MCP "
            "servers). VulnOps + AI threat-intel feed (16+ "
            "advisories — OWASP LLM Top 10 + MCP supply chain + "
            "model-side compromise). v59.4 Threat-Impact Detector "
            "cross-references every non-test agent against the "
            "intel library hourly. v59.5 auto-pause on HIGH/CRITICAL "
            "threat-impact match."
        ),
        "acp_modules": [
            "Q8/Q23/Q29/Q36 (acp-sdk/acp/guard.py)",
            "vuln_scanner/ + seed/ai_threat_intel.json",
            "cyber_threat_impact.py (v59.4 detector)",
            "ACP_THREAT_AUTO_PAUSE flag (v59.5)",
        ],
        "evidence_keys": ["agents_with_q29", "agents_with_q36",
                          "threat_impact_alerts_quarter",
                          "auto_paused_agents"],
        "status": "COVERED",
        "pdf_filename": "rec_19_cybersecurity.pdf",
    },
    {
        "num": 20,
        "title": "Red Teaming",
        "rbi_summary": (
            "REs should conduct red-team exercises on AI systems "
            "to surface adversarial weaknesses before deployment "
            "and on a periodic basis thereafter."
        ),
        "acp_coverage": (
            "Q23 RedTeam runs the OWASP LLM Top 10 attack suite "
            "pre-deploy (mandatory for CRITICAL+ agents per "
            "onboarding rule R009). RedTeamRunModel logs every "
            "run with findings. Sandbox cron re-runs red-team "
            "scenarios on existing agents periodically."
        ),
        "acp_modules": [
            "Q23 RedTeam (acp-sdk/acp/guard.py:_RedTeamControl)",
            "RedTeamRunModel (db.py)",
            "q_onboarding_advisor.py R009 CRIT_NO_REDTEAM",
            "sandbox cron (acp-dashboard/scripts/)",
        ],
        "evidence_keys": ["redteam_runs_quarter", "redteam_findings_high"],
        "status": "COVERED",
        "pdf_filename": "rec_20_red_teaming.pdf",
    },
    {
        "num": 21,
        "title": "Business Continuity Plan",
        "rbi_summary": (
            "REs must maintain a documented business-continuity plan "
            "covering AI-system outages, model-provider failures, "
            "and disaster recovery."
        ),
        "acp_coverage": (
            "Q21 DisasterRecovery (state checkpointing for recovery), "
            "BCPDrillModel (audit log of BCP drill exercises), DR "
            "scripts (dr-activate.sh, dr-backup.sh, dr-sync-image.sh) "
            "in deploy/dr/. DR storage account provisioning "
            "(acpdrbackups31845) was tested but is currently torn "
            "down to save cost; can be re-activated via "
            "`cd deploy/dr && terraform apply`."
        ),
        "acp_modules": [
            "Q21 DisasterRecovery (acp-sdk/acp/guard.py)",
            "BCPDrillModel (db.py)",
            "deploy/dr/ scripts",
        ],
        "evidence_keys": ["bcp_drills_quarter", "dr_storage_provisioned"],
        "status": "PARTIAL",
        "pdf_filename": "rec_21_business_continuity.pdf",
    },
    {
        "num": 22,
        "title": "AI Incident Reporting",
        "rbi_summary": (
            "REs must report material AI incidents to RBI and "
            "CERT-In within the prescribed timeframe (typically "
            "6-24 hours depending on materiality)."
        ),
        "acp_coverage": (
            "Q27 IncidentEscalation auto-pages on HIGH/CRITICAL "
            "control firings (Slack/Teams hook live; CERT-In hook "
            "is a stub pending Day-2 deliverable in this work "
            "stream). IncidentModel + /incidents page logs every "
            "incident with severity, agent, controls fired. Multi-"
            "signal correlator (v58.3) deduplicates noisy related "
            "incidents. Mythos rogue-detector emits "
            "detect_fresh_incidents alert when new rows land."
        ),
        "acp_modules": [
            "Q27 IncidentEscalation",
            "IncidentModel (db.py:970) + /incidents page",
            "ai_rogue_detector.py:detect_fresh_incidents",
        ],
        "evidence_keys": ["incidents_quarter", "incidents_high",
                          "incidents_critical"],
        "status": "PARTIAL",
        "pdf_filename": "rec_22_incident_reporting.pdf",
    },
    {
        "num": 23,
        "title": "AI Inventory within REs",
        "rbi_summary": (
            "REs must maintain a comprehensive inventory of every "
            "AI system in use, including model provider, risk "
            "classification, data sources, and intended use case."
        ),
        "acp_coverage": (
            "/ai-registry page is the single source of truth — "
            "every governed agent appears with its risk tier, model "
            "provider (Anthropic, OpenAI, Bedrock, etc.), data "
            "classification, compliance frameworks, and intended "
            "use case (process_name + bu). Model Card drilldown per "
            "agent. Export to CSV/PDF for regulatory submission. "
            "AgentModel.eu_ai_act_risk_tier + risk_tier columns "
            "back the inventory."
        ),
        "acp_modules": [
            "/ai-registry page (frontend/src/pages/AIRegistry.tsx)",
            "AgentModel (db.py:50) — risk_tier, eu_ai_act_risk_tier",
            "GET /api/agents endpoint",
        ],
        "evidence_keys": ["total_agents", "agents_by_provider",
                          "agents_by_tier"],
        "status": "COVERED",
        "pdf_filename": "rec_23_ai_inventory.pdf",
    },
    {
        "num": 24,
        "title": "AI Audit Framework",
        "rbi_summary": (
            "REs must subject AI systems to internal audit on a "
            "regular cadence aligned to risk tier (annual / semi-"
            "annual / quarterly / monthly per criticality), with "
            "third-party audit mandatory for SUPER_CRITICAL."
        ),
        "acp_coverage": (
            "Q4 Tracing logs every LLM call (per-call audit trail "
            "with deterministic replay). Q13 Compliance maps every "
            "control to RBI/EU AI Act/GDPR/OWASP frameworks. AuditModel "
            "with append-only log. THREAT_IMPACT_DETECTED → "
            "_AUTO_PAUSE → _UNPAUSE audit chain. "
            "Q_ONBOARDING_ADVICE rows captured on every advisor "
            "trigger. Risk_tier column on AgentModel drives the "
            "audit cadence (LOW=annual, MEDIUM=semi-annual, "
            "HIGH=quarterly, CRITICAL=monthly + 3rd-party)."
        ),
        "acp_modules": [
            "Q4 Tracing + TraceSpanModel",
            "Q13 Compliance",
            "AuditModel (db.py)",
            "AgentModel.risk_tier (alembic 046)",
        ],
        "evidence_keys": ["audit_rows_quarter", "trace_rows_quarter",
                          "agents_critical", "agents_super_critical"],
        "status": "COVERED",
        "pdf_filename": "rec_24_audit_framework.pdf",
    },
    {
        "num": 25,
        "title": "Disclosures by REs",
        "rbi_summary": (
            "REs must disclose AI-system use to consumers, "
            "regulators, and auditors. AI-generated content must be "
            "marked as such (provenance), and consumers must be "
            "informed they are interacting with AI."
        ),
        "acp_coverage": (
            "Q32 ProvenanceTracker (AI output watermarking — EU AI "
            "Act Art 50 + RBI disclosure analog). Onboarding rule "
            "R007 (EU_NO_WATERMARK) warns when EU AI Act framework "
            "selected but watermark off. DpiaReportModel logs every "
            "Data Protection Impact Assessment. /reports page "
            "exports DPIA + disclosure register on demand."
        ),
        "acp_modules": [
            "Q32 ProvenanceTracker (acp-sdk/acp/guard.py)",
            "q_onboarding_advisor.py R007 EU_NO_WATERMARK",
            "DpiaReportModel + /reports page",
        ],
        "evidence_keys": ["agents_with_q32", "dpia_reports_quarter"],
        "status": "COVERED",
        "pdf_filename": "rec_25_disclosures.pdf",
    },
]


# Recs we explicitly DO NOT cover (regulator/government/industry
# responsibilities). Listed here so the executive summary and gap
# analysis can be honest about scope.
RBI_RECS_OUT_OF_SCOPE: list[dict[str, Any]] = [
    {"num": 1, "title": "Regulatory mandate for AI",
     "owner": "RBI", "reason": "Regulator-side rule-making."},
    {"num": 2, "title": "RBI AI Centre of Excellence",
     "owner": "RBI", "reason": "Regulator infrastructure."},
    {"num": 3, "title": "RBI AI Sandbox",
     "owner": "RBI", "reason": "Regulator-operated sandbox."},
    {"num": 4, "title": "Regulatory clarity on data use",
     "owner": "RBI / Govt", "reason": "Cross-regulator policy."},
    {"num": 5, "title": "Cross-regulatory cooperation",
     "owner": "RBI / SEBI / IRDAI", "reason": "Inter-regulator MoUs."},
    {"num": 6, "title": "Industry-wide datasets",
     "owner": "Industry / RBI", "reason": "Sector-level data sharing."},
    {"num": 7, "title": "Sector-wide AI standards",
     "owner": "Industry bodies", "reason": "BIS / IEEE / industry consortia."},
    {"num": 8, "title": "Public infrastructure for AI",
     "owner": "Govt", "reason": "DigiSaksham / ONDC / etc."},
    {"num": 9, "title": "Public-private partnerships",
     "owner": "Govt + industry", "reason": "Outside RE scope."},
    {"num": 11, "title": "Skill development",
     "owner": "Govt + industry", "reason": "NSDC-level capacity."},
    {"num": 12, "title": "Indigenous AI capacity",
     "owner": "Govt + industry", "reason": "MeitY / Bhashini / sector."},
    {"num": 13, "title": "Knowledge sharing across REs",
     "owner": "Industry bodies", "reason": "FS-ISAC India is the home for this."},
    {"num": 26, "title": "Periodic review of FREE-AI",
     "owner": "RBI", "reason": "Regulator-side review cycle."},
]
