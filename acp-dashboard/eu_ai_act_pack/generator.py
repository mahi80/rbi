"""Pack-generation orchestrator.

Pulls together evidence + scorecard + per-article PDFs + CSVs + README into
a single zip. Called from the ``POST /api/eu-ai-act/agent/{id}/pack`` endpoint.

The endpoint owns the DB session lifecycle; this module only consumes it.
Returning bytes (not a stream) because the zip is small enough to fit in
memory comfortably (typical: 200-500 KB; max with 12mo of traces: ~5-15 MB).
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import eu_ai_act
from .articles import (
    article_filename,
    generate_article,
    generate_executive_summary,
    generate_gap_analysis,
)
from .csv_export import audit_log_csv, traces_csv
from .evidence import gather_evidence
from .zip_assembly import assemble, render_readme


def generate_pack(session, agent_id: str, *, exported_by: str = "system") -> tuple[bytes, str, dict]:
    """Build the EU AI Act compliance pack for one agent.

    Returns:
        (zip_bytes, filename, metadata) where metadata is a dict suitable
        for persisting to ``eu_ai_act_pack_exports``.

    Raises:
        ValueError if the agent doesn't exist or hasn't been classified.
    """
    evidence = gather_evidence(session, agent_id)
    agent = evidence["agent"]
    classification = evidence.get("classification") or {}
    tier = classification.get("tier") or eu_ai_act.RISK_TIER_HIGH  # default-to-high for unclassified

    # Compute scorecard fresh against current enabled controls (don't rely on a
    # stale assessment row — auditor expects the pack to reflect current state).
    scorecard = eu_ai_act.compute_scorecard(
        tier, enabled_controls=evidence.get("enabled_controls"),
    )

    # Article PDFs — only those applicable to this tier
    applicable_articles = [a["article"] for a in eu_ai_act.EU_AI_ACT_ARTICLES
                           if tier in a["applicable_to"]]
    pdfs: list[tuple[str, bytes]] = []
    for article_id in applicable_articles:
        scorecard_row = next(
            (r for r in scorecard["articles"] if r["article"] == article_id),
            {},
        )
        try:
            pdf_bytes = generate_article(article_id, agent, evidence, scorecard_row)
            pdfs.append((article_filename(article_id), pdf_bytes))
        except Exception as exc:  # pragma: no cover — defensive
            # Don't kill the whole pack if one article generator hiccups; record
            # the failure as a 1-line text file inside the zip instead.
            pdfs.append((
                f"{article_filename(article_id)}.error.txt",
                f"Article {article_id} generation failed: {exc}".encode("utf-8"),
            ))

    # Composite PDFs — generated last (depend on full scorecard)
    pdfs.insert(0, ("00_executive_summary.pdf",
                    generate_executive_summary(agent, evidence, scorecard)))
    pdfs.append(("12_gap_analysis.pdf",
                 generate_gap_analysis(agent, evidence, scorecard)))

    # Article 12 CSV exports
    audit_csv = audit_log_csv(evidence.get("audit_log_rows") or [])
    trace_csv = traces_csv(evidence.get("trace_rows") or [])

    # README.html cover sheet
    readme = render_readme(
        agent_code=agent.get("agent_code") or agent_id,
        agent_name=agent.get("name") or "—",
        tier=eu_ai_act.RISK_TIER_LABELS.get(tier, tier),
        articles_included=applicable_articles,
        generated_at=datetime.utcnow().isoformat(),
    )

    bundle, filename = assemble(
        pdfs=pdfs,
        audit_log_csv=audit_csv,
        traces_csv=trace_csv,
        readme_html=readme,
        agent_code=agent.get("agent_code") or agent_id,
    )

    metadata: dict[str, Any] = {
        "filename": filename,
        "file_size_bytes": len(bundle),
        "tier": tier,
        "articles_included": applicable_articles,
        "scorecard_overall": scorecard.get("overall_score"),
        "fully_satisfied_count": scorecard.get("fully_satisfied_count"),
        "applicable_count": scorecard.get("applicable_count"),
        "exported_by": exported_by,
        "exported_at": datetime.utcnow().isoformat(),
        "audit_rows_included": len(evidence.get("audit_log_rows") or []),
        "trace_rows_included": len(evidence.get("trace_rows") or []),
        "incident_rows_included": len(evidence.get("incident_rows") or []),
    }
    return bundle, filename, metadata
