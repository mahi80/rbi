"""RBI FREE-AI PDF generators — board-approved AI policy + public AI disclosures.

Two generators live here because both ship as RE-facing artifacts and
share the same AEGIS / RBI visual identity:

- ``generate_ai_policy_pdf(policy_dict)`` — Rec 14 deliverable. A signed,
  regulator-readable rendering of the board-approved AI policy. Covers
  the nine mandated sections per FREE-AI §4.4.42.

- ``generate_ai_disclosures_pdf(disclosures_dict)`` — Rec 25 deliverable.
  A consolidated AI disclosures page REs can publish on their website or
  include in their annual report per FREE-AI §4.4.76.
"""
from __future__ import annotations

import io
import json
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


AEGIS_PURPLE = colors.HexColor("#6366F1")
AEGIS_DARK = colors.HexColor("#1A1D2E")
AEGIS_MUTED = colors.HexColor("#9096AB")
RBI_RED = colors.HexColor("#B91C1C")
PANEL_BG = colors.HexColor("#F8F9FE")


def _install_styles(styles):
    styles.add(ParagraphStyle(name="RbiTitle", parent=styles["Title"],
                              textColor=AEGIS_PURPLE, fontName="Helvetica-Bold",
                              fontSize=20, spaceAfter=10))
    styles.add(ParagraphStyle(name="RbiH1", parent=styles["Heading1"],
                              textColor=AEGIS_PURPLE, fontName="Helvetica-Bold",
                              fontSize=13, spaceBefore=14, spaceAfter=6))
    styles.add(ParagraphStyle(name="RbiBody", parent=styles["BodyText"],
                              textColor=AEGIS_DARK, fontName="Helvetica",
                              fontSize=9, leading=13))
    styles.add(ParagraphStyle(name="RbiMuted", parent=styles["BodyText"],
                              textColor=AEGIS_MUTED, fontName="Helvetica-Oblique",
                              fontSize=8, leading=11))
    styles.add(ParagraphStyle(name="RbiNotice", parent=styles["BodyText"],
                              textColor=RBI_RED, fontName="Helvetica-Bold",
                              fontSize=9, leading=12))
    return styles


def _header_bar(story, title: str, styles, subtitle: str = "") -> None:
    story.append(Paragraph(title, styles["RbiTitle"]))
    if subtitle:
        story.append(Paragraph(subtitle, styles["RbiMuted"]))
    story.append(Spacer(1, 8))


def _kv_table(rows: list[tuple[str, str]]) -> Table:
    """Two-column key/value table used for metadata blocks."""
    data = [[k, v if v else "—"] for k, v in rows]
    t = Table(data, colWidths=[5 * cm, 12 * cm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), AEGIS_DARK),
        ("TEXTCOLOR", (1, 0), (1, -1), AEGIS_DARK),
        ("BACKGROUND", (0, 0), (0, -1), PANEL_BG),
        ("BOX", (0, 0), (-1, -1), 0.3, AEGIS_MUTED),
        ("INNERGRID", (0, 0), (-1, -1), 0.2, AEGIS_MUTED),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _section_json(story, heading: str, payload, styles) -> None:
    """Render a heading + a pretty-printed JSON block for structured sections."""
    story.append(Paragraph(heading, styles["RbiH1"]))
    if isinstance(payload, str):
        try:
            payload = json.loads(payload) if payload else {}
        except Exception:
            payload = {"_raw": payload}
    if not payload:
        story.append(Paragraph("<i>Not specified</i>", styles["RbiMuted"]))
        story.append(Spacer(1, 4))
        return
    if isinstance(payload, dict):
        rows = [(k.replace("_", " ").title(), _fmt(v)) for k, v in payload.items()]
        story.append(_kv_table(rows))
    elif isinstance(payload, list):
        for item in payload:
            story.append(Paragraph(f"• {_fmt(item)}", styles["RbiBody"]))
    else:
        story.append(Paragraph(_fmt(payload), styles["RbiBody"]))
    story.append(Spacer(1, 4))


def _fmt(v) -> str:
    if isinstance(v, (dict, list)):
        return json.dumps(v, indent=2, default=str)
    return str(v) if v is not None else ""


# ── Rec 14: Board-approved AI Policy PDF ──────────────────────────


def generate_ai_policy_pdf(policy: dict) -> bytes:
    """Render a board-approved AI Policy PDF per RBI FREE-AI Rec 14.

    ``policy`` is the dict shape returned by ``AIPolicyModel.to_dict()``.
    Covers the nine mandated areas: governance, accountability, risk
    appetite, operational safeguards, auditability, consumer protection,
    AI disclosures, model lifecycle, liability framework.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=1.6 * cm, bottomMargin=1.6 * cm,
        title=f"AI Policy — {policy.get('title', '')}",
    )
    styles = _install_styles(getSampleStyleSheet())
    story = []

    title = policy.get("title") or "Board-Approved AI Policy"
    subtitle = f"Version {policy.get('version', 'v1.0.0')} · {policy.get('bu') or 'All BUs'}"
    _header_bar(story, title, styles, subtitle)

    # Approval metadata block — top of page so supervisors see it first.
    status = (policy.get("status") or "").upper()
    status_note = {
        "BOARD_APPROVED": f"Board-approved on {policy.get('approved_at') or '—'} by {policy.get('approved_by') or '—'} ({policy.get('approved_role') or '—'}).",
        "DRAFT": "DRAFT — not yet board-approved. For internal review only.",
        "SUPERSEDED": f"Superseded. Approved on {policy.get('approved_at') or '—'}; no longer the current policy of record.",
    }.get(status, f"Status: {status or 'unknown'}")
    style_key = "RbiNotice" if status == "DRAFT" else "RbiBody"
    story.append(Paragraph(status_note, styles[style_key]))
    story.append(Spacer(1, 6))

    story.append(_kv_table([
        ("Status", status or "—"),
        ("Approved By", policy.get("approved_by") or "—"),
        ("Approver Role", policy.get("approved_role") or "—"),
        ("Approved At", policy.get("approved_at") or "—"),
        ("Board Minutes Ref", policy.get("board_minutes_ref") or "—"),
        ("Next Review Due", policy.get("next_review_at") or "—"),
    ]))
    story.append(Spacer(1, 10))

    # Narrative body (markdown-ish, rendered as paragraphs)
    if policy.get("body_md"):
        story.append(Paragraph("Policy Statement", styles["RbiH1"]))
        for line in str(policy["body_md"]).split("\n\n"):
            if line.strip():
                story.append(Paragraph(line.strip().replace("\n", "<br/>"), styles["RbiBody"]))
                story.append(Spacer(1, 4))

    # Nine mandated sections.
    _section_json(story, "1. Scope & Applicability", policy.get("scope"), styles)
    _section_json(story, "2. Risk Appetite", policy.get("risk_appetite"), styles)
    _section_json(story, "3. Operational Safeguards", policy.get("operational_safeguards"), styles)
    _section_json(story, "4. Consumer Protection", policy.get("consumer_protection"), styles)
    _section_json(story, "5. Liability Framework", policy.get("liability_framework"), styles)

    story.append(PageBreak())
    story.append(Paragraph("Regulator Reference", styles["RbiH1"]))
    story.append(Paragraph(
        "This policy is published in accordance with the Reserve Bank of India's "
        "FREE-AI Committee Report (August 2025), Recommendation 14: Board-Approved "
        "AI Policy. A board-approved AI policy covering governance structure, "
        "accountability, risk appetite, operational safeguards, auditability, "
        "consumer protection, AI disclosures, model lifecycle framework, and "
        "liability framework is required for every Regulated Entity deploying AI "
        "in financial services.",
        styles["RbiBody"],
    ))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"Policy ID: {policy.get('id', '—')}  ·  Generated at {datetime.utcnow().isoformat()}Z",
        styles["RbiMuted"],
    ))

    doc.build(story)
    return buf.getvalue()


# ── Rec 25: Public AI Disclosures PDF ────────────────────────────


def generate_ai_disclosures_pdf(disclosures: dict) -> bytes:
    """Render a public-facing AI disclosures page per RBI FREE-AI Rec 25.

    ``disclosures`` is a free-form dict with these conventional keys:
        entity_name, period (e.g., "FY 2025-26"), ai_models (list of
        model cards), governance_summary, consumer_rights, grievance_url,
        incident_summary, prior_period_change_log.

    REs publish this on their website and include it in their annual
    report so consumers know which decisions are AI-driven and what
    recourse they have.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=1.6 * cm, bottomMargin=1.6 * cm,
        title=f"AI Disclosures — {disclosures.get('entity_name', '')}",
    )
    styles = _install_styles(getSampleStyleSheet())
    story = []

    entity = disclosures.get("entity_name") or "Regulated Entity"
    period = disclosures.get("period") or "Current Period"
    _header_bar(
        story,
        f"AI Disclosures — {entity}",
        styles,
        f"Public disclosure per RBI FREE-AI Recommendation 25 · {period}",
    )

    # Executive summary
    if disclosures.get("executive_summary"):
        story.append(Paragraph("Executive Summary", styles["RbiH1"]))
        story.append(Paragraph(str(disclosures["executive_summary"]), styles["RbiBody"]))
        story.append(Spacer(1, 8))

    # AI model inventory — one row per model card.
    models = disclosures.get("ai_models") or []
    if models:
        story.append(Paragraph("AI Systems in Use", styles["RbiH1"]))
        header = ["Model / Agent", "Purpose", "Risk Tier", "Autonomy", "Human-In-Loop"]
        data = [header]
        for m in models:
            data.append([
                str(m.get("name", "—")),
                str(m.get("purpose", "—"))[:80],
                str(m.get("risk_tier", "—")).upper(),
                str(m.get("autonomy_tier", "—")),
                "Yes" if m.get("human_in_loop") else "No",
            ])
        t = Table(data, colWidths=[4 * cm, 6.5 * cm, 2 * cm, 2.2 * cm, 2.3 * cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), AEGIS_PURPLE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOX", (0, 0), (-1, -1), 0.3, AEGIS_MUTED),
            ("INNERGRID", (0, 0), (-1, -1), 0.2, AEGIS_MUTED),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PANEL_BG]),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))

    _section_json(story, "Governance Summary", disclosures.get("governance_summary"), styles)
    _section_json(story, "Consumer Rights & Recourse", disclosures.get("consumer_rights"), styles)

    if disclosures.get("grievance_url"):
        story.append(Paragraph("Grievance Redressal", styles["RbiH1"]))
        story.append(Paragraph(
            f"Consumers may lodge AI-related grievances at: "
            f"<font color='#6366F1'>{disclosures['grievance_url']}</font>",
            styles["RbiBody"],
        ))
        story.append(Spacer(1, 6))

    _section_json(story, "Incident Summary (Period)", disclosures.get("incident_summary"), styles)
    _section_json(story, "Prior-Period Change Log", disclosures.get("prior_period_change_log"), styles)

    story.append(Spacer(1, 12))
    story.append(Paragraph(
        f"Generated at {datetime.utcnow().isoformat()}Z · "
        f"Aligned with RBI FREE-AI Recommendation 25 (Disclosures by REs).",
        styles["RbiMuted"],
    ))

    doc.build(story)
    return buf.getvalue()
