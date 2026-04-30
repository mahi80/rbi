"""Articles 11, 13, 17, 43 — documentation-template-driven.

Articles that produce structured documentation rather than runtime evidence.
Article 11 (technical doc) and Article 13 (transparency) pull from agent
metadata; Article 17 (QMS) and Article 43 (conformity assessment) produce
templates the customer fills.
"""
from __future__ import annotations

import io

from reportlab.platypus import PageBreak, Spacer
from reportlab.lib.units import cm

from .. import style as st


def _common_header(article_no: str, article_title: str, summary: str,
                    agent: dict, scorecard_row: dict, styles) -> list:
    story = st.cover_block(
        title=f"Article {article_no} — {article_title}",
        subtitle="EU AI Act compliance documentation",
        agent_code=agent.get("agent_code") or agent.get("id", "—"),
        styles=styles,
    )
    story.append(st.section_title("Article requirement", styles))
    story.append(st.body(summary, styles))
    return story


def generate_article_11(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 11 — Technical documentation. The big one."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 11 — Technical documentation ({agent.get('agent_code', '')})")

    story = _common_header(
        "11", "Technical documentation",
        "Technical documentation drawn up before the high-risk AI system is placed on the market. "
        "Demonstrates compliance with Section 2 requirements; updated throughout the system's "
        "lifecycle (Article 11 + Annex IV).",
        agent, scorecard_row, styles,
    )

    gov = evidence.get("governance_config") or {}
    story.append(st.section_title("1. General description of the AI system", styles))
    rows = [
        ("Agent code", str(agent.get("agent_code", "—"))),
        ("Name", str(agent.get("name", "—"))),
        ("Business unit", str(agent.get("bu", "—"))),
        ("Framework", str(agent.get("framework", "—"))),
        ("Criticality", str(agent.get("criticality", "—"))),
        ("Autonomy tier", str(gov.get("autonomy_tier", "—"))),
        ("Process name", str(gov.get("process_name", "—"))),
        ("Risk level", str(gov.get("risk_level", "—"))),
    ]
    story.append(st.kv_table(rows))

    story.append(st.section_title("2. Detailed description of the elements and processes", styles))
    enabled = sorted(evidence.get("enabled_controls") or [])
    story.append(st.body(
        f"The system runs {len(enabled)} ACP runtime controls: {', '.join(enabled) if enabled else '—'}. "
        "Each control fires inline at request time (sub-100ms) and emits an audit row.", styles))

    story.append(st.section_title("3. Risk classification", styles))
    classification = evidence.get("classification") or {}
    rows = [
        ("EU AI Act risk tier", str(classification.get("tier", "—"))),
        ("Classification rationale",
         str(classification.get("rationale") or "—")[:300]),
        ("Annex III categories",
         ", ".join(classification.get("answers", {}).get("annex_iii_categories", [])) or "—"),
        ("Article 6(3) exemption claimed",
         str(classification.get("answers", {}).get("claims_exemption", False))),
    ]
    story.append(st.kv_table(rows))

    story.append(PageBreak())
    story.append(st.section_title("4. Performance metrics + post-market monitoring", styles))
    cyber = evidence.get("cyber_risk_score")
    rows = [
        ("Cyber risk score",
         str(cyber) if cyber is not None else "Not yet computed"),
        ("Audit log rows in 12mo window",
         str(len(evidence.get("audit_log_rows") or []))),
        ("Trace spans in 12mo window",
         str(len(evidence.get("trace_rows") or []))),
        ("Incidents in 12mo window",
         str(len(evidence.get("incident_rows") or []))),
    ]
    story.append(st.kv_table(rows))

    story.append(st.section_title("5. Lifecycle change-management process", styles))
    story.append(st.body(
        "All changes to the agent's governance configuration are logged via "
        "OnboardingAuditTrailModel — every diff is recorded with operator identity, timestamp, and "
        "(if applicable) the linked PR / deployment ID. Re-classification under EU AI Act triggers "
        "a re-assessment automatically.", styles))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_13(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 13 — Transparency and provision of information to deployers."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 13 — Transparency ({agent.get('agent_code', '')})")

    story = _common_header(
        "13", "Transparency and provision of information to deployers",
        "The AI system is designed and developed transparently so deployers can interpret outputs "
        "and use them appropriately. Instructions for use accompany the system (Article 13).",
        agent, scorecard_row, styles,
    )

    gov = evidence.get("governance_config") or {}
    story.append(st.section_title("Instructions for use — operator-facing summary", styles))
    rows = [
        ("Intended purpose",
         str(gov.get("intended_purpose") or gov.get("process_name") or "—")),
        ("Performance characteristics",
         "Sub-100ms governance decisions; 99.9% uptime SLA on heartbeat; deterministic Q4 traces"),
        ("Known limitations",
         "Limited to English-language prompts unless framework adapter explicitly enables others. "
         "Cyber-risk components depend on the AEGIS scanner refresh cadence (24h)."),
        ("AI disclosure flag",
         str(gov.get("ai_disclosure_enabled", False))),
        ("Output interpretation",
         "Each Q-control emits a structured rationale (control_name + violation_type + severity); "
         "narrative summary in response_summary."),
    ]
    story.append(st.kv_table(rows))

    story.append(st.section_title("Article 50 transparency obligations", styles))
    is_chatbot = bool(gov.get("is_chatbot") or gov.get("ai_disclosure_enabled"))
    if is_chatbot:
        story.append(st.body(
            "This system is generative or interacts with humans as if it were one. Article 50 "
            "transparency notice is enabled — users are informed they are interacting with AI; "
            "synthetic content is machine-readable as such.", styles))
    else:
        story.append(st.body(
            "This system is not generative or chatbot-style — Article 50 disclosure obligations "
            "do not apply.", styles))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_17(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 17 — Quality Management System (template — customer fills)."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 17 — QMS template ({agent.get('agent_code', '')})")

    story = _common_header(
        "17", "Quality management system",
        "The provider establishes a QMS ensuring compliance with this Regulation — strategy, "
        "design control, data management, post-market monitoring, communication with authorities "
        "(Article 17).",
        agent, scorecard_row, styles,
    )

    story.append(st.section_title("Template — provider completes the highlighted fields", styles))
    story.append(st.muted(
        "Note: ACP provides the runtime evidence (audit log, traces, post-market monitoring data). "
        "The QMS narrative — organizational policies, role assignments, escalation chains — is "
        "supplied by the provider's compliance team. Each row below is a section of the QMS.",
        styles))

    qms_sections = [
        ("Compliance strategy", "[ Provider to fill: how this AI system fits the org's overall AI strategy + EU compliance plan ]"),
        ("Design control procedures", "[ Provider to fill: change-management for the agent's governance config ]"),
        ("Verification + validation", "Reuses ACP runtime: Q23 RedTeam + Q14 Fairness + Q10 DriftDetection."),
        ("Data management procedures", "Reuses ACP runtime: Q25 PIIScanner + governance_config.pii_handling + memory_retention_days."),
        ("Technical documentation maintenance", "Reuses ACP runtime: Article 11 PDF in this pack is auto-regenerated on demand."),
        ("Record-keeping procedures", "Reuses ACP runtime: 04_record_keeping/audit_log.csv in this pack."),
        ("Post-market monitoring system", "Reuses ACP runtime: Q10 + heartbeat + cyber-risk hourly scan + mascot detectors."),
        ("Incident reporting workflow", "Reuses ACP runtime: IncidentModel + Article 73 register."),
        ("Communication with authorities", "[ Provider to fill: contact persons, supervisor authority registration ]"),
        ("Resource management", "[ Provider to fill: roles, budget, training, segregation of duties ]"),
        ("Accountability framework", "[ Provider to fill: AI ethics committee, board oversight ]"),
    ]
    story.append(st.evidence_table(
        ["Section", "Content"],
        [[s, content] for s, content in qms_sections],
        col_widths=[5 * cm, 12 * cm],
    ))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_43(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 43 — Conformity assessment checklist (auto-checked + manual)."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 43 — Conformity checklist ({agent.get('agent_code', '')})")

    story = _common_header(
        "43", "Conformity assessment",
        "Conformity assessment procedure based on internal control (most Annex III high-risk systems) "
        "or third-party assessment by a notified body (biometric + critical infrastructure systems) "
        "(Article 43).",
        agent, scorecard_row, styles,
    )

    classification = evidence.get("classification") or {}
    tier = classification.get("tier")
    enabled = evidence.get("enabled_controls") or set()
    latest = evidence.get("latest_assessment") or {}

    def _check(condition: bool) -> str:
        return "✓ MET" if condition else "✗ NOT MET"

    story.append(st.section_title("Auto-checked items (verifiable from runtime evidence)", styles))
    auto_items = [
        ("Risk-tier classification recorded",
         _check(bool(tier))),
        ("Article 9 — risk management mitigation in place",
         _check("Q9" in enabled or "Q14" in enabled)),
        ("Article 10 — Q14 Fairness / Q25 PIIScanner enabled",
         _check("Q14" in enabled and "Q25" in enabled)),
        ("Article 11 — technical documentation generated",
         "✓ MET (this pack — 03_technical_documentation.pdf)"),
        ("Article 12 — automatic logging operational",
         _check("Q4" in enabled)),
        ("Article 14 — human oversight enabled",
         _check("Q5" in enabled)),
        ("Article 15 — accuracy + robustness + cybersecurity",
         _check(all(c in enabled for c in ["Q1", "Q10", "Q23", "Q29", "Q36"]))),
        ("Article 72 — post-market monitoring",
         _check("Q10" in enabled)),
        ("Overall scorecard ≥ 85%",
         _check((latest.get("overall_score") or 0) >= 0.85)),
    ]
    story.append(st.evidence_table(
        ["Conformity item", "Status"], auto_items,
        col_widths=[12 * cm, 5 * cm],
    ))

    story.append(st.section_title("Manual items (provider attests)", styles))
    manual_items = [
        ("EU declaration of conformity drafted (Article 47)", "[ ] Provider to attest"),
        ("CE marking applied (Article 48)", "[ ] Provider to attest"),
        ("Registration in EU database (Article 49 + 71)", "[ ] Provider to attest"),
        ("Quality Management System documented (Article 17)", "[ ] See 08_quality_mgmt_system.pdf"),
        ("Notified body engaged (if biometric / critical infra)", "[ ] Provider to attest if applicable"),
        ("Authorised representative appointed (Article 22)", "[ ] Provider to attest if EU establishment lacking"),
    ]
    story.append(st.evidence_table(
        ["Conformity item", "Status"], manual_items,
        col_widths=[12 * cm, 5 * cm],
    ))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()
