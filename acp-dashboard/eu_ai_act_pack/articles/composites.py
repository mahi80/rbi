"""Cross-article composites — executive summary + gap analysis.

These two PDFs aggregate across all article rows from the scorecard rather
than rendering one article in detail. Generated last (after all per-article
generators run) so they reflect the full assessment state.
"""
from __future__ import annotations

import io

from reportlab.platypus import PageBreak, Spacer
from reportlab.lib.units import cm

from .. import style as st


def generate_executive_summary(agent: dict, evidence: dict, scorecard: dict) -> bytes:
    """One PDF, one row per article — the board-deck artifact."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(
        buf, title=f"EU AI Act executive summary ({agent.get('agent_code', '')})",
    )

    story = st.cover_block(
        title="EU AI Act — Executive Summary",
        subtitle=f"Compliance status across applicable articles · "
                 f"Tier: {scorecard.get('tier_label', '—')}",
        agent_code=agent.get("agent_code") or "—",
        styles=styles,
    )

    overall = scorecard.get("overall_score") or 0.0
    sat = scorecard.get("fully_satisfied_count") or 0
    total = scorecard.get("applicable_count") or 0
    latest_assess = evidence.get("latest_assessment") or {}
    rows = [
        ("Overall compliance score", f"{int(overall * 100)}%"),
        ("Articles fully satisfied", f"{sat} of {total}"),
        ("Last assessment",
         str(latest_assess.get("assessed_at") or "—")[:19]),
    ]
    story.append(st.kv_table(rows))

    story.append(st.section_title("Per-article scorecard", styles))
    article_rows = scorecard.get("articles") or []
    headers = ["Art.", "Title", "Score", "Required", "Missing"]
    table_rows = []
    for r in article_rows:
        title = r.get("title", "")[:40]
        missing = ", ".join(r.get("controls_missing") or []) or "—"
        required = ", ".join(r.get("controls_required") or []) or "n/a"
        table_rows.append([
            str(r.get("article", "—")),
            title,
            f"{int((r.get('score') or 0) * 100)}%",
            required[:25],
            missing[:25],
        ])
    story.append(st.evidence_table(
        headers, table_rows,
        col_widths=[1.4 * cm, 6 * cm, 1.6 * cm, 4 * cm, 4 * cm],
    ))

    story.append(PageBreak())
    story.append(st.section_title("Recommended next steps", styles))
    if sat < total:
        story.append(st.body(
            f"This agent has {total - sat} article(s) not yet fully satisfied. "
            f"Open 12_gap_analysis.pdf for the remediation steps required to close each gap. "
            f"Most gaps are runtime-control activations (e.g., enabling Q14 Fairness on the agent), "
            f"resolvable in the dashboard with no code change.", styles))
    else:
        story.append(st.body(
            "All applicable articles are fully satisfied. The agent is ready for placement on the EU "
            "market subject to the manual conformity-assessment items in 09_conformity_checklist.pdf.",
            styles))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()


def generate_gap_analysis(agent: dict, evidence: dict, scorecard: dict) -> bytes:
    """Rolls up every controls_missing entry across articles into one remediation list."""
    styles = st.apply_styles()
    buf = io.BytesIO()
    doc = st.new_doc(
        buf, title=f"EU AI Act gap analysis ({agent.get('agent_code', '')})",
    )

    story = st.cover_block(
        title="EU AI Act — Gap Analysis",
        subtitle="Currently-missing runtime controls + remediation steps",
        agent_code=agent.get("agent_code") or "—",
        styles=styles,
    )

    article_rows = scorecard.get("articles") or []
    rows_with_gaps = [r for r in article_rows if r.get("controls_missing")]

    story.append(st.section_title(f"Open gaps — {len(rows_with_gaps)} article(s)", styles))
    if not rows_with_gaps:
        story.append(st.body(
            "No gaps. Every applicable article has its required ACP runtime controls enabled.",
            styles))
    else:
        headers = ["Article", "Title", "Missing controls", "Remediation"]
        table_rows = []
        for r in rows_with_gaps:
            missing = r.get("controls_missing") or []
            remediation = (
                f"Enable {', '.join(missing)} on this agent in the dashboard "
                f"(/agents/{{id}}/config) or via SDK governance_config."
            )
            table_rows.append([
                str(r.get("article", "—")),
                r.get("title", "")[:40],
                ", ".join(missing),
                remediation,
            ])
        story.append(st.evidence_table(
            headers, table_rows,
            col_widths=[1.6 * cm, 5.4 * cm, 3.5 * cm, 6.5 * cm],
        ))

    story.append(PageBreak())
    story.append(st.section_title("Process / customer-supplied gaps", styles))
    story.append(st.body(
        "Article 17 (Quality Management System) and parts of Article 43 (Conformity Assessment) "
        "are documentation deliverables, not runtime controls. ACP cannot auto-fill these — they "
        "are produced by the provider's compliance team. See 08_quality_mgmt_system.pdf and "
        "09_conformity_checklist.pdf for the templates and the manual-attest items.", styles))

    story.append(Spacer(1, 0.6 * cm))
    story.append(st.footer_meta(agent.get("agent_code") or "—", styles))
    doc.build(story)
    return buf.getvalue()
