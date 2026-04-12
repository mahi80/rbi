"""AEGIS AI Vulnerability Scanner — vendored from mahi80/antivirus.

Provides 4 fast scan modules for AI/LLM agentic code:
- Custom AST scan (hardcoded keys, eval/exec, SQL injection, prompt injection)
- Agent Intent scan (shell exec, file delete, cloud access, network calls)
- Compromised Package scan (1594 known-bad versions from vuln_db.json)
- Token Exfiltration scan (credential leaks in HTTP, logs, base64)

Usage from ACP dashboard:
    from vuln_scanner import run_vuln_scan
    findings, summary, pdf_path = run_vuln_scan("/path/to/code", "req_id")
"""

import json
import os
from pathlib import Path


def run_vuln_scan(project_path: str, req_id: str = "scan") -> tuple[list, dict, str]:
    """Run all fast vulnerability scan modules on a project directory.

    Returns:
        (findings_list, summary_dict, pdf_path)
    """
    from .ai_vuln_scanner import (
        run_custom_ast_scan, run_agent_intent_scan,
        run_compromised_package_scan, run_token_exfiltration_scan,
        dedupe, sort_f, summary, write_pdf,
    )

    scan_path = Path(project_path).resolve()
    all_findings = []

    # Run 4 fast modules (~100ms total for typical project)
    try:
        all_findings.extend(run_custom_ast_scan(scan_path))
    except Exception as e:
        all_findings.append({"severity": "INFO", "file": "scanner", "line": 0,
                             "message": f"AST scan error: {e}", "module": "ast"})
    try:
        all_findings.extend(run_agent_intent_scan(scan_path))
    except Exception as e:
        all_findings.append({"severity": "INFO", "file": "scanner", "line": 0,
                             "message": f"Intent scan error: {e}", "module": "intent"})
    try:
        all_findings.extend(run_compromised_package_scan())
    except Exception:
        pass  # No installed packages to check in dashboard context
    try:
        all_findings.extend(run_token_exfiltration_scan(scan_path))
    except Exception as e:
        all_findings.append({"severity": "INFO", "file": "scanner", "line": 0,
                             "message": f"Token exfil scan error: {e}", "module": "exfil"})

    # Dedupe and sort by severity
    all_findings = sort_f(dedupe(all_findings))

    # Generate summary
    vuln_summary = summary(all_findings) if all_findings else {
        "total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0
    }

    # Generate PDF as bytes (stored in DB for persistence)
    pdf_bytes = b""
    try:
        import io
        buf = io.BytesIO()
        write_pdf(all_findings, buf)
        pdf_bytes = buf.getvalue()
    except Exception:
        pass  # PDF generation failed, JSON still available

    return all_findings, vuln_summary, pdf_bytes
