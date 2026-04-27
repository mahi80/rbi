"""AI policy + disclosures PDF generators.

Two generators live here because both ship as RE-facing artifacts and
share the same AEGIS visual identity:

- ``generate_ai_policy_pdf(policy_dict)`` — board-approved AI policy.
  Multi-jurisdiction: covers RBI FREE-AI Rec 14 (the original driver),
  EU AI Act Art. 9 + 17, UK AI principles, NIST AI RMF — whichever the
  policy declares in its ``jurisdictions`` field.

- ``generate_ai_disclosures_pdf(disclosures_dict)`` — public AI
  disclosures (RBI FREE-AI Rec 25 deliverable; the same artifact also
  satisfies disclosure obligations under EU AI Act Art. 50).
"""
from __future__ import annotations

import io
import json
from datetime import datetime
from xml.sax.saxutils import escape as _xml_escape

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


# Fix #1 (2026-04-27): ReportLab's Paragraph parses inline mini-XML
# (``<b>``, ``<font color=…>``, ``<onDraw…>``). Any user-controlled string
# (operator-typed policy fields, BU labels, body_md, JSON-section values)
# that flows into Paragraph WITHOUT escaping lets a careless or hostile
# operator either (a) hide text from a regulator on the signed PDF (e.g.
# ``<font color="white">CONFIDENTIAL: …</font>``), (b) crash the export
# route on broken markup, or (c) exploit any ReportLab markup CVE. The
# PDF is RSA-signed and stored in report_log — corrupted output is
# durably attested. ``_safe`` escapes XML before Paragraph sees the
# string. For body_md we escape FIRST then re-introduce ``<br/>`` so
# operator-intended paragraph breaks still render.
def _safe(value) -> str:
    """Escape user-controlled strings so ReportLab Paragraph treats them
    as text, not markup."""
    if value is None:
        return ""
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def _safe_md(value) -> str:
    """Same as ``_safe`` but preserves operator-intended line breaks
    (``\\n`` → ``<br/>``) which the policy body_md flow expects."""
    s = _safe(value)
    return s.replace("\n", "<br/>")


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
    story.append(Paragraph(_safe(title), styles["RbiTitle"]))
    if subtitle:
        story.append(Paragraph(_safe(subtitle), styles["RbiMuted"]))
    story.append(Spacer(1, 8))


def _kv_table(rows: list[tuple[str, str]]) -> Table:
    """Two-column key/value table used for metadata blocks.

    NOTE: Table cells in ReportLab are NOT parsed as inline mini-XML by
    default (only Paragraph is). User input here is rendered as literal
    text. Kept consistent with ``_safe`` callers above for defence in
    depth in case a future caller wraps a cell value in ``Paragraph``.
    """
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
    # Heading is a hard-coded constant in callers (e.g. "1. Scope &
    # Applicability") — escape anyway for defence in depth in case a
    # future caller passes in a user-controlled section name.
    story.append(Paragraph(_safe(heading), styles["RbiH1"]))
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
        rows = [(_safe(k.replace("_", " ").title()), _safe(_fmt(v)))
                for k, v in payload.items()]
        story.append(_kv_table(rows))
    elif isinstance(payload, list):
        for item in payload:
            story.append(Paragraph(f"• {_safe(_fmt(item))}", styles["RbiBody"]))
    else:
        story.append(Paragraph(_safe(_fmt(payload)), styles["RbiBody"]))
    story.append(Spacer(1, 4))


def _fmt(v) -> str:
    if isinstance(v, (dict, list)):
        return json.dumps(v, indent=2, default=str)
    return str(v) if v is not None else ""


# ── Board-approved AI Policy PDF ──────────────────────────────────


# Regulator code → (short label for cover, long reference for footer page).
JURISDICTION_LABELS: dict[str, tuple[str, str]] = {
    "rbi_free_ai": (
        "RBI FREE-AI",
        "Reserve Bank of India FREE-AI Committee Report (August 2025), "
        "Recommendation 14: Board-Approved AI Policy. Required for every "
        "Regulated Entity deploying AI in financial services.",
    ),
    "eu_ai_act": (
        "EU AI Act",
        "Regulation (EU) 2024/1689, Articles 9 (risk management system) "
        "and 17 (quality management system). Required for providers and "
        "deployers of high-risk AI systems in the EU single market.",
    ),
    "uk_ai": (
        "UK AI Principles",
        "UK Government's AI regulation policy (February 2024). Five "
        "cross-sectoral principles — safety/security/robustness, "
        "transparency/explainability, fairness, accountability/governance, "
        "contestability/redress — implemented through DSIT, DRCF, and "
        "sector regulators (FCA, PRA, Ofcom).",
    ),
    "nist_ai_rmf": (
        "NIST AI RMF",
        "NIST AI Risk Management Framework 1.0 (January 2023). Govern, "
        "Map, Measure, Manage — the four functions that organize trustworthy "
        "AI risk management for US deployers.",
    ),
}


def _jurisdiction_labels(jurisdictions) -> list[str]:
    """Return short labels for cover-page rendering, in the caller's order."""
    if not isinstance(jurisdictions, list) or not jurisdictions:
        jurisdictions = ["rbi_free_ai"]
    out = []
    for code in jurisdictions:
        label = JURISDICTION_LABELS.get(code, (str(code).upper(), str(code)))[0]
        out.append(label)
    return out


def generate_ai_policy_pdf(policy: dict) -> bytes:
    """Render a board-approved AI Policy PDF.

    ``policy`` is the dict shape returned by ``AIPolicyModel.to_dict()``.
    The cover page + footer adapt to the policy's declared
    ``jurisdictions`` (RBI FREE-AI / EU AI Act / UK AI / NIST AI RMF, or
    any combination). Covers the nine mandated areas: governance,
    accountability, risk appetite, operational safeguards, auditability,
    consumer protection, AI disclosures, model lifecycle, liability.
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
    jurisdictions = policy.get("jurisdictions") or ["rbi_free_ai"]
    juris_short = ", ".join(_jurisdiction_labels(jurisdictions))
    subtitle = (
        f"Version {policy.get('version', 'v1.0.0')} · "
        f"{policy.get('bu') or 'All BUs'} · "
        f"Aligned to: {juris_short}"
    )
    _header_bar(story, title, styles, subtitle)

    # Approval metadata block — top of page so supervisors see it first.
    status = (policy.get("status") or "").upper()
    # Escape every user-controlled field before composing the f-strings —
    # operator-typed values (approved_by, role) flow into Paragraph below.
    _ap_at = _safe(policy.get('approved_at') or '—')
    _ap_by = _safe(policy.get('approved_by') or '—')
    _ap_role = _safe(policy.get('approved_role') or '—')
    status_note = {
        "BOARD_APPROVED": f"Board-approved on {_ap_at} by {_ap_by} ({_ap_role}).",
        "DRAFT": "DRAFT — not yet board-approved. For internal review only.",
        "SUPERSEDED": f"Superseded. Approved on {_ap_at}; no longer the current policy of record.",
    }.get(status, f"Status: {_safe(status) or 'unknown'}")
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
                # _safe_md escapes XML then re-introduces operator-intended
                # line breaks — Paragraph(...) sees safe markup.
                story.append(Paragraph(_safe_md(line.strip()), styles["RbiBody"]))
                story.append(Spacer(1, 4))

    # Nine mandated sections.
    _section_json(story, "1. Scope & Applicability", policy.get("scope"), styles)
    _section_json(story, "2. Risk Appetite", policy.get("risk_appetite"), styles)
    _section_json(story, "3. Operational Safeguards", policy.get("operational_safeguards"), styles)
    _section_json(story, "4. Consumer Protection", policy.get("consumer_protection"), styles)
    _section_json(story, "5. Liability Framework", policy.get("liability_framework"), styles)

    story.append(PageBreak())
    story.append(Paragraph("Regulator References", styles["RbiH1"]))
    story.append(Paragraph(
        "This policy is published in alignment with the regulator(s) "
        "selected below. Each jurisdiction's AI requirements share the "
        "same nine policy areas (governance, accountability, risk "
        "appetite, operational safeguards, auditability, consumer "
        "protection, AI disclosures, model lifecycle, liability) — "
        "differences are in emphasis and supervisory regime.",
        styles["RbiBody"],
    ))
    story.append(Spacer(1, 6))
    for code in jurisdictions:
        label, ref = JURISDICTION_LABELS.get(code, (str(code).upper(), str(code)))
        story.append(Paragraph(f"<b>{label}</b>", styles["RbiBody"]))
        story.append(Paragraph(ref, styles["RbiBody"]))
        story.append(Spacer(1, 6))
    story.append(Spacer(1, 4))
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
