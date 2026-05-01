"""Zip assembly for the RBI pack.

In-memory ZipFile (DEFLATE compressed). README.html cover sheet at the
root of the zip + per-rec PDFs + composites + evidence/ folder with
CSV exports.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from typing import Iterable

from .rec_data import RBI_RECS


def assemble(
    *,
    pdfs: list[tuple[str, bytes]],
    audit_log_csv: bytes | None = None,
    incidents_csv: bytes | None = None,
    ai_registry_csv: bytes | None = None,
    readme_html: str = "",
    organization_name: str = "Organisation",
    quarter: str = "QUARTER",
) -> tuple[bytes, str]:
    """Build the zip in-memory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if readme_html:
            zf.writestr("README.html", readme_html)
        for name, data in pdfs:
            if data:
                zf.writestr(name, data)
        if audit_log_csv:
            zf.writestr("evidence/audit_log.csv", audit_log_csv)
        if incidents_csv:
            zf.writestr("evidence/incidents.csv", incidents_csv)
        if ai_registry_csv:
            zf.writestr("evidence/ai_registry.csv", ai_registry_csv)

    bundle = buf.getvalue()
    slug = _slug(organization_name)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    filename = f"acp-rbi-free-ai-pack-{slug}-{quarter}-{timestamp}.zip"
    return bundle, filename


def _slug(name: str) -> str:
    """Filename-safe slug for the org name."""
    s = (name or "org").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "org"


def render_readme(
    *,
    organization_name: str,
    quarter: str,
    total_agents: int,
    generated_at: str,
    recs_included: list[int],
) -> str:
    """Cover sheet — what's in the zip and how to read it."""
    rec_rows = "\n".join(
        f"<tr><td><code>rec_{rec['num']:02d}_{_underscore(rec['title'])}.pdf</code></td>"
        f"<td>Rec {rec['num']} — {rec['title']}</td>"
        f"<td><b>{rec['status']}</b></td></tr>"
        for rec in RBI_RECS if rec["num"] in recs_included
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>RBI FREE-AI Compliance Pack — {organization_name} — {quarter}</title>
<style>
 body {{ font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif;
        color: #1A1D2E; line-height: 1.5; max-width: 760px; margin: 2em auto; padding: 0 1em; }}
 h1 {{ color: #6366F1; border-bottom: 2px solid #6366F1; padding-bottom: .3em; }}
 h2 {{ color: #1A1D2E; margin-top: 2em; }}
 .meta {{ background: #F3F4F6; padding: 1em; border-radius: 4px; margin: 1em 0; }}
 table {{ border-collapse: collapse; width: 100%; }}
 th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #E2E5ED; vertical-align: top; }}
 th {{ background: #6366F1; color: white; }}
 code {{ background: #F3F4F6; padding: 2px 6px; border-radius: 3px; font-size: .9em; }}
 .footer {{ color: #9096AB; font-style: italic; font-size: .9em; margin-top: 3em; }}
</style></head>
<body>
<h1>RBI FREE-AI Compliance Pack</h1>
<p>This pack documents conformance with the 13 RE-facing recommendations of the RBI
<i>Framework for Responsible and Ethical Enablement of Artificial Intelligence (FREE-AI),
August 2025</i>. It is intended for use by the RE's board, internal audit, and (on
request) the Reserve Bank of India.</p>

<div class="meta">
<strong>Organisation</strong>: {organization_name}<br>
<strong>Quarter</strong>: {quarter}<br>
<strong>AI agents in scope</strong>: {total_agents}<br>
<strong>Generated</strong>: {generated_at}<br>
</div>

<h2>What's in this pack</h2>
<table>
<thead><tr><th>File</th><th>What it documents</th><th>Status</th></tr></thead>
<tbody>
<tr><td><code>00_executive_summary.pdf</code></td>
    <td>Board-level rollup — conformance scoreboard + posture concerns this quarter.</td>
    <td>—</td></tr>
{rec_rows}
<tr><td><code>99_gap_analysis.pdf</code></td>
    <td>Currently-PARTIAL recs + live posture concerns + remediation plan.</td>
    <td>—</td></tr>
<tr><td><code>evidence/audit_log.csv</code></td>
    <td>Org-wide audit log for the quarter. Rec 24 audit framework evidence.</td>
    <td>—</td></tr>
<tr><td><code>evidence/incidents.csv</code></td>
    <td>Every incident logged in the quarter with severity + reporting status. Rec 22.</td>
    <td>—</td></tr>
<tr><td><code>evidence/ai_registry.csv</code></td>
    <td>Snapshot of every governed agent. Rec 23.</td>
    <td>—</td></tr>
</tbody></table>

<h2>How to read this pack</h2>
<ol>
<li>Start with <code>00_executive_summary.pdf</code> — one screen, board-level.</li>
<li>If you're an RBI inspector, jump to the rec PDFs in numerical order; each
    has the verbatim FREE-AI text + ACP coverage map + live counts.</li>
<li><code>99_gap_analysis.pdf</code> is honest about partial coverage and posture
    concerns this quarter — read this if you want to see what's not yet in place.</li>
<li><code>evidence/</code> contains raw CSVs the RBI inspector can spot-check
    against your dashboard's live data.</li>
</ol>

<p class="footer">This pack was assembled by the ACP Governance Platform.
Each PDF carries a footer with the exact UTC timestamp of its generation.
The platform records every pack export in its <code>rbi_pack_exports</code>
audit table — Rec 24 (AI audit framework) requires this evidence chain.</p>

</body></html>
"""


def _underscore(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
