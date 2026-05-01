"""Per-recommendation PDF generator.

Templated — every rec gets the same shape (title, RBI text, ACP coverage,
ACP modules, evidence row, status badge). Reuses the AEGIS style from
``eu_ai_act_pack/style.py`` so the RBI pack reads as the same document
family.
"""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from eu_ai_act_pack.style import (
    AEGIS_DARK,
    AEGIS_KV_BG,
    AEGIS_KV_BORDER,
    AEGIS_MUTED,
    AEGIS_PURPLE,
    apply_styles,
    body,
    cover_block,
    footer_meta,
    kv_table,
    new_doc,
    section_title,
    subsection,
)


_STATUS_COLOR = {
    "COVERED": colors.HexColor("#16a34a"),
    "PARTIAL": colors.HexColor("#f97316"),
    "NOT_APPLICABLE": colors.HexColor("#9096AB"),
}


def generate_rec_pdf(rec: dict[str, Any], evidence: dict[str, Any]) -> bytes:
    """Render one rec's PDF. Returns bytes."""
    buf = io.BytesIO()
    doc = new_doc(buf, title=f"RBI FREE-AI Rec {rec['num']}")
    styles = apply_styles()

    flowables: list = []
    flowables.extend(cover_block(
        title=f"RBI FREE-AI Recommendation {rec['num']}",
        subtitle=rec["title"],
        agent_code=evidence.get("organization_name", "[Organisation]"),
        styles=styles,
    ))

    # Status badge
    status_color = _STATUS_COLOR.get(rec["status"], AEGIS_MUTED)
    badge = Table(
        [[Paragraph(
            f'<font color="white"><b>&nbsp;{rec["status"]}&nbsp;</b></font>',
            styles["Normal"],
        )]],
        colWidths=[80],
    )
    badge.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), status_color),
        ("BOX", (0, 0), (-1, -1), 0.5, status_color),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    flowables.append(badge)
    flowables.append(Spacer(1, 12))

    # ── Section 1: What RBI requires ──
    flowables.append(section_title("What RBI requires", styles))
    flowables.append(body(rec["rbi_summary"], styles))
    flowables.append(Spacer(1, 8))

    # ── Section 2: ACP coverage ──
    flowables.append(section_title("ACP coverage", styles))
    flowables.append(body(rec["acp_coverage"], styles))
    flowables.append(Spacer(1, 8))

    # ── Section 3: ACP modules + endpoints ──
    flowables.append(subsection("Where to look in the codebase", styles))
    for module in rec.get("acp_modules", []):
        flowables.append(body(f"• {_escape(module)}", styles))
    flowables.append(Spacer(1, 8))

    # ── Section 4: Evidence row (live counts from the DB) ──
    flowables.append(section_title("Evidence (live counts)", styles))
    rows = []
    for key in rec.get("evidence_keys", []):
        value = evidence.get(key)
        rows.append([_format_key(key), _format_value(value)])
    if not rows:
        rows.append(["—", "No quantitative evidence keys for this rec"])
    flowables.append(kv_table(rows))
    flowables.append(Spacer(1, 12))

    # ── Footer ──
    flowables.append(footer_meta(
        agent_code=evidence.get("organization_name", "Org"),
        styles=styles,
    ))

    doc.build(flowables)
    return buf.getvalue()


# ── Helpers ─────────────────────────────────────────────────────────────


def _escape(text: str) -> str:
    """Light HTML escape for reportlab Paragraph rendering."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _format_key(key: str) -> str:
    """snake_case → Title Case for nicer table rendering."""
    return key.replace("_", " ").title()


def _format_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return f"{value:,}" if isinstance(value, int) else f"{value:.2f}"
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in list(value.items())[:5])
    if isinstance(value, list):
        return ", ".join(str(v) for v in value[:5])
    return str(value)
