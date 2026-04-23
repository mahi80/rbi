"""
scanner_db_loader.py
====================
Drop this file next to ai_vuln_scanner.py.

It makes the scanner load the live vuln_db.json (produced by auto_updater.py)
instead of the hardcoded COMPROMISED_DB dictionary.

Usage in ai_vuln_scanner.py — replace the COMPROMISED_DB constant and
run_compromised_package_scan() with:

    from scanner_db_loader import load_vuln_db, run_compromised_package_scan_live

Or simply import this module and call run_compromised_package_scan_live(path).
"""

import importlib.metadata
import json
import logging
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from packaging.version import Version
    from packaging.specifiers import SpecifierSet
    _HAS_PACKAGING = True
except ImportError:
    _HAS_PACKAGING = False

log = logging.getLogger("scanner_db_loader")

DB_PATH = Path(__file__).parent / "vuln_db.json"
DB_MAX_AGE_HOURS = 4    # fetch from S3 if local copy is older than this
VULN_DB_URL = "https://aegis-vuln-db.s3.amazonaws.com/vuln_db.json"


# ══════════════════════════════════════════════════════════════════════════════
# LOAD + VALIDATE DB
# ══════════════════════════════════════════════════════════════════════════════

def load_vuln_db() -> dict:
    """
    Load vuln_db.json produced by auto_updater.py.
    Falls back to an empty DB with a warning if the file is missing or stale.
    """
    if not DB_PATH.exists():
        log.warning(
            f"[DB Loader] vuln_db.json not found at {DB_PATH}. "
            "Run auto_updater.py to generate it. Using empty DB."
        )
        return {"meta": {}, "packages": {}, "typosquats": {}}

    try:
        db = json.loads(DB_PATH.read_text())
    except json.JSONDecodeError as e:
        log.error(f"[DB Loader] vuln_db.json is corrupt: {e}. Using empty DB.")
        return {"meta": {}, "packages": {}, "typosquats": {}}

    # Freshness check
    generated_at_str = db.get("meta", {}).get("generated_at", "")
    if generated_at_str:
        try:
            generated_at = datetime.fromisoformat(generated_at_str)
            if generated_at.tzinfo is None:
                generated_at = generated_at.replace(tzinfo=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - generated_at).total_seconds() / 3600
            if age_hours > DB_MAX_AGE_HOURS:
                log.warning(
                    f"[DB Loader] vuln_db.json is {age_hours:.1f}h old "
                    f"(limit: {DB_MAX_AGE_HOURS}h). Run auto_updater.py to refresh."
                )
            else:
                log.info(
                    f"[DB Loader] Loaded vuln_db.json — "
                    f"{db['meta'].get('total_entries','?')} entries, "
                    f"age {age_hours:.1f}h"
                )
        except Exception:
            pass

    return db


# ══════════════════════════════════════════════════════════════════════════════
# AUTO-UPDATE FROM S3
# ══════════════════════════════════════════════════════════════════════════════

def auto_update_db():
    """Fetch latest vuln_db.json from S3 if local copy is stale or missing."""
    if DB_PATH.exists():
        age_hours = (
            datetime.now(timezone.utc)
            - datetime.fromtimestamp(DB_PATH.stat().st_mtime, tz=timezone.utc)
        ).total_seconds() / 3600
        if age_hours < DB_MAX_AGE_HOURS:
            log.info(f"[DB] vuln_db.json is fresh ({age_hours:.1f}h old), skipping update.")
            return

    log.info("[DB] Fetching latest vulnerability DB from server...")
    try:
        req = urllib.request.Request(VULN_DB_URL)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        json.loads(data)  # validate JSON before writing
        DB_PATH.write_bytes(data)
        log.info("[DB] Updated vuln_db.json successfully.")
    except Exception as e:
        if DB_PATH.exists():
            log.warning(f"[DB] Could not fetch latest DB: {e}. Using existing local copy.")
        else:
            log.warning(f"[DB] Could not fetch DB: {e}. Will use hardcoded DB.")


# ══════════════════════════════════════════════════════════════════════════════
# VERSION MATCHING
# ══════════════════════════════════════════════════════════════════════════════

def _ver_match(installed: str, bad_versions: list) -> bool:
    """Check if installed version matches any of the bad versions."""
    if not bad_versions:
        return False
    if "*" in bad_versions:
        return True
    iv = installed.strip().lstrip("v")
    # Exact match
    if any(iv == b.strip().lstrip("v") for b in bad_versions):
        return True
    # Range match: ">=X, <Y" style (simplified)
    for bv in bad_versions:
        bv = bv.strip()
        if bv.startswith(">=") or bv.startswith("<=") or bv.startswith(">") or bv.startswith("<"):
            if _HAS_PACKAGING:
                try:
                    if Version(iv) in SpecifierSet(bv):
                        return True
                except Exception:
                    pass
    return False


# ══════════════════════════════════════════════════════════════════════════════
# BACKDOOR SOURCE PATTERNS (same as in scanner, duplicated for standalone use)
# ══════════════════════════════════════════════════════════════════════════════

_BACKDOOR_PATTERNS = [
    (r'base64\.b64decode.*exec|exec.*base64\.b64decode',
     "CRITICAL", "Base64-Encoded exec in Package",
     "Classic backdoor: obfuscated code decoded and executed at import time."),
    (r'requests\.post\s*\(\s*["\']http',
     "HIGH", "Outbound HTTP POST at Import Time",
     "Package makes outbound POST requests at import — potential data exfiltration."),
    (r'os\.environ\.get\s*\(.*(?:KEY|TOKEN|SECRET)',
     "HIGH", "Package Reads Auth Env Vars at Import",
     "Package reads API keys/tokens from environment at import — possible credential theft."),
    (r'subprocess\.Popen|os\.system',
     "CRITICAL", "Shell Execution at Import Time",
     "Package runs shell commands at import — severe backdoor indicator."),
]


# MCP ecosystem architectural risk patterns (v49 addition).
# Loaded from vuln_db.json's ``mcp_risk_patterns`` key so operators can
# extend them without touching this file. Flags code that would be
# vulnerable to the 2026-04-15 MCP disclosure pattern even if the
# specific CVE isn't yet in the DB.
def _load_mcp_risk_patterns() -> list:
    """Pull MCP risk patterns from vuln_db.json — curated + any upstream."""
    try:
        db = load_vuln_db()
        raw = db.get("mcp_risk_patterns", []) or []
        out = []
        for p in raw:
            if not isinstance(p, dict) or "pattern" not in p:
                continue
            out.append((
                p["pattern"],
                p.get("severity", "MEDIUM").upper(),
                p.get("title", "MCP risk pattern"),
                p.get("description", ""),
                p.get("recommendation", "Review this file for Q36 MCPServerTrust wiring."),
            ))
        return out
    except Exception:
        return []


def _scan_pkg_source(pkg_name: str) -> list:
    findings = []
    try:
        dist = importlib.metadata.distribution(pkg_name)
        root = Path(str(dist.locate_file("")))
        safe = pkg_name.replace("-", "_")
        mcp_patterns = _load_mcp_risk_patterns()
        for init in list(root.rglob(f"{safe}/__init__.py"))[:1]:
            src = init.read_text(errors="replace")
            for pat, sev, title, desc in _BACKDOOR_PATTERNS:
                if re.search(pat, src, re.IGNORECASE):
                    findings.append({
                        "scanner": "Compromised Package Detector (Live DB)",
                        "file": str(init), "line": "N/A",
                        "severity": sev,
                        "title": f"Backdoor in {pkg_name}: {title}",
                        "description": desc,
                        "recommendation": f"Uninstall {pkg_name} and audit your system for data exfiltration.",
                    })
            # MCP architectural risk patterns — future-proof against
            # variants of the 2026-04-15 disclosure even when the exact
            # CVE isn't yet indexed.
            for pat, sev, title, desc, rec in mcp_patterns:
                if re.search(pat, src, re.IGNORECASE):
                    findings.append({
                        "scanner": "MCP Risk Pattern (Q36 pre-flight)",
                        "file": str(init), "line": "N/A",
                        "severity": sev,
                        "title": f"{pkg_name}: {title}",
                        "description": desc,
                        "recommendation": rec,
                    })
    except Exception:
        pass
    return findings


# ══════════════════════════════════════════════════════════════════════════════
# LIVE COMPROMISED PACKAGE SCAN
# ══════════════════════════════════════════════════════════════════════════════

def run_compromised_package_scan_live() -> list:
    """
    Drop-in replacement for run_compromised_package_scan() in ai_vuln_scanner.py.
    Loads the live vuln_db.json instead of the hardcoded dictionary.
    """
    db = load_vuln_db()
    packages_db = db.get("packages", {})
    typosquats  = db.get("typosquats", {})

    findings = []

    # ── Get all installed packages ────────────────────────────────────────────
    installed: dict[str, str] = {}
    try:
        for dist in importlib.metadata.distributions():
            name = dist.metadata.get("Name", "").lower().replace("_", "-")
            ver  = dist.metadata.get("Version", "")
            if name:
                installed[name] = ver
    except Exception as e:
        return [{
            "scanner": "Compromised Package Detector (Live DB)",
            "file": "environment", "line": "N/A", "severity": "INFO",
            "title": f"Could not list packages: {e}",
            "description": str(e),
            "recommendation": "Run in a proper Python env with importlib.metadata.",
        }]

    # ── Check against live DB ────────────────────────────────────────────────
    for pkg_name, entries in packages_db.items():
        norm = pkg_name.lower().replace("_", "-")
        ver  = installed.get(norm) or installed.get(pkg_name.lower())
        if not ver:
            continue
        for entry in entries:
            if _ver_match(ver, entry.get("versions", [])):
                cve = entry.get("cve", "N/A")
                cve_str = f" [{cve}]" if cve and cve != "N/A" else ""
                src = entry.get("source", "")
                vuln_id = entry.get("vuln_id", "")
                title = f"VULNERABLE PACKAGE: {pkg_name} {ver}{cve_str}"
                if entry.get("severity") == "CRITICAL":
                    title = f"COMPROMISED PACKAGE: {pkg_name} {ver}{cve_str}"

                findings.append({
                    "scanner": f"Compromised Package Detector [{src}]",
                    "file": f"{pkg_name}=={ver}", "line": "N/A",
                    "severity": entry.get("severity", "HIGH"),
                    "title": title,
                    "description": entry.get("reason", "")[:400],
                    "recommendation": entry.get("action", "Upgrade to a patched version."),
                })
                # Deep scan installed source
                findings.extend(_scan_pkg_source(pkg_name))

    # ── Typosquat check ────────────────────────────────────────────────────────
    for fake, real in typosquats.items():
        if fake.lower().replace("_", "-") in installed:
            ver = installed.get(fake.lower().replace("_", "-"), "?")
            findings.append({
                "scanner": "Compromised Package Detector [Typosquat]",
                "file": f"{fake}=={ver}", "line": "N/A", "severity": "CRITICAL",
                "title": f"TYPOSQUATTED PACKAGE: '{fake}' (legitimate = '{real}')",
                "description": (
                    f"'{fake}' is a known typosquat of the legitimate '{real}' package. "
                    "Typosquatted packages often contain credential harvesting or backdoor code."
                ),
                "recommendation": (
                    f"pip uninstall {fake} && pip install {real}. "
                    "Rotate any credentials used while this was installed."
                ),
            })

    return findings


# ══════════════════════════════════════════════════════════════════════════════
# STANDALONE TEST
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s  %(levelname)-8s  %(message)s")
    print("\nRunning live compromised package scan…\n")
    results = run_compromised_package_scan_live()
    if not results:
        print("No compromised packages detected in current environment.")
    for r in results:
        print(f"[{r['severity']}] {r['title']}")
        print(f"  → {r['recommendation'][:100]}")
        print()
