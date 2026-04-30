"""Shared reportlab style + table helpers for the EU AI Act pack.

Mirrors the visual identity of ``dpia_generator.py`` (AEGIS purple/dark/muted
palette). Each article PDF imports from here so the bundle reads as a single
document family rather than a stack of unrelated reports.

Public surface:
    apply_styles(stylesheet)        — register Aegis* styles, returns sheet
    kv_table(rows)                  — key-value 2-col table
    section_title(text, styles)     — H1 paragraph
    subsection(text, styles)        — H2 paragraph
    body(text, styles)              — body paragraph
    muted(text, styles)             — small muted footnote
    cover_block(title, subtitle, agent_code, styles) — list[Flowable] for top-of-doc
    footer_meta(agent_code, generated_at, styles) — small footer line
    new_doc(buf, *, title) -> SimpleDocTemplate (A4, 2cm margins)
"""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


AEGIS_PURPLE = colors.HexColor("#6366F1")
AEGIS_DARK = colors.HexColor("#1A1D2E")
AEGIS_MUTED = colors.HexColor("#9096AB")
AEGIS_KV_BG = colors.HexColor("#F3F4F6")
AEGIS_KV_BORDER = colors.HexColor("#E2E5ED")


def apply_styles(styles=None):
    """Register Aegis* styles on a stylesheet (creates a new one if None)."""
    if styles is None:
        styles = getSampleStyleSheet()
    if "AegisTitle" in styles.byName:
        return styles  # already applied
    styles.add(ParagraphStyle(
        name="AegisTitle",
        parent=styles["Title"],
        textColor=AEGIS_PURPLE,
        fontName="Helvetica-Bold",
        fontSize=24,
        spaceAfter=18,
    ))
    styles.add(ParagraphStyle(
        name="AegisSubtitle",
        parent=styles["Title"],
        textColor=AEGIS_DARK,
        fontName="Helvetica",
        fontSize=13,
        spaceAfter=24,
    ))
    styles.add(ParagraphStyle(
        name="AegisH1",
        parent=styles["Heading1"],
        textColor=AEGIS_PURPLE,
        fontName="Helvetica-Bold",
        fontSize=15,
        spaceBefore=14,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="AegisH2",
        parent=styles["Heading2"],
        textColor=AEGIS_DARK,
        fontName="Helvetica-Bold",
        fontSize=11,
        spaceBefore=8,
        spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="AegisBody",
        parent=styles["BodyText"],
        textColor=AEGIS_DARK,
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="AegisMuted",
        parent=styles["BodyText"],
        textColor=AEGIS_MUTED,
        fontName="Helvetica-Oblique",
        fontSize=8,
        leading=11,
    ))
    return styles


def kv_table(rows: list[tuple[str, str]]):
    """Two-column key/value table — gray left col, grid lines, padded."""
    data = [[k, v or "—"] for k, v in rows]
    t = Table(data, colWidths=[5.5 * cm, 11.5 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), AEGIS_KV_BG),
        ("TEXTCOLOR", (0, 0), (-1, -1), AEGIS_DARK),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, AEGIS_KV_BORDER),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def evidence_table(headers: list[str], rows: list[list[str]],
                   col_widths: list[float] | None = None):
    """Multi-column evidence table with bold header row."""
    data = [headers] + [list(r) for r in rows]
    cw = col_widths or [4 * cm] * len(headers)
    t = Table(data, colWidths=cw, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), AEGIS_PURPLE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, AEGIS_KV_BORDER),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def section_title(text: str, styles) -> Paragraph:
    return Paragraph(text, styles["AegisH1"])


def subsection(text: str, styles) -> Paragraph:
    return Paragraph(text, styles["AegisH2"])


def body(text: str, styles) -> Paragraph:
    return Paragraph(text, styles["AegisBody"])


def muted(text: str, styles) -> Paragraph:
    return Paragraph(text, styles["AegisMuted"])


def cover_block(title: str, subtitle: str, agent_code: str, styles) -> list:
    """Top-of-document cover header — title + subtitle + agent badge."""
    return [
        Paragraph("AEGIS · ACP Governance Platform", styles["AegisMuted"]),
        Spacer(1, 0.3 * cm),
        Paragraph(title, styles["AegisTitle"]),
        Paragraph(subtitle, styles["AegisSubtitle"]),
        kv_table([("Agent code", agent_code),
                  ("Generated at", datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"))]),
        Spacer(1, 0.6 * cm),
    ]


def footer_meta(agent_code: str, styles) -> Paragraph:
    """Small italic line for end-of-doc — useful per-PDF footer."""
    return Paragraph(
        f"Generated by ACP Governance Platform · {datetime.utcnow().isoformat()} UTC · "
        f"Agent {agent_code} · This document forms part of the EU AI Act Compliance Pack.",
        styles["AegisMuted"],
    )


def new_doc(buf: io.BytesIO, *, title: str) -> SimpleDocTemplate:
    """Construct a SimpleDocTemplate with consistent A4 + 2cm margins."""
    return SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
        title=title,
    )
