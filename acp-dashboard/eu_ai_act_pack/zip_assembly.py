"""Zip assembly — composes the final pack from per-article PDF bytes.

Mirrors ``patch_bundle.py``'s pattern: in-memory ZipFile (DEFLATE compressed),
write each entry by name, return the bytes. No temp files.
"""
from __future__ import annotations

import io
import zipfile
from datetime import datetime


def assemble(
    *,
    pdfs: list[tuple[str, bytes]],
    audit_log_csv: bytes | None = None,
    traces_csv: bytes | None = None,
    readme_html: str = "",
    agent_code: str = "agent",
) -> tuple[bytes, str]:
    """Build the zip in-memory.

    Args:
      pdfs: list of (zip_path, bytes) — e.g. ("01_risk_management_plan.pdf", b"...").
      audit_log_csv: Article 12 record-keeping export (optional).
      traces_csv: Article 12 deterministic-replay material (optional).
      readme_html: auditor cover sheet content.
      agent_code: used to name the zip file.

    Returns:
      (zip_bytes, filename) — filename is `acp-eu-ai-act-pack-{code}-{ISO}.zip`.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if readme_html:
            zf.writestr("README.html", readme_html)
        for name, data in pdfs:
            if data:
                zf.writestr(name, data)
        if audit_log_csv:
            zf.writestr("04_record_keeping/audit_log.csv", audit_log_csv)
        if traces_csv:
            zf.writestr("04_record_keeping/q4_traces.csv", traces_csv)

    bundle_bytes = buf.getvalue()
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    filename = f"acp-eu-ai-act-pack-{agent_code}-{timestamp}.zip"
    return bundle_bytes, filename


def render_readme(agent_code: str, agent_name: str, tier: str, articles_included: list[str],
                  generated_at: str) -> str:
    """Auditor cover sheet — one HTML page explaining what's in the zip."""
    rows_html = "\n".join(
        f"<tr><td><code>{name}</code></td><td>{desc}</td></tr>"
        for name, desc in [
            ("README.html", "This file — what to look at and why."),
            ("00_executive_summary.pdf", "Board-level 1-page-per-article summary."),
            ("01_risk_management_plan.pdf", "Article 9 — continuous risk-management process."),
            ("02_data_governance_record.pdf", "Article 10 — data quality + governance evidence."),
            ("03_technical_documentation.pdf", "Article 11 — full technical documentation."),
            ("04_record_keeping/audit_log.csv", "Article 12 — last 12 months of audit log."),
            ("04_record_keeping/q4_traces.csv", "Article 12 — Q4 trace spans (deterministic replay)."),
            ("05_transparency_notices.pdf", "Article 13 — instructions for use + transparency."),
            ("06_human_oversight_protocol.pdf", "Article 14 — human oversight protocol."),
            ("07_accuracy_robustness_report.pdf", "Article 15 — accuracy + robustness + cybersecurity."),
            ("08_quality_mgmt_system.pdf", "Article 17 — quality management system (template)."),
            ("09_conformity_checklist.pdf", "Article 43 — conformity assessment checklist."),
            ("10_post_market_monitoring.pdf", "Article 72 — post-market monitoring plan."),
            ("11_incident_register.pdf", "Article 73 — serious-incident register."),
            ("12_gap_analysis.pdf", "Rollup of all currently-missing controls + remediation."),
        ]
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>EU AI Act Compliance Pack — {agent_code}</title>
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
<h1>EU AI Act Compliance Pack</h1>
<p>This pack documents conformity of an AI agent governed by the ACP Governance Platform with the
EU AI Act (Regulation (EU) 2024/1689). It is intended for use by the provider, the deployer, internal
audit, and (if applicable) the notified body conducting the conformity assessment under Article 43.</p>

<div class="meta">
<strong>Agent</strong>: {agent_code} — {agent_name}<br>
<strong>EU AI Act risk tier</strong>: {tier}<br>
<strong>Generated</strong>: {generated_at}<br>
<strong>Articles included</strong>: {", ".join(articles_included)}<br>
</div>

<h2>What's in this pack</h2>
<table>
<thead><tr><th>File</th><th>What it documents</th></tr></thead>
<tbody>
{rows_html}
</tbody></table>

<h2>How to read this pack</h2>
<ol>
<li>Start with <code>00_executive_summary.pdf</code> — one page per article, board-level.</li>
<li>If you're the notified body / auditor, jump to <code>09_conformity_checklist.pdf</code>.</li>
<li>For per-article evidence, read each <code>0N_*.pdf</code> in numerical order.</li>
<li><code>12_gap_analysis.pdf</code> lists controls the agent does not currently run. The provider
    is responsible for closing each gap before the agent is placed on the market.</li>
</ol>

<h2>About the runtime evidence</h2>
<p>ACP enforces governance at the request layer (sub-100&nbsp;ms decisions, in-process). Every
<code>govern()</code>-decorated agent call is logged to <code>audit_log.csv</code> with deterministic
replay artifacts in <code>q4_traces.csv</code>. This satisfies Article 12 record-keeping requirements.</p>

<p class="footer">This pack was assembled by the ACP Governance Platform.
Each PDF carries a footer with the exact UTC timestamp of its generation.
The platform records every pack export in its own audit table — auditors can verify generation
history via the <code>/api/eu-ai-act/agent/{{id}}/pack/history</code> endpoint.</p>

</body></html>
"""
