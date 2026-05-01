"""Composite PDFs — executive summary + gap analysis.

Generated last because they roll up data from every rec generator.
"""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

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

from .rec_data import RBI_RECS, RBI_RECS_OUT_OF_SCOPE


def generate_executive_summary(evidence: dict[str, Any]) -> bytes:
    """Board-level rollup. One block per rec — title + status + 1-line
    coverage statement + key counts.
    """
    buf = io.BytesIO()
    doc = new_doc(buf, title="RBI FREE-AI Pack — Executive Summary")
    styles = apply_styles()

    flowables: list = []
    flowables.extend(cover_block(
        title="Executive Summary",
        subtitle=f"RBI FREE-AI conformance, {evidence['quarter']}",
        agent_code=evidence.get("organization_name", "[Organisation]"),
        styles=styles,
    ))

    # Org overview
    flowables.append(section_title("Organisation overview", styles))
    flowables.append(kv_table([
        ["Organisation", evidence.get("organization_name", "—")],
        ["Industry", evidence.get("industry", "—")],
        ["Quarter", evidence.get("quarter", "—")],
        ["Total agents", str(evidence.get("total_agents", 0))],
        ["Compliance frameworks",
         ", ".join(evidence.get("compliance_frameworks", []) or ["—"])],
        ["Audit log rows (qtr)", f"{evidence.get('audit_rows_quarter', 0):,}"],
        ["Trace spans (qtr)", f"{evidence.get('trace_rows_quarter', 0):,}"],
        ["Incidents (qtr)", str(evidence.get("incidents_quarter", 0))],
        ["Threat-impact alerts (qtr)",
         str(evidence.get("threat_impact_alerts_quarter", 0))],
        ["Avg cyber risk score",
         f"{evidence.get('cyber_risk_avg', 0):.1f}/100"
         if evidence.get("cyber_risk_avg") is not None else "n/a"],
    ]))
    flowables.append(Spacer(1, 12))

    # Conformance scoreboard (the big table)
    flowables.append(section_title("Conformance scoreboard — RE-facing recs", styles))

    score_rows = [["Rec", "Title", "Status"]]
    covered = 0
    partial = 0
    for rec in RBI_RECS:
        status = rec["status"]
        if status == "COVERED":
            covered += 1
        elif status == "PARTIAL":
            partial += 1
        score_rows.append([
            f"Rec {rec['num']}",
            rec["title"],
            status,
        ])
    score_table = Table(score_rows, colWidths=[60, 320, 80])
    score_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), AEGIS_PURPLE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (-1, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.5, AEGIS_KV_BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, AEGIS_KV_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    flowables.append(score_table)
    flowables.append(Spacer(1, 8))
    flowables.append(body(
        f"<b>{covered} of {len(RBI_RECS)} fully covered, "
        f"{partial} partial.</b> Recs 1-9, 11-13, 26 are regulator/government/"
        f"industry responsibilities and outside the RE scope by design.",
        styles,
    ))
    flowables.append(Spacer(1, 12))

    # Out-of-scope explanation
    flowables.append(subsection("Out-of-scope recommendations (regulator-side)", styles))
    for r in RBI_RECS_OUT_OF_SCOPE:
        flowables.append(body(
            f"• <b>Rec {r['num']}</b> — {r['title']} ({r['owner']}): {r['reason']}",
            styles,
        ))
    flowables.append(Spacer(1, 12))

    flowables.append(footer_meta(
        agent_code=evidence.get("organization_name", "Org"),
        styles=styles,
    ))

    doc.build(flowables)
    return buf.getvalue()


def generate_gap_analysis(evidence: dict[str, Any]) -> bytes:
    """List currently-PARTIAL recs and what's missing. Honest about
    what's not yet in place so the auditor knows the operator's
    remediation plan."""
    buf = io.BytesIO()
    doc = new_doc(buf, title="RBI FREE-AI Pack — Gap Analysis")
    styles = apply_styles()

    flowables: list = []
    flowables.extend(cover_block(
        title="Gap Analysis",
        subtitle="What we don't yet cover, and the remediation plan",
        agent_code=evidence.get("organization_name", "[Organisation]"),
        styles=styles,
    ))

    flowables.append(section_title("Recommendations marked PARTIAL", styles))
    partials = [r for r in RBI_RECS if r["status"] == "PARTIAL"]
    if not partials:
        flowables.append(body(
            "No partial recs — all 13 RE-facing recommendations are "
            "fully covered.",
            styles,
        ))
    else:
        for rec in partials:
            flowables.append(subsection(
                f"Rec {rec['num']} — {rec['title']}",
                styles,
            ))
            flowables.append(body(rec["acp_coverage"], styles))
            flowables.append(Spacer(1, 8))

    flowables.append(Spacer(1, 12))

    # Live posture gaps that aren't rec-specific
    flowables.append(section_title("Live posture concerns (this quarter)", styles))
    gaps: list[str] = []
    if evidence.get("draft_policy_count", 0) > 0 and evidence.get("board_approved_policy_count", 0) == 0:
        gaps.append(
            f"{evidence['draft_policy_count']} draft policy/policies on file but "
            "ZERO board-approved. R001 NO_POLICY_EXISTS will hard-block "
            "every onboarding attempt until at least one is board-approved."
        )
    if evidence.get("auto_paused_agents", 0) > 0:
        gaps.append(
            f"{evidence['auto_paused_agents']} agent(s) currently auto-paused — "
            "review on /agents and decide unpause vs kill."
        )
    if (evidence.get("cyber_risk_avg") or 0) >= 70:
        gaps.append(
            f"Average cyber risk score {evidence['cyber_risk_avg']:.0f}/100 "
            "— above the 70 banking-grade floor. Run the Cyber Risk "
            "Hardening journey (Phase 5d)."
        )
    if evidence.get("incidents_critical", 0) > 0:
        gaps.append(
            f"{evidence['incidents_critical']} CRITICAL incident(s) in this quarter. "
            "Verify each was reported to RBI/CERT-In within the prescribed "
            "timeframe (Rec 19 + Rec 22)."
        )
    if not evidence.get("dr_storage_provisioned"):
        gaps.append(
            "DR storage account not currently provisioned (cost-saving "
            "torn-down state). For a real Rec 21 BCP, run `cd deploy/dr "
            "&& terraform apply` to re-activate."
        )
    if not gaps:
        flowables.append(body(
            "No outstanding posture concerns this quarter — fleet is clean.",
            styles,
        ))
    else:
        for g in gaps:
            flowables.append(body(f"• {g}", styles))
    flowables.append(Spacer(1, 12))

    flowables.append(footer_meta(
        agent_code=evidence.get("organization_name", "Org"),
        styles=styles,
    ))

    doc.build(flowables)
    return buf.getvalue()


def conformance_score(evidence: dict[str, Any]) -> float:
    """Single 0-1 number for the audit log row. COVERED=1.0, PARTIAL=0.5,
    NOT_APPLICABLE excluded from denominator."""
    weights = []
    for rec in RBI_RECS:
        if rec["status"] == "COVERED":
            weights.append(1.0)
        elif rec["status"] == "PARTIAL":
            weights.append(0.5)
        # NOT_APPLICABLE rows aren't currently in RBI_RECS
    if not weights:
        return 0.0
    return round(sum(weights) / len(weights), 3)
