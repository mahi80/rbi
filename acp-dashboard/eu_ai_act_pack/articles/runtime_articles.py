"""Articles 9, 10, 12, 14, 15, 72, 73 — runtime-evidence-driven.

These articles consume live data (audit log, traces, incidents, governance
config, cyber-risk score) and render evidence tables. Each generator follows
the same shape:

    generate_article_NN(agent, evidence, scorecard_row) -> bytes
        - agent: dict from AgentModel.to_dict()
        - evidence: full evidence dict from gather_evidence()
        - scorecard_row: per-article row from compute_scorecard().articles

Sections per PDF:
    Cover · Article requirement · ACP controls satisfying · Evidence · Gaps · Footer
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.platypus import PageBreak, Spacer
from reportlab.lib.units import cm

from .. import style as st


def _common_header(article_no: str, article_title: str, article_summary: str,
                    agent: dict, scorecard_row: dict, styles) -> list:
    story = st.cover_block(
        title=f"Article {article_no} — {article_title}",
        subtitle="EU AI Act compliance evidence",
        agent_code=agent.get("agent_code") or agent.get("id", "—"),
        styles=styles,
    )
    story.append(st.section_title("Article requirement", styles))
    story.append(st.body(article_summary, styles))

    story.append(st.section_title("ACP controls satisfying this article", styles))
    required = scorecard_row.get("controls_required") or []
    present = scorecard_row.get("controls_present") or []
    missing = scorecard_row.get("controls_missing") or []
    if required:
        rows = [
            ("Required (per article map)", ", ".join(required)),
            ("Currently enabled", ", ".join(present) if present else "—"),
            ("Missing (gap)", ", ".join(missing) if missing else "—"),
            ("Article coverage score",
             f"{int((scorecard_row.get('score') or 0) * 100)}%"),
        ]
    else:
        rows = [
            ("Required (per article map)",
             "No runtime control — evidence is rendered from agent metadata + this PDF."),
            ("Article coverage score",
             f"{int((scorecard_row.get('score') or 0) * 100)}%"),
        ]
    story.append(st.kv_table(rows))
    return story


def _footer(agent: dict, styles) -> list:
    return [Spacer(1, 0.6 * cm),
            st.footer_meta(agent.get("agent_code") or "—", styles)]


def generate_article_09(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 9 — Risk management system."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 9 — Risk management plan ({agent.get('agent_code', '')})")

    story = _common_header(
        "9", "Risk management system",
        "A continuous risk-management process across the AI system's lifecycle: "
        "identification, estimation, evaluation, and mitigation of foreseeable risks "
        "(Article 9, Regulation (EU) 2024/1689).",
        agent, scorecard_row, styles,
    )

    story.append(st.section_title("Identified risks (last 12 months)", styles))
    incidents = evidence.get("incident_rows") or []
    if incidents:
        headers = ["Severity", "Type", "Title", "Status", "Created"]
        rows = [
            [str(i.get("severity", "—")),
             str(i.get("incident_type") or i.get("type") or "—"),
             (str(i.get("title") or i.get("description", "—"))[:80]),
             str(i.get("status", "—")),
             str(i.get("created_at", "—"))[:10]]
            for i in incidents[:25]
        ]
        story.append(st.evidence_table(headers, rows,
            col_widths=[2 * cm, 3 * cm, 7 * cm, 2.5 * cm, 2.5 * cm]))
    else:
        story.append(st.body("No incidents recorded in the last 12 months. "
                              "Risk register is otherwise maintained via Q9 Determinism + "
                              "Q14 Fairness automated runtime checks.", styles))

    story.append(st.section_title("Mitigation controls in place", styles))
    enabled = sorted(evidence.get("enabled_controls") or [])
    story.append(st.body(
        f"The agent runs {len(enabled)} ACP runtime controls: {', '.join(enabled) if enabled else '—'}. "
        f"Each control fires inline (sub-100ms) and emits an audit row that is replayable.", styles))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_10(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 10 — Data and data governance."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 10 — Data governance ({agent.get('agent_code', '')})")

    story = _common_header(
        "10", "Data and data governance",
        "Training, validation, and testing datasets must meet quality criteria — relevant, "
        "sufficiently representative, and examined for bias. Data-governance practices must be "
        "documented (Article 10).",
        agent, scorecard_row, styles,
    )

    gov = evidence.get("governance_config") or {}
    story.append(st.section_title("Data governance configuration", styles))
    rows = [
        ("PII handling mode", str(gov.get("pii_handling") or gov.get("memory_pii_mode") or "—")),
        ("Memory retention (days)", str(gov.get("memory_retention_days") or "—")),
        ("Cross-BU consent", str(gov.get("cross_bu_consent", "—"))),
        ("Q14 Fairness", "ENABLED" if "Q14" in (evidence.get("enabled_controls") or set()) else "DISABLED"),
        ("Q25 PIIScanner", "ENABLED" if "Q25" in (evidence.get("enabled_controls") or set()) else "DISABLED"),
        ("Q10 DriftDetection", "ENABLED" if "Q10" in (evidence.get("enabled_controls") or set()) else "DISABLED"),
    ]
    story.append(st.kv_table(rows))

    story.append(st.section_title("Bias examination", styles))
    if "Q14" in (evidence.get("enabled_controls") or set()):
        story.append(st.body(
            "Q14 Fairness runs at every request, comparing outcome distributions across protected "
            "attributes declared in the agent's governance config. Findings are logged to the audit "
            "stream and surfaced in the runtime monitor.", styles))
    else:
        story.append(st.body(
            "Q14 Fairness is not currently enabled on this agent. EU AI Act Article 10(2)(f) requires "
            "examination of bias likely to affect health, safety, or fundamental rights. Enable Q14 "
            "before placing the system on the EU market.", styles))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_12(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 12 — Record-keeping (logs).

    The detailed evidence is in the CSV exports under 04_record_keeping/.
    This PDF is a one-pager pointing the auditor at those CSVs.
    """
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 12 — Record-keeping ({agent.get('agent_code', '')})")

    story = _common_header(
        "12", "Record-keeping",
        "Automatic logging of events ('logs') over the system's lifetime, ensuring traceability "
        "of functioning appropriate to intended purpose (Article 12).",
        agent, scorecard_row, styles,
    )

    audit_count = len(evidence.get("audit_log_rows") or [])
    trace_count = len(evidence.get("trace_rows") or [])
    since = (evidence.get("since") or "")[:10]

    story.append(st.section_title("Evidence artifacts in this pack", styles))
    rows = [
        ("audit_log.csv (04_record_keeping/)",
         f"{audit_count} rows since {since} — every governance decision (BLOCK / WARN / ALLOW)."),
        ("q4_traces.csv (04_record_keeping/)",
         f"{trace_count} rows since {since} — every LLM call (inputs, outputs, tokens, cost)."),
        ("Trace replay capability",
         "Q4 trace spans are deterministic — every audit row links to the exact prompt + context "
         "that produced the decision."),
    ]
    story.append(st.kv_table(rows))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_14(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 14 — Human oversight."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 14 — Human oversight ({agent.get('agent_code', '')})")

    story = _common_header(
        "14", "Human oversight",
        "Effective oversight by natural persons during the period the AI system is in use — humans "
        "must be able to decide not to use, override, or reverse the output (Article 14).",
        agent, scorecard_row, styles,
    )

    story.append(st.section_title("Oversight mechanisms in place", styles))
    enabled = evidence.get("enabled_controls") or set()
    has_q5 = "Q5" in enabled
    rows = [
        ("Q5 HumanInLoop control",
         "ENABLED — approval gate fires inline" if has_q5 else "DISABLED — gap, see 12_gap_analysis.pdf"),
        ("Approval workflow",
         "Operators with `admin` or `cio` role can pause / override / unpause via /agents/{id}/monitor"),
        ("Pause state",
         "Persisted on agents.paused_at — heartbeat returns 423 Locked when set, "
         "halting the agent's LLM calls until an admin unpauses with rationale."),
        ("Audit trail",
         "Every pause / override / unpause is recorded in the audit_log with operator identity."),
    ]
    story.append(st.kv_table(rows))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_15(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 15 — Accuracy, robustness, cybersecurity."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 15 — Accuracy + robustness ({agent.get('agent_code', '')})")

    story = _common_header(
        "15", "Accuracy, robustness, cybersecurity",
        "Appropriate level of accuracy, robustness, and cybersecurity throughout the lifecycle. "
        "Resilient against errors, faults, and inconsistencies; resistant to data poisoning and "
        "adversarial examples (Article 15).",
        agent, scorecard_row, styles,
    )

    enabled = evidence.get("enabled_controls") or set()
    cyber_score = evidence.get("cyber_risk_score")
    components = evidence.get("cyber_risk_components") or []

    story.append(st.section_title("Cybersecurity posture", styles))
    rows = [
        ("Cyber risk score (0-100, lower = better)",
         str(cyber_score) if cyber_score is not None else "Not yet computed"),
        ("Q1 LoopGuard (runaway protection)", "ENABLED" if "Q1" in enabled else "DISABLED"),
        ("Q23 RedTeam (pre-deploy adversarial)", "ENABLED" if "Q23" in enabled else "DISABLED"),
        ("Q29 InjectionFirewall (prompt injection)", "ENABLED" if "Q29" in enabled else "DISABLED"),
        ("Q36 MCPServerTrust (supply-chain)", "ENABLED" if "Q36" in enabled else "DISABLED"),
        ("Q10 DriftDetection (accuracy regression)", "ENABLED" if "Q10" in enabled else "DISABLED"),
    ]
    story.append(st.kv_table(rows))

    if components:
        story.append(st.section_title("Cyber risk components", styles))
        headers = ["Component", "Score", "Notes"]
        rows = [[
            str(c.get("name", "—")),
            str(c.get("score", "—")),
            str(c.get("notes", ""))[:60],
        ] for c in components[:15]]
        story.append(st.evidence_table(headers, rows, col_widths=[5 * cm, 2 * cm, 10 * cm]))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_72(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 72 — Post-market monitoring."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 72 — Post-market monitoring ({agent.get('agent_code', '')})")

    story = _common_header(
        "72", "Post-market monitoring",
        "The provider establishes and documents a post-market monitoring system — collects and "
        "analyzes data on system performance throughout its lifetime; reports to deployers (Article 72).",
        agent, scorecard_row, styles,
    )

    enabled = evidence.get("enabled_controls") or set()
    story.append(st.section_title("Continuous monitoring in place", styles))
    rows = [
        ("Q10 DriftDetection",
         "ENABLED — baseline comparison + retraining triggers" if "Q10" in enabled else "DISABLED"),
        ("Heartbeat cadence",
         "Every 10 seconds (outbound HTTPS); pause-state visible to operators in real time"),
        ("Cyber risk hourly scan",
         "Every agent rescored against latest threat-intel feed every hour"),
        ("Mascot detector cadence",
         "Q (the SOC analyst) sweeps every agent every 30s; alerts cross-correlated"),
        ("Reporting to deployers",
         "Daily morning_digest email + real-time mascot alerts via Slack/Teams (config dependent)"),
    ]
    story.append(st.kv_table(rows))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()


def generate_article_73(agent: dict, evidence: dict, scorecard_row: dict) -> bytes:
    """Article 73 — Reporting of serious incidents."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(buf, title=f"Article 73 — Incident register ({agent.get('agent_code', '')})")

    story = _common_header(
        "73", "Reporting of serious incidents",
        "The provider reports any serious incident to the market surveillance authorities of the "
        "Member States where it occurred — within 15 days (or shorter for critical infrastructure / "
        "widespread infringement) (Article 73).",
        agent, scorecard_row, styles,
    )

    incidents = evidence.get("incident_rows") or []
    story.append(st.section_title(f"Incident register — {len(incidents)} entries (last 12 months)", styles))
    if incidents:
        headers = ["Date", "Severity", "Type", "Title", "Status", "Resolved at"]
        rows = [[
            str(i.get("created_at", "—"))[:10],
            str(i.get("severity", "—")),
            str(i.get("incident_type") or i.get("type") or "—"),
            (str(i.get("title") or i.get("description", "—"))[:50]),
            str(i.get("status", "—")),
            str(i.get("resolved_at", "—") or "open")[:10],
        ] for i in incidents[:50]]
        story.append(st.evidence_table(headers, rows,
            col_widths=[2.2 * cm, 1.8 * cm, 2.5 * cm, 5 * cm, 2 * cm, 2.5 * cm]))
    else:
        story.append(st.body(
            "No incidents recorded in the last 12 months. The provider attests that no serious "
            "incident has occurred that would have triggered Article 73 reporting.", styles))

    story.append(PageBreak())
    story.append(st.section_title("Reporting workflow", styles))
    story.append(st.body(
        "Each incident, once classified as 'serious' under Article 3(49), is escalated through the "
        "ACP incident management workflow. The escalated_to_authority flag on the IncidentModel marks "
        "the row as reported to the relevant Member State authority. Notification is the provider's "
        "responsibility — ACP surfaces the obligation but does not auto-submit to authorities.", styles))

    story.extend(_footer(agent, styles))
    doc.build(story)
    return buf.getvalue()
