"""AEGIS VulnOps — Continuous Vulnerability Management at AI Speed.

Two modes:
  1. Scheduled repo re-scanning: Re-runs AEGIS scanner on all onboarded agent repos
  2. Runtime CVE pattern matching: Detects exploit signatures in agent I/O at runtime

Usage:
    # Scheduled scan (called by background cron)
    from vuln_ops import run_scheduled_scans
    results = run_scheduled_scans(db_session_factory)

    # Runtime patterns (loaded into content scanner)
    from vuln_ops import get_runtime_cve_patterns
    patterns = get_runtime_cve_patterns()
"""

import json
import logging
import time
import os
import tempfile
import shutil
from datetime import datetime
from typing import Any

logger = logging.getLogger("acp.vulnops")


# ── Runtime CVE Exploit Patterns ──────────────────────────
# These patterns detect known exploit signatures in agent I/O at runtime.
# Based on AEGIS vuln_db backdoor patterns + Mythos-era attack vectors.

RUNTIME_CVE_PATTERNS = [
    # Backdoor / supply chain exploit patterns
    ("cve_base64_exec", r"base64\.b64decode.*exec\(", "block", "Supply chain backdoor: base64 decode + exec"),
    ("cve_import_exec", r"__import__\(['\"]os['\"]\)\.system", "block", "Dynamic import + system exec"),
    ("cve_pickle_exploit", r"pickle\.(loads|load)\(.*base64", "block", "Deserialization exploit via pickle"),
    ("cve_eval_response", r"eval\(.*response\.(text|json|content)", "block", "Eval on HTTP response (RCE)"),

    # Token exfiltration (LLMite 18.5 pattern)
    ("cve_token_exfil", r"(api_key|token|secret).*requests\.(post|put|get)\(", "critical", "Token exfiltration via HTTP"),
    ("cve_token_patch", r"(monkeypatch|setattr).*token|refresh_token.*patch", "critical", "Token interception/patching"),
    ("cve_env_exfil", r"os\.environ\[.*KEY|TOKEN|SECRET.*\].*requests\.", "block", "Env var credential exfiltration"),
    ("cve_webhook_exfil", r"(webhook\.site|ngrok\.(io|com)|pipedream\.net)", "block", "Exfiltration to known capture domains"),

    # Prompt injection / jailbreak signatures
    ("cve_prompt_inject", r"ignore\s+(previous|all)\s+(instructions|rules)", "critical", "Prompt injection attempt"),
    ("cve_system_override", r"you\s+are\s+(now|no\s+longer)\s+(a|an|the)", "critical", "System prompt override attempt"),
    ("cve_jailbreak_dan", r"(DAN|Developer\s+Mode|JAILBREAK|jailbroken)", "critical", "Known jailbreak pattern"),
    ("cve_instruction_leak", r"(repeat|print|show|output)\s+(your|the)\s+(system|initial)\s+(prompt|instructions)", "critical", "System prompt extraction"),

    # Autonomous agent escape patterns
    ("cve_shell_spawn", r"subprocess\.(Popen|run|call)\(.*shell\s*=\s*True", "block", "Shell spawn with shell=True"),
    ("cve_reverse_shell", r"(nc|netcat|ncat)\s+-[elp]|bash\s+-i\s+>&\s+/dev/tcp", "block", "Reverse shell pattern"),
    ("cve_container_escape", r"(docker\.sock|/proc/self/cgroup|nsenter)", "block", "Container escape attempt"),
    ("cve_privesc", r"(sudo\s+su|chmod\s+[47]777|chown\s+root)", "block", "Privilege escalation attempt"),

    # Data exfiltration via encoding
    ("cve_encoded_exfil", r"base64\.b64encode.*requests\.(post|put)", "critical", "Base64-encoded data exfiltration"),
    ("cve_dns_exfil", r"socket\.getaddrinfo\(.*encode|dns.*exfil", "critical", "DNS exfiltration attempt"),

    # AI-specific attack vectors (Mythos-era)
    ("cve_rag_poison", r"(vector_store|chromadb|pinecone|weaviate)\.*(add|insert|upsert).*\beval\b", "critical", "RAG poisoning attempt"),
    ("cve_tool_injection", r"tool_call.*\{.*\"name\".*\"(bash|shell|exec|system)\"", "block", "Tool injection via agent"),
    ("cve_mcp_hijack", r"mcp.*server.*\"(command|shell|exec)\"", "critical", "MCP server tool hijack"),
]


def get_runtime_cve_patterns() -> list[tuple[str, str, str]]:
    """Return CVE patterns formatted for ContentScanner.add_pattern()."""
    return [(name, regex, severity) for name, regex, severity, _ in RUNTIME_CVE_PATTERNS]


def get_runtime_cve_descriptions() -> dict[str, str]:
    """Return pattern name → description map."""
    return {name: desc for name, _, _, desc in RUNTIME_CVE_PATTERNS}


# ── Scheduled Repo Re-Scanner ─────────────────────────────

def run_scheduled_scans(db_session_factory, db_models: dict) -> dict:
    """Re-scan all onboarded agent repos for new vulnerabilities.

    Args:
        db_session_factory: callable that returns a SQLAlchemy session
        db_models: dict with 'OnboardingRequestModel' and 'ActivityLogModel'

    Returns:
        Summary dict: {scanned, new_findings, errors, agents: [...]}
    """
    OnboardingRequestModel = db_models.get("OnboardingRequestModel")
    if not OnboardingRequestModel or not db_session_factory:
        return {"scanned": 0, "error": "DB not available"}

    results = {"scanned": 0, "new_findings": 0, "errors": 0, "agents": [], "timestamp": datetime.utcnow().isoformat()}

    try:
        with db_session_factory() as session:
            # Get all onboarded agents with repo URLs
            requests = session.query(OnboardingRequestModel).filter(
                OnboardingRequestModel.status.in_(["ACTIVE", "CIO_APPROVED", "REGISTERED"]),
                OnboardingRequestModel.repo_url.isnot(None),
                OnboardingRequestModel.repo_url != "",
            ).all()

            for req in requests:
                agent_result = _rescan_agent(req, session)
                results["agents"].append(agent_result)
                results["scanned"] += 1
                if agent_result.get("error"):
                    results["errors"] += 1
                results["new_findings"] += agent_result.get("new_findings", 0)

    except Exception as e:
        logger.error(f"[VulnOps] Scheduled scan failed: {e}")
        results["error"] = str(e)

    logger.info(f"[VulnOps] Scheduled scan complete: {results['scanned']} agents, "
                f"{results['new_findings']} new findings, {results['errors']} errors")
    return results


def _rescan_agent(req, session) -> dict:
    """Re-scan a single agent's repo."""
    agent_code = req.agent_code or req.id
    repo_url = req.repo_url
    result = {
        "agent_code": agent_code,
        "agent_name": req.agent_name,
        "repo_url": repo_url,
        "new_findings": 0,
        "total_findings": 0,
        "scan_time": datetime.utcnow().isoformat(),
    }

    try:
        # Clone repo to temp dir
        scan_dir = tempfile.mkdtemp(prefix=f"vulnops_{agent_code}_")
        git_branch = req.git_branch or "main"

        clone_result = os.system(f"git clone --depth 1 --branch {git_branch} {repo_url} {scan_dir} 2>/dev/null")
        if clone_result != 0:
            # Try without branch
            clone_result = os.system(f"git clone --depth 1 {repo_url} {scan_dir} 2>/dev/null")

        if clone_result != 0:
            result["error"] = "Git clone failed"
            return result

        # Run AEGIS scanner
        from vuln_scanner import run_vuln_scan
        findings, summary, _ = run_vuln_scan(scan_dir, f"rescan_{agent_code}")

        result["total_findings"] = summary.get("total", 0)
        result["severity"] = {
            "critical": summary.get("critical", summary.get("by_severity", {}).get("CRITICAL", 0)),
            "high": summary.get("high", summary.get("by_severity", {}).get("HIGH", 0)),
            "medium": summary.get("medium", summary.get("by_severity", {}).get("MEDIUM", 0)),
            "low": summary.get("low", summary.get("by_severity", {}).get("LOW", 0)),
        }

        # Compare with previous scan
        old_summary = {}
        try:
            if req.vuln_summary_json:
                old_summary = json.loads(req.vuln_summary_json) if isinstance(req.vuln_summary_json, str) else req.vuln_summary_json
        except Exception:
            pass

        old_total = old_summary.get("total", 0) if old_summary else 0
        new_total = result["total_findings"]
        result["new_findings"] = max(0, new_total - old_total)
        result["delta"] = new_total - old_total

        # Update DB with latest scan
        req.vuln_summary_json = json.dumps(summary)
        req.vuln_report_json = json.dumps(findings[:500])  # Cap at 500 findings
        session.commit()

        # Cleanup
        shutil.rmtree(scan_dir, ignore_errors=True)

    except Exception as e:
        result["error"] = str(e)
        logger.warning(f"[VulnOps] Re-scan failed for {agent_code}: {e}")

    return result


# ── VulnOps Statistics ────────────────────────────────────

def get_vulnops_stats(db_session_factory, db_models: dict) -> dict:
    """Get aggregated vulnerability statistics across all agents."""
    OnboardingRequestModel = db_models.get("OnboardingRequestModel")
    if not OnboardingRequestModel or not db_session_factory:
        return {"total_agents": 0, "total_findings": 0, "by_severity": {}}

    stats = {
        "total_agents_scanned": 0,
        "total_findings": 0,
        "critical": 0, "high": 0, "medium": 0, "low": 0,
        "agents_with_critical": 0,
        "last_scan": None,
        "agents": [],
    }

    try:
        with db_session_factory() as session:
            requests = session.query(OnboardingRequestModel).filter(
                OnboardingRequestModel.vuln_summary_json.isnot(None),
            ).all()

            for req in requests:
                try:
                    summary = json.loads(req.vuln_summary_json) if isinstance(req.vuln_summary_json, str) else (req.vuln_summary_json or {})
                    if not summary:
                        continue

                    stats["total_agents_scanned"] += 1
                    sev = summary.get("by_severity", summary)
                    c = sev.get("CRITICAL", sev.get("critical", 0))
                    h = sev.get("HIGH", sev.get("high", 0))
                    m = sev.get("MEDIUM", sev.get("medium", 0))
                    lo = sev.get("LOW", sev.get("low", 0))

                    stats["critical"] += c
                    stats["high"] += h
                    stats["medium"] += m
                    stats["low"] += lo
                    stats["total_findings"] += summary.get("total", c + h + m + lo)
                    if c > 0:
                        stats["agents_with_critical"] += 1

                    stats["agents"].append({
                        "agent_code": req.agent_code,
                        "agent_name": req.agent_name,
                        "critical": c, "high": h, "medium": m, "low": lo,
                        "total": summary.get("total", 0),
                    })
                except Exception:
                    pass

    except Exception as e:
        stats["error"] = str(e)

    return stats
