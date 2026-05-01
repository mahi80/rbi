"""Pack-generation orchestrator.

Pulls together evidence + per-rec PDFs + composites + CSVs + README into
a single zip. Called from `POST /api/rbi-free-ai/pack`.

Org-wide (not per-agent) — RBI cares about the RE's posture, so the
pack covers every agent in the fleet at the moment of generation.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .composites import conformance_score, generate_executive_summary, generate_gap_analysis
from .csv_export import audit_log_csv, ai_registry_csv, incidents_csv
from .evidence import gather_evidence, quarter_window
from .rec_data import RBI_RECS
from .rec_pdf import generate_rec_pdf
from .zip_assembly import assemble, render_readme


def generate_pack(
    session,
    *,
    quarter: str | None = None,
    exported_by: str = "system",
) -> tuple[bytes, str, dict[str, Any]]:
    """Build the RBI FREE-AI compliance pack for the org.

    Returns ``(zip_bytes, filename, metadata)``. Metadata is suitable
    for persisting to the ``rbi_pack_exports`` table.
    """
    evidence = gather_evidence(session, quarter=quarter)
    start, end, q_label = quarter_window(quarter)

    # ── Per-rec PDFs ──
    pdfs: list[tuple[str, bytes]] = []
    for rec in RBI_RECS:
        try:
            pdf_bytes = generate_rec_pdf(rec, evidence)
            pdfs.append((rec["pdf_filename"], pdf_bytes))
        except Exception as exc:  # pragma: no cover — defensive
            pdfs.append((
                f"{rec['pdf_filename']}.error.txt",
                f"Rec {rec['num']} generation failed: {exc}".encode("utf-8"),
            ))

    # ── Executive summary first, gap analysis last ──
    pdfs.insert(0, ("00_executive_summary.pdf", generate_executive_summary(evidence)))
    pdfs.append(("99_gap_analysis.pdf", generate_gap_analysis(evidence)))

    # ── CSV exports — org-wide for the quarter ──
    audit_csv = audit_log_csv(session, start, end)
    incidents_csv_bytes = incidents_csv(session, start, end)
    registry_csv = ai_registry_csv(session)

    # ── Cover sheet ──
    readme = render_readme(
        organization_name=evidence["organization_name"],
        quarter=q_label,
        total_agents=evidence["total_agents"],
        generated_at=evidence["generated_at"],
        recs_included=[r["num"] for r in RBI_RECS],
    )

    bundle, filename = assemble(
        pdfs=pdfs,
        audit_log_csv=audit_csv,
        incidents_csv=incidents_csv_bytes,
        ai_registry_csv=registry_csv,
        readme_html=readme,
        organization_name=evidence["organization_name"],
        quarter=q_label,
    )

    metadata: dict[str, Any] = {
        "filename": filename,
        "file_size_bytes": len(bundle),
        "quarter": q_label,
        "recs_included": [r["num"] for r in RBI_RECS],
        "agents_included": evidence["total_agents"],
        "incidents_included": evidence["incidents_quarter"],
        "audit_rows_included": evidence["audit_rows_quarter"],
        "conformance_score": conformance_score(evidence),
        "exported_by": exported_by,
        "exported_at": datetime.utcnow().isoformat(),
    }
    return bundle, filename, metadata
