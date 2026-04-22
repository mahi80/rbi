"""DPIA PDF generator — GDPR Article 35 impact assessment.

Takes a DpiaReportModel row and renders a 6-section PDF using reportlab
(already in acp-dashboard/requirements.txt). Matches the AEGIS visual
identity (purple header, muted footer, Inter-style Helvetica).
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

AEGIS_PURPLE = colors.HexColor("#6366F1")
AEGIS_DARK = colors.HexColor("#1A1D2E")
AEGIS_MUTED = colors.HexColor("#9096AB")


def _style(styles):
    styles.add(ParagraphStyle(
        name="AegisTitle",
        parent=styles["Title"],
        textColor=AEGIS_PURPLE,
        fontName="Helvetica-Bold",
        fontSize=26,
        spaceAfter=20,
    ))
    styles.add(ParagraphStyle(
        name="AegisH1",
        parent=styles["Heading1"],
        textColor=AEGIS_PURPLE,
        fontName="Helvetica-Bold",
        fontSize=16,
        spaceBefore=16,
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="AegisH2",
        parent=styles["Heading2"],
        textColor=AEGIS_DARK,
        fontName="Helvetica-Bold",
        fontSize=12,
        spaceBefore=10,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="AegisBody",
        parent=styles["BodyText"],
        textColor=AEGIS_DARK,
        fontName="Helvetica",
        fontSize=10,
        leading=14,
    ))
    styles.add(ParagraphStyle(
        name="AegisMuted",
        parent=styles["BodyText"],
        textColor=AEGIS_MUTED,
        fontName="Helvetica-Oblique",
        fontSize=8,
    ))
    return styles


def _kv_table(rows: list[tuple[str, str]]):
    data = [[k, v or "—"] for k, v in rows]
    t = Table(data, colWidths=[5.5 * cm, 11.5 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F4F6")),
        ("TEXTCOLOR", (0, 0), (-1, -1), AEGIS_DARK),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E2E5ED")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def generate_dpia_pdf(dpia_row: dict) -> bytes:
    """Produce PDF bytes for a DPIA row (as returned by DpiaReportModel.to_dict())."""
    styles = _style(getSampleStyleSheet())
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
        title=f"DPIA — {dpia_row.get('system_name', 'Untitled')}",
    )

    form = dpia_row.get("form", {}) or {}
    story = []

    # ── Cover ──
    story.append(Paragraph("AEGIS", styles["AegisTitle"]))
    story.append(Paragraph("Data Protection Impact Assessment", styles["AegisH1"]))
    story.append(Paragraph("GDPR Article 35 · ACP Governance Platform", styles["AegisMuted"]))
    story.append(Spacer(1, 0.8 * cm))
    story.append(_kv_table([
        ("System", dpia_row.get("system_name", "")),
        ("Business unit", dpia_row.get("bu", "")),
        ("Agent ID", dpia_row.get("agent_id", "") or "(no agent linked)"),
        ("DPIA ID", dpia_row.get("id", "")),
        ("Status", dpia_row.get("status", "")),
        ("Created", dpia_row.get("created_at", "")),
        ("Updated", dpia_row.get("updated_at", "")),
    ]))
    story.append(PageBreak())

    # ── 1. Processing Description ──
    story.append(Paragraph("1. Description of Processing Operations", styles["AegisH1"]))
    story.append(_kv_table([
        ("Purpose of processing", form.get("purpose", "")),
        ("Categories of personal data", ", ".join(form.get("data_categories", []) or [])),
        ("Data subjects", ", ".join(form.get("data_subjects", []) or [])),
        ("Recipients", form.get("recipients", "")),
        ("Retention period", form.get("retention", "")),
    ]))
    story.append(Spacer(1, 0.4 * cm))

    # ── 2. Necessity ──
    story.append(Paragraph("2. Necessity and Proportionality Assessment", styles["AegisH1"]))
    story.append(_kv_table([
        ("Legal basis (Art. 6)", form.get("legal_basis", "")),
        ("Necessity conclusion", form.get("necessity", "")),
        ("Proportionality assessment", form.get("proportionality", "")),
    ]))
    story.append(Spacer(1, 0.4 * cm))

    # ── 3. Risk Assessment ──
    story.append(Paragraph("3. Risk Assessment", styles["AegisH1"]))
    story.append(_kv_table([
        ("Likelihood of harm", form.get("risk_likelihood", "")),
        ("Severity of impact", form.get("risk_impact", "")),
        ("Computed risk score", dpia_row.get("risk_score", "")),
        ("Risk description", form.get("risk_description", "")),
    ]))
    story.append(Spacer(1, 0.4 * cm))

    # ── 4. Mitigation ──
    story.append(Paragraph("4. Mitigation Measures", styles["AegisH1"]))
    story.append(_kv_table([
        ("Technical measures", ", ".join(form.get("technical_measures", []) or [])),
        ("Organizational measures", ", ".join(form.get("organizational_measures", []) or [])),
        ("Residual risk", form.get("residual_risk", "")),
    ]))
    story.append(Spacer(1, 0.4 * cm))

    # ── 5. DPO Review ──
    story.append(Paragraph("5. DPO Review and Sign-Off", styles["AegisH1"]))
    story.append(_kv_table([
        ("DPO name", dpia_row.get("dpo_name", "") or form.get("dpo_name", "")),
        ("DPO opinion", form.get("dpo_opinion", "")),
        ("DPO decision", dpia_row.get("dpo_decision", "") or form.get("dpo_approval", "")),
    ]))
    story.append(Spacer(1, 0.6 * cm))

    # ── 6. Generation metadata ──
    story.append(Paragraph("6. Generation Metadata", styles["AegisH2"]))
    story.append(Paragraph(
        f"Generated at {datetime.utcnow().isoformat()}Z via ACP Governance Platform. "
        f"A chain-of-custody signature is attached as a separate artifact "
        f"(sha256 stored in dpia_reports.pdf_sha256 + report_log).",
        styles["AegisMuted"],
    ))

    doc.build(story)
    return buf.getvalue()
