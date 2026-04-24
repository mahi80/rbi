"""AEGIS Regulatory Report Generator — Backend Word document generation.

Generates CISO-grade compliance reports per framework per agent.
Supports: RBI FREE-AI, EU AI Act, GDPR, OWASP LLM, NIST AI RMF, UK AI Framework.

Usage:
    from report_generator import generate_report
    docx_bytes = generate_report("rbi_quarterly", agent_data, compliance_data, audit_data)
"""

import io
import os
import time
from datetime import datetime
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT


# ── Styling helpers ──

AEGIS_PURPLE = RGBColor(0x63, 0x66, 0xF1)
DARK = RGBColor(0x1A, 0x1D, 0x2E)
MUTED = RGBColor(0x90, 0x96, 0xAB)
GREEN = RGBColor(0x16, 0xA3, 0x4A)
RED = RGBColor(0xDC, 0x26, 0x26)
ORANGE = RGBColor(0xEA, 0x58, 0x0C)


def _style_doc(doc: Document):
    """Apply AEGIS branding to document."""
    style = doc.styles['Normal']
    style.font.name = 'Arial'
    style.font.size = Pt(10)
    style.font.color.rgb = DARK

    for level in range(1, 4):
        h = doc.styles[f'Heading {level}']
        h.font.name = 'Arial'
        h.font.color.rgb = AEGIS_PURPLE if level <= 2 else DARK
        h.font.bold = True
        h.font.size = Pt(18 - (level * 2))


def _add_header_footer(doc: Document, title: str):
    """Add header and footer."""
    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = hp.add_run(f"AEGIS | {title}")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    run.font.italic = True

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = fp.add_run(f"Confidential | Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} | AEGIS AI Governance Platform")
    run.font.size = Pt(7)
    run.font.color.rgb = MUTED


def _add_title_page(doc: Document, report_type: str, framework: str, period: str):
    """Add branded title page."""
    for _ in range(4):
        doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("AEGIS")
    run.font.size = Pt(42)
    run.font.bold = True
    run.font.color.rgb = AEGIS_PURPLE

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("AI Governance Platform")
    run.font.size = Pt(14)
    run.font.color.rgb = MUTED

    doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(framework)
    run.font.size = Pt(22)
    run.font.bold = True
    run.font.color.rgb = DARK

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(report_type)
    run.font.size = Pt(14)
    run.font.color.rgb = MUTED

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(period)
    run.font.size = Pt(11)
    run.font.color.rgb = MUTED

    doc.add_page_break()


def _add_table(doc: Document, headers: list[str], rows: list[list[str]]):
    """Add a formatted table."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = 'Light Grid Accent 1'

    # Header row
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        for p in cell.paragraphs:
            for r in p.runs:
                r.font.bold = True
                r.font.size = Pt(9)

    # Data rows
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = table.rows[ri + 1].cells[ci]
            cell.text = str(val)
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9)

    doc.add_paragraph()


def _add_agent_section(doc: Document, agent: dict, compliance: dict, audit_entries: list):
    """Add per-agent compliance section."""
    name = agent.get("name", "Unknown")
    code = agent.get("agent_code", "")
    bu = agent.get("bu", "default")

    doc.add_heading(f"Agent: {name} ({code})", level=2)

    # Agent summary table
    _add_table(doc, ["Property", "Value"], [
        ["Agent Code", code or "N/A"],
        ["Business Unit", bu],
        ["Framework", agent.get("framework", "")],
        ["Autonomy Tier", agent.get("autonomy_tier", "")],
        ["Status", agent.get("status", "")],
        ["Risk Level", agent.get("risk", "")],
        ["Max Iterations", str(agent.get("max_iterations", 15))],
        ["Cost Budget", f"${agent.get('cost_budget', 0):.2f}"],
        ["Token Budget", f"{agent.get('token_budget', 0):,}"],
        ["Tool Calls", str(agent.get("tool_calls", 0))],
        ["Cost Used", f"${agent.get('cost_usd', 0):.4f}"],
        ["Override Rate", f"{agent.get('override_rate', 0) * 100:.1f}%"],
        ["Accuracy", f"{agent.get('accuracy', 0) * 100:.1f}%"],
    ])

    # Audit summary
    allowed = sum(1 for a in audit_entries if a.get("allowed"))
    blocked = sum(1 for a in audit_entries if not a.get("allowed"))
    doc.add_heading("Audit Summary", level=3)
    _add_table(doc, ["Metric", "Count"], [
        ["Total Events", str(len(audit_entries))],
        ["Allowed", str(allowed)],
        ["Blocked", str(blocked)],
        ["Block Rate", f"{blocked / max(len(audit_entries), 1) * 100:.1f}%"],
    ])


def _add_annex_iv_sections(
    doc: Document,
    agents: list[dict],
    audit_entries: list[dict],
    dlp_stats: dict | None,
    incident_stats: dict | None,
    control_statuses: list[dict] | None,
) -> None:
    """Produce the nine Annex IV sections of the EU AI Act.

    Each section combines prescribed narrative (what the Regulation requires
    the documentation to cover) with a data block populated from the live
    dashboard state for the agent(s) in scope. A human reviewer is expected
    to fill any `TO BE COMPLETED BY OPERATOR` blocks — we produce the skeleton
    and the quantitative evidence, not the full legal text.
    """
    primary = agents[0] if agents else {}
    agent_label = primary.get("name") or primary.get("agent_code") or "(no agent selected)"

    doc.add_page_break()
    doc.add_heading("Annex IV — Technical Documentation", level=1)
    doc.add_paragraph(
        "This document is the technical documentation required by Article 11 "
        "and Annex IV of Regulation (EU) 2024/1689 (the EU AI Act) for "
        "high-risk AI systems. It is organised into the nine subsections "
        "enumerated in Annex IV."
    )

    # ── Section 1 ──
    doc.add_heading("1. General description of the AI system", level=2)
    doc.add_paragraph(
        f"Intended purpose, developer details, version and high-level "
        f"description of interactions with hardware or other software."
    )
    _add_table(doc, ["Field", "Value"], [
        ["System name", agent_label],
        ["Agent code", primary.get("agent_code", "")],
        ["Provider / developer", primary.get("bu", "") or "TO BE COMPLETED BY OPERATOR"],
        ["Intended purpose", primary.get("agent_description", "") or "TO BE COMPLETED BY OPERATOR"],
        ["System version", str(primary.get("version", "1.0.0"))],
        ["Framework / runtime", primary.get("framework", "")],
        ["Autonomy tier", primary.get("autonomy_tier", "")],
        ["Deployment mode", primary.get("endpoint", "") or "TO BE COMPLETED BY OPERATOR"],
        ["Instructions for use", f"Published at {os.environ.get('ACP_DASHBOARD_URL', '<dashboard-url>')} / agent detail page"],
    ])

    # ── Section 2 ──
    doc.add_heading("2. Elements of the AI system and its development process", level=2)
    doc.add_paragraph(
        "Design specifications, key design choices, training methodology, "
        "third-party components, and architecture of the system. ACP captures "
        "dependency inventory (Q16) and code-version history (Q3) as the "
        "machine-readable portion of this section."
    )
    sub_rows = []
    for sa in (primary.get("sub_agents") or []):
        if isinstance(sa, dict):
            sub_rows.append([
                sa.get("name", ""),
                sa.get("tier", ""),
                sa.get("role", ""),
                f"${float(sa.get('budget') or 0):.2f}",
            ])
    if sub_rows:
        doc.add_heading("Sub-agents / components", level=3)
        _add_table(doc, ["Name", "Tier", "Role", "Per-call budget"], sub_rows)
    else:
        doc.add_paragraph("No sub-agent graph declared. For single-agent systems, "
                          "elements are summarised in section 1 above.")

    # ── Section 3 ──
    doc.add_heading("3. Monitoring, functioning and control of the AI system", level=2)
    doc.add_paragraph(
        "Capabilities and limitations, the accuracy metrics against which "
        "performance is evaluated, and controls for foreseeable unintended "
        "outcomes. ACP streams SLA, drift and decision-quality telemetry "
        "continuously; the last-observed snapshot is below."
    )
    total = len(audit_entries)
    blocked = sum(1 for a in audit_entries if not a.get("allowed"))
    monitor_rows = [
        ["Total governance events (window)", f"{total:,}"],
        ["Blocked events", f"{blocked:,}"],
        ["Block rate", f"{blocked / max(total, 1) * 100:.2f}%"],
        ["Reported accuracy", f"{float(primary.get('accuracy', 0) or 0) * 100:.1f}%"],
        ["Override rate", f"{float(primary.get('override_rate', 0) or 0) * 100:.1f}%"],
        ["Live status", primary.get("status", "")],
    ]
    if incident_stats:
        monitor_rows.append(["Incidents (window)", str(incident_stats.get("total", 0))])
        monitor_rows.append(["P1 critical incidents", str(incident_stats.get("p1", 0))])
        monitor_rows.append(["Mean time to resolve (hrs)", f"{float(incident_stats.get('avg_mttr_hours', 0) or 0):.1f}"])
    _add_table(doc, ["Metric", "Value"], monitor_rows)

    # ── Section 4 ──
    doc.add_heading("4. Description of the risk management system (Article 9)", level=2)
    doc.add_paragraph(
        "Identification, analysis, and mitigation of reasonably foreseeable "
        "risks. ACP enforces this through controls Q6 (autonomy tiers), "
        "Q14 (fairness), Q23 (red-team probes) and Q27 (incident escalation)."
    )
    _add_table(doc, ["Phase", "ACP mechanism"], [
        ["Risk identification", "Q23 Red Team probes + Q29 Injection Firewall logs"],
        ["Risk analysis", "Q14 Fairness + Q7 Decision Quality scoring + drift Q10"],
        ["Risk mitigation", "Q6 Autonomy tier downgrade + Q30 tool permission revocation"],
        ["Residual risk acceptance", "Recorded on Approvals queue with CIO sign-off"],
        ["Continuous review", "ACP heartbeat every 10 s; control status feed in /controls"],
    ])

    # ── Section 5 ──
    doc.add_heading("5. Changes made to the system through its lifecycle", level=2)
    doc.add_paragraph(
        "Version-controlled changes are recorded by the Q3 Versioning "
        "control and surfaced on the ACP Audit trail (Q4). Significant "
        "modifications should trigger a renewed conformity assessment."
    )
    _add_table(doc, ["Event class", "Where to find it"], [
        ["Config change", "Activity Log page, resource_type=governance-config"],
        ["Policy change", "Activity Log page, resource_type=global-policy"],
        ["Sub-agent change", "PATCH /api/agents/{id}/sub-agents/{name}"],
        ["Version bump", "Heartbeat reports agent_version; DriftSnapshot records diff"],
    ])

    # ── Section 6 ──
    doc.add_heading("6. List of harmonised standards applied", level=2)
    doc.add_paragraph(
        "Where applied in full or in part. Common references for AI management "
        "systems include ISO/IEC 42001 (AI management system) and ISO/IEC 23894 "
        "(AI risk management). Operators should list only standards they "
        "actually apply and certify against."
    )
    _add_table(doc, ["Standard", "Scope", "Applied"], [
        ["ISO/IEC 42001:2023", "AI management system", "TO BE COMPLETED BY OPERATOR"],
        ["ISO/IEC 23894:2023", "AI risk management", "TO BE COMPLETED BY OPERATOR"],
        ["ISO/IEC 5338:2023", "AI system lifecycle", "TO BE COMPLETED BY OPERATOR"],
        ["ISO/IEC 38507:2022", "AI governance (board level)", "TO BE COMPLETED BY OPERATOR"],
    ])

    # ── Section 7 ──
    doc.add_heading("7. EU declaration of conformity", level=2)
    doc.add_paragraph(
        "For CE-marked high-risk AI systems, attach the EU Declaration of "
        "Conformity signed by the provider. Until CE marking is in place, "
        "this section is marked as pending."
    )
    _add_table(doc, ["Field", "Value"], [
        ["Conformity assessment route", "TO BE COMPLETED BY OPERATOR (Annex VI / Annex VII)"],
        ["Notified body (if applicable)", "TO BE COMPLETED BY OPERATOR"],
        ["Declaration signed by", "TO BE COMPLETED BY OPERATOR"],
        ["Declaration date", "TO BE COMPLETED BY OPERATOR"],
        ["CE mark affixed", "TO BE COMPLETED BY OPERATOR"],
    ])

    # ── Section 8 ──
    doc.add_heading("8. Post-market monitoring plan (Article 72)", level=2)
    doc.add_paragraph(
        "The post-market monitoring plan is operationalised by ACP's continuous "
        "telemetry pipeline: drift snapshots, SLA monitoring, and incident "
        "escalation. Findings feed back into the risk management system above."
    )
    if dlp_stats:
        _add_table(doc, ["Telemetry stream", "Window total"], [
            ["Events scanned (DLP/PII)", str(dlp_stats.get("total_scanned", 0))],
            ["PII blocked", str(dlp_stats.get("total_blocked", 0))],
            ["PII redacted", str(dlp_stats.get("total_redacted", 0))],
        ])
    _add_table(doc, ["Signal", "ACP source"], [
        ["Output drift", "Q10 Drift Monitor, /api/drift/snapshot"],
        ["Latency / SLA breach", "Q22 SLA Monitor, /api/agents/*/runtime-monitor"],
        ["Incident & complaint", "Q27 Incident Escalation, /api/incidents"],
        ["User feedback", "Q12 Human Feedback, /api/approvals"],
        ["Audit trail integrity", "Q4 Audit Trail, /api/audit"],
    ])

    # ── Section 9 ──
    doc.add_heading("9. Detailed risk assessment (Article 9, paragraphs 2-7)", level=2)
    doc.add_paragraph(
        "Known and foreseeable risks associated with the AI system's intended "
        "purpose, including risks to health, safety and fundamental rights, "
        "and the risk-mitigation measures in place."
    )
    if control_statuses:
        high_risk_controls = [
            c for c in control_statuses
            if c.get("status") in ("warning", "inactive") and c.get("agent_id") == primary.get("id")
        ]
        if high_risk_controls:
            doc.add_heading("Controls requiring attention", level=3)
            rows = [
                [c.get("control_name", ""), c.get("status", "").upper(),
                 (c.get("details", {}) or {}).get("reason", "") if isinstance(c.get("details"), dict) else ""]
                for c in high_risk_controls[:15]
            ]
            _add_table(doc, ["Control", "Status", "Notes"], rows)
        else:
            doc.add_paragraph("All ACP controls currently reporting as active for the agent in scope.")
    _add_table(doc, ["Risk category", "ACP control"], [
        ["Bias / unfair outcomes", "Q14 Fairness, Q7 Decision Quality"],
        ["Privacy / PII leakage", "Q25 PII/DLP, Q34 Confidentiality, Q31 Memory Governance"],
        ["Prompt injection / jailbreak", "Q29 Injection Firewall, Q23 Red Team"],
        ["Cost run-away", "Q11 Cost Optimization, Q33 Rate Limiter"],
        ["Cascading automation failure", "Q1 Loop Guard, Q6 Autonomy Tiers, Q22 SLA Monitor"],
        ["Hallucination / factual error", "Q28 Hallucination Guard, Q15 Explainability"],
        ["Unauthorized tool use", "Q30 Tool Permissions, Q20 Agent Auth"],
    ])

    doc.add_paragraph()
    p = doc.add_paragraph()
    run = p.add_run(
        "Note: ACP supplies the evidence layer. Legal sign-off, CE-marking "
        "attestation and any remaining TO BE COMPLETED BY OPERATOR fields "
        "must be filled in by the provider before submission."
    )
    run.font.size = Pt(9)
    run.font.italic = True
    run.font.color.rgb = MUTED


# ── Framework-specific report generators ──

FRAMEWORK_TITLES = {
    "rbi_quarterly": ("RBI FREE-AI Compliance Report", "RBI FREE-AI (9 Recommendations, 77 Sub-Controls)"),
    "eu_annual": ("EU AI Act Annual Report", "EU AI Act (Articles 9-15, Article 13 Model Cards)"),
    "eu_annex_iv": ("EU AI Act Annex IV — Technical Documentation", "EU AI Act Annex IV (9 sections for high-risk AI systems)"),
    "gdpr_dpa": ("GDPR Data Protection Assessment", "GDPR (Articles 5-35, DPIA, Consent)"),
    "owasp_security": ("OWASP LLM Security Audit", "OWASP LLM Top 10 (All 10 Risks)"),
    "nist_rmf": ("NIST AI RMF Assessment", "US NIST AI RMF (GOVERN/MAP/MEASURE/MANAGE)"),
    "uk_framework": ("UK AI Framework Report", "UK AI Framework (5 Principles)"),
}

FRAMEWORK_CONTROLS = {
    "rbi_quarterly": {
        "Recommendation 16 - AI Governance": ["Q3 Versioning", "Q13 Compliance", "Q16 Dependencies", "Q30 Tool Permissions", "Q34 Confidentiality"],
        "Recommendation 17 - Product Approval": ["Q6 Autonomy Tiers", "Q12 Human Feedback"],
        "Recommendation 18 - Consumer Protection": ["Q19 User Consent", "Q15 Explainability", "Q25 PII/DLP", "Q31 Memory Governance"],
        "Recommendation 19 - Explainability": ["Q15 Explainability", "Q4 Audit Trail", "Q32 AI Provenance"],
        "Recommendation 20 - Data Governance": ["Q8 Data Security", "Q18 Multi-Tenancy", "Q26 Data Residency", "Q35 Data Flow Control"],
        "Recommendation 21 - Cybersecurity": ["Q23 Red Team", "Q8 Data Security", "Q20 Agent Auth", "Q29 Injection Firewall", "Q33 Rate Limiter"],
        "Recommendation 22 - Incident Reporting": ["Q27 Incident Escalation", "Q10 Drift Detection"],
        "Recommendation 23 - Audit": ["Q4 Audit Trail", "Q13 Compliance"],
        "Recommendation 24 - Monitoring": ["Q10 Drift Detection", "Q22 SLA Monitor", "Q7 Decision Quality", "Q28 Hallucination Guard"],
        "Recommendation 25 - Disclosures": ["Q15 Explainability", "Q19 User Consent", "Q32 AI Provenance"],
    },
    "eu_annual": {
        "Article 9 - Risk Management": ["Q6 Autonomy Tiers", "Q7 Decision Quality", "Q14 Fairness", "Q28 Hallucination Guard"],
        "Article 10 - Data Governance": ["Q8 Data Security", "Q18 Multi-Tenancy", "Q26 Data Residency", "Q31 Memory Governance", "Q35 Data Flow Control"],
        "Article 11 - Technical Documentation": ["Q3 Versioning", "Q4 Audit Trail"],
        "Article 12 - Record-keeping": ["Q4 Audit Trail", "Q13 Compliance"],
        "Article 13 - Transparency": ["Q15 Explainability", "Q19 User Consent", "Q32 AI Provenance"],
        "Article 14 - Human Oversight": ["Q6 Autonomy Tiers", "Q1 Loop Guard", "Q12 Human Feedback", "Q30 Tool Permissions"],
        "Article 15 - Accuracy & Robustness": ["Q23 Red Team", "Q10 Drift Detection", "Q9 Determinism", "Q28 Hallucination Guard", "Q29 Injection Firewall"],
        "Article 50 - AI Content Marking": ["Q32 AI Provenance"],
    },
    # Annex IV — Technical Documentation for high-risk AI systems (Reg. EU
    # 2024/1689, Annex IV points 1–9). Each section in the generated document
    # produces narrative text + relevant tables; the mapping below pins the
    # ACP controls that carry evidence for that section.
    "eu_annex_iv": {
        "1. General description of the AI system": ["Q32 AI Provenance", "Q3 Versioning"],
        "2. Elements of the AI system and development process": ["Q3 Versioning", "Q16 Dependencies", "Q4 Audit Trail"],
        "3. Monitoring, functioning and control": ["Q22 SLA Monitor", "Q10 Drift Detection", "Q7 Decision Quality", "Q28 Hallucination Guard"],
        "4. Risk management system (Article 9)": ["Q6 Autonomy Tiers", "Q14 Fairness", "Q27 Incident Escalation", "Q23 Red Team"],
        "5. Changes made through the lifecycle": ["Q3 Versioning", "Q4 Audit Trail", "Q10 Drift Detection"],
        "6. List of harmonised standards applied": ["Q13 Compliance"],
        "7. EU declaration of conformity": ["Q13 Compliance"],
        "8. Post-market monitoring plan (Article 72)": ["Q10 Drift Detection", "Q22 SLA Monitor", "Q27 Incident Escalation", "Q4 Audit Trail"],
        "9. Detailed risk assessment (Article 9, paragraphs 2-7)": ["Q6 Autonomy Tiers", "Q14 Fairness", "Q29 Injection Firewall", "Q23 Red Team", "Q25 PII/DLP"],
    },
    "gdpr_dpa": {
        "Article 5 - Principles": ["Q8 Data Security", "Q18 Multi-Tenancy", "Q15 Explainability", "Q34 Confidentiality"],
        "Article 6 - Lawful Processing": ["Q19 User Consent"],
        "Article 13 - Information to Data Subject": ["Q15 Explainability", "Q32 AI Provenance"],
        "Article 17 - Right to Erasure": ["Q31 Memory Governance"],
        "Article 22 - Automated Decision-making": ["Q6 Autonomy Tiers", "Q12 Human Feedback"],
        "Article 25 - Data Protection by Design": ["Q25 PII/DLP", "Q26 Data Residency", "Q34 Confidentiality"],
        "Article 32 - Security of Processing": ["Q8 Data Security", "Q20 Agent Auth", "Q29 Injection Firewall"],
        "Article 35 - DPIA": ["DPIA Wizard available in dashboard"],
        "Article 44 - Cross-border Transfers": ["Q35 Data Flow Control", "Q26 Data Residency"],
    },
    "owasp_security": {
        "LLM01 - Prompt Injection": ["Q8 Data Security", "Q2 Policy Engine", "Q29 Injection Firewall"],
        "LLM02 - Insecure Output": ["Q25 PII/DLP", "Q9 Determinism", "Q28 Hallucination Guard", "Q34 Confidentiality"],
        "LLM03 - Training Data Poisoning": ["Q10 Drift Detection", "Q14 Fairness"],
        "LLM04 - Model Denial of Service": ["Q1 Loop Guard", "Q11 Cost Optimization", "Q33 Rate Limiter"],
        "LLM05 - Supply Chain Vulnerabilities": ["Q16 Dependencies", "Q23 Red Team"],
        "LLM06 - Sensitive Information": ["Q25 PII/DLP", "Q8 Data Security", "Q34 Confidentiality", "Q31 Memory Governance"],
        "LLM07 - Insecure Plugin Design": ["Q20 Agent Auth", "Q6 Autonomy Tiers", "Q30 Tool Permissions"],
        "LLM08 - Excessive Agency": ["Q6 Autonomy Tiers", "Q1 Loop Guard", "Q30 Tool Permissions"],
        "LLM09 - Overreliance": ["Q12 Human Feedback", "Q15 Explainability", "Q28 Hallucination Guard"],
        "LLM10 - Model Theft": ["Q20 Agent Auth", "Q8 Data Security"],
    },
    "nist_rmf": {
        "GOVERN - Policies & Accountability": ["Q2 Policy Engine", "Q13 Compliance", "Q30 Tool Permissions", "Q34 Confidentiality"],
        "MAP - Context & Risk": ["Q6 Autonomy Tiers", "Q7 Decision Quality", "Q32 AI Provenance"],
        "MEASURE - Assessment & Metrics": ["Q10 Drift Detection", "Q22 SLA Monitor", "Q14 Fairness", "Q28 Hallucination Guard"],
        "MANAGE - Risk Response": ["Q27 Incident Escalation", "Q23 Red Team", "Q1 Loop Guard", "Q33 Rate Limiter"],
    },
    "uk_framework": {
        "Safety, security, robustness": ["Q23 Red Team", "Q8 Data Security", "Q1 Loop Guard", "Q29 Injection Firewall", "Q33 Rate Limiter"],
        "Appropriate transparency": ["Q15 Explainability", "Q4 Audit Trail", "Q32 AI Provenance"],
        "Fairness": ["Q14 Fairness", "Q19 User Consent", "Q28 Hallucination Guard"],
        "Accountability & governance": ["Q13 Compliance", "Q27 Incident Escalation", "Q34 Confidentiality"],
        "Contestability & redress": ["Q12 Human Feedback", "Q6 Autonomy Tiers", "Q31 Memory Governance"],
    },
}


def generate_report(
    report_type: str,
    agents: list[dict],
    compliance_data: dict,
    audit_entries: list[dict],
    dlp_stats: dict | None = None,
    incident_stats: dict | None = None,
    rbi_checklist: list[dict] | None = None,
    vuln_stats: dict | None = None,
    complaint_stats: dict | None = None,
    control_statuses: list[dict] | None = None,
) -> bytes:
    """Generate a Word document report for the given framework.

    Returns bytes of the .docx file.
    """
    title_info = FRAMEWORK_TITLES.get(report_type, ("Compliance Report", "General"))
    report_title, framework_name = title_info
    period = f"Q{(datetime.now().month - 1) // 3 + 1} {datetime.now().year}"
    controls_map = FRAMEWORK_CONTROLS.get(report_type, {})

    doc = Document()
    _style_doc(doc)
    _add_header_footer(doc, report_title)
    _add_title_page(doc, report_title, framework_name, period)

    # ── Executive Summary ──
    doc.add_heading("Executive Summary", level=1)
    doc.add_paragraph(
        f"This report provides a comprehensive assessment of AI agent governance "
        f"under the {framework_name} framework for the reporting period {period}. "
        f"The assessment covers {len(agents)} registered AI agent(s) across "
        f"{len(set(a.get('bu', 'default') for a in agents))} business unit(s)."
    )

    # Key metrics
    total_events = len(audit_entries)
    blocked = sum(1 for a in audit_entries if not a.get("allowed"))
    compliance_scores = compliance_data.get("frameworks", {})

    _add_table(doc, ["Metric", "Value"], [
        ["Registered Agents", str(len(agents))],
        ["Total Governance Events", f"{total_events:,}"],
        ["Events Blocked", f"{blocked:,}"],
        ["Block Rate", f"{blocked / max(total_events, 1) * 100:.1f}%"],
        ["Report Period", period],
        ["Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
    ])

    # ── Compliance Scores ──
    if compliance_scores:
        doc.add_heading("Compliance Scores by Framework", level=1)
        rows = []
        for fw, data in compliance_scores.items():
            score = data.get("score", 0) if isinstance(data, dict) else data
            status = "COMPLIANT" if score >= 80 else "NEEDS ATTENTION" if score >= 50 else "NON-COMPLIANT"
            rows.append([fw.replace("_", " ").upper(), f"{score}%", status])
        _add_table(doc, ["Framework", "Score", "Status"], rows)

    # ── Controls Mapping ──
    doc.add_heading(f"{framework_name} — Controls Mapping", level=1)
    doc.add_paragraph(
        f"The following table maps {framework_name} requirements to AEGIS governance controls."
    )

    if controls_map:
        rows = []
        for req, controls in controls_map.items():
            rows.append([req, ", ".join(controls), "Active"])
        _add_table(doc, ["Requirement", "AEGIS Controls", "Status"], rows)

    doc.add_page_break()

    # ── Annex IV dedicated sections (EU AI Act high-risk systems) ──
    if report_type == "eu_annex_iv":
        _add_annex_iv_sections(
            doc, agents, audit_entries, dlp_stats, incident_stats, control_statuses
        )

    # ── Per-Agent Reports ──
    doc.add_heading("Agent-wise Compliance Report", level=1)
    for agent in agents:
        agent_audit = [a for a in audit_entries if a.get("agent", a.get("agent_id", "")) == agent.get("id", "")]
        _add_agent_section(doc, agent, compliance_data, agent_audit)

    # ── DLP Summary ──
    if dlp_stats:
        doc.add_page_break()
        doc.add_heading("PII / Data Loss Prevention Summary", level=1)
        _add_table(doc, ["Metric", "Value"], [
            ["Total Scanned", str(dlp_stats.get("total_scanned", 0))],
            ["PII Blocked", str(dlp_stats.get("total_blocked", 0))],
            ["PII Redacted", str(dlp_stats.get("total_redacted", 0))],
        ])

    # ── Incident Summary ──
    if incident_stats:
        doc.add_heading("Incident Summary", level=1)
        _add_table(doc, ["Metric", "Value"], [
            ["Total Incidents", str(incident_stats.get("total", 0))],
            ["P1 Critical", str(incident_stats.get("p1", 0))],
            ["P2 High", str(incident_stats.get("p2", 0))],
            ["Avg MTTR (hours)", f"{incident_stats.get('avg_mttr_hours', 0):.1f}"],
        ])

    # ── AI System Inventory (Rec 23) ──
    if report_type == "rbi_quarterly":
        doc.add_page_break()
        doc.add_heading("AI System Inventory (Rec 23)", level=1)
        doc.add_paragraph(
            "Complete inventory of all AI systems registered under AEGIS governance."
        )
        inv_rows = []
        for a in agents:
            inv_rows.append([
                a.get("name") or a.get("agent_code", ""),
                a.get("bu") or a.get("business_unit", "default"),
                a.get("process_name", ""),
                a.get("framework", ""),
                a.get("autonomy_tier", ""),
                a.get("risk", "MEDIUM"),
                a.get("status", "active"),
            ])
        _add_table(doc, ["Agent Name", "Business Unit", "Process", "Framework", "Tier", "Risk", "Status"], inv_rows)

    # ── 77 Sub-Control Checklist (All Recs) ──
    if report_type == "rbi_quarterly" and rbi_checklist:
        doc.add_page_break()
        doc.add_heading("RBI FREE-AI 77 Sub-Control Checklist", level=1)
        doc.add_paragraph(
            "Status of each sub-control as per RBI FREE-AI framework. "
            "Evidence and owner details available in the dashboard."
        )
        checklist_rows = []
        compliant = 0
        for item in rbi_checklist:
            status = item.get("status", "not_started")
            if status in ("compliant", "implemented"):
                compliant += 1
            checklist_rows.append([
                item.get("sub_control", ""),
                item.get("title", "")[:50],
                status.upper().replace("_", " "),
                item.get("reviewed_by", "") or "-",
            ])
        doc.add_paragraph(
            f"Coverage: {compliant}/{len(rbi_checklist)} sub-controls compliant "
            f"({round(compliant / max(len(rbi_checklist), 1) * 100)}%)"
        )
        _add_table(doc, ["Sub-Control", "Title", "Status", "Reviewed By"], checklist_rows)

    # ── Vulnerability Assessment (Rec 21) ──
    if vuln_stats:
        doc.add_page_break()
        doc.add_heading("Vulnerability Assessment (Rec 21)", level=1)
        doc.add_paragraph(
            "AEGIS Vulnerability Scanner results from onboarding scans and continuous re-scanning."
        )
        _add_table(doc, ["Metric", "Value"], [
            ["Total Vulnerabilities", str(vuln_stats.get("total", 0))],
            ["Critical (CVSS 9+)", str(vuln_stats.get("critical", 0))],
            ["High (CVSS 7-8.9)", str(vuln_stats.get("high", 0))],
            ["Medium (CVSS 4-6.9)", str(vuln_stats.get("medium", 0))],
            ["Low (CVSS <4)", str(vuln_stats.get("low", 0))],
            ["Red Team Pass Rate", f"{vuln_stats.get('redteam_pass_rate', 0)}%"],
        ])

    # ── Customer Complaints (Rec 18) ──
    if complaint_stats:
        doc.add_page_break()
        doc.add_heading("Customer Complaints — AI Decisions (Rec 18)", level=1)
        doc.add_paragraph(
            "Summary of customer complaints related to AI-driven decisions, "
            "as required by RBI Recommendation 18 (Consumer Protection)."
        )
        _add_table(doc, ["Metric", "Value"], [
            ["Total Complaints", str(complaint_stats.get("total", 0))],
            ["Resolved", str(complaint_stats.get("resolved", 0))],
            ["Resolution Rate", f"{complaint_stats.get('resolution_rate', 0)}%"],
            ["Avg Resolution Time", f"{complaint_stats.get('avg_resolution_hours', 0):.0f} hours"],
            ["SLA Compliance", f"{complaint_stats.get('sla_compliance_rate', 0)}%"],
            ["Escalated to RBI", str(complaint_stats.get("escalated_to_rbi", 0))],
        ])
        by_type = complaint_stats.get("by_type", {})
        if by_type:
            doc.add_heading("Complaints by Type", level=3)
            _add_table(doc, ["Type", "Count"],
                       [[t.replace("_", " ").title(), str(c)] for t, c in by_type.items()])

    # ── Data Governance (Rec 20) ──
    if dlp_stats:
        doc.add_page_break()
        doc.add_heading("Data Governance & PII Protection (Rec 20)", level=1)
        doc.add_paragraph(
            "PII detection, data classification, and cross-border data flow controls."
        )
        _add_table(doc, ["Metric", "Value"], [
            ["Total Data Scanned", str(dlp_stats.get("total_scanned", 0))],
            ["PII Instances Blocked", str(dlp_stats.get("total_blocked", 0))],
            ["PII Instances Redacted", str(dlp_stats.get("total_redacted", 0))],
        ])
        by_type = dlp_stats.get("by_type", {})
        if by_type:
            doc.add_heading("PII by Type", level=3)
            _add_table(doc, ["PII Type", "Count"],
                       [[t, str(c)] for t, c in by_type.items()])

    # ── Model Performance (Rec 24) ──
    if report_type == "rbi_quarterly" and agents:
        doc.add_page_break()
        doc.add_heading("Model Performance & Drift Monitoring (Rec 24)", level=1)
        perf_rows = []
        for a in agents:
            perf_rows.append([
                a.get("name") or a.get("agent_code", ""),
                f"{a.get('accuracy', 0) * 100:.1f}%",
                f"{a.get('override_rate', 0) * 100:.1f}%",
                str(a.get("tool_calls", 0)),
                f"${a.get('cost_usd', 0):.2f}",
                a.get("status", "active"),
            ])
        _add_table(doc, ["Agent", "Accuracy", "Override Rate", "Tool Calls", "Cost", "Status"], perf_rows)

    # ── 35 Controls Status ──
    if control_statuses:
        doc.add_page_break()
        doc.add_heading("35 Governance Controls Status", level=1)
        ctrl_rows = []
        active = sum(1 for c in control_statuses if c.get("status") == "active")
        warning = sum(1 for c in control_statuses if c.get("status") == "warning")
        doc.add_paragraph(
            f"Active: {active} | Warning: {warning} | Total: {len(control_statuses)}"
        )
        for c in control_statuses[:35]:
            ctrl_rows.append([
                c.get("control_name", ""),
                c.get("status", "inactive").upper(),
                c.get("agent_id", "")[:20],
            ])
        _add_table(doc, ["Control", "Status", "Agent"], ctrl_rows)

    # ── Incident Detail (Rec 22) ──
    if incident_stats:
        if not any("Incident" in p.text for p in doc.paragraphs[-10:]):
            doc.add_heading("Incident Summary (Rec 22)", level=1)
        _add_table(doc, ["Metric", "Value"], [
            ["Total Incidents", str(incident_stats.get("total", 0))],
            ["P1 Critical", str(incident_stats.get("p1", 0))],
            ["P2 High", str(incident_stats.get("p2", 0))],
            ["P3 Medium", str(incident_stats.get("p3", 0))],
            ["P4 Low", str(incident_stats.get("p4", 0))],
            ["Avg MTTR (hours)", f"{incident_stats.get('avg_mttr_hours', 0):.1f}"],
        ])

    # ── Sign-off ──
    doc.add_page_break()
    doc.add_heading("Sign-off", level=1)
    doc.add_paragraph("This report has been auto-generated by the AEGIS AI Governance Platform.")
    doc.add_paragraph()

    _add_table(doc, ["Role", "Name", "Signature", "Date"], [
        ["CISO", "", "", ""],
        ["DPO", "", "", ""],
        ["Compliance Officer", "", "", ""],
        ["BU Head", "", "", ""],
    ])

    doc.add_paragraph()
    p = doc.add_paragraph()
    run = p.add_run("Generated by AEGIS AI Governance Platform | admin@acpgovernance.com")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    run.font.italic = True

    # Export to bytes
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
