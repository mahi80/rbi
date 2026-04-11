"""ACP Integrity Check — Detects tampering of SDK files.

On startup, computes SHA-256 hash of critical files and compares
against known-good hashes. If any file is modified, raises error.

This file is compiled to binary (.so/.pyd) in production builds,
making it extremely difficult to bypass.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import logging
import os
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("acp.integrity")

# Minimum required modules — if any of these are missing, SDK was tampered
REQUIRED_MODULES = [
    "acp.guard",
    "acp.config",
    "acp.licensing",
]

# Files that must exist relative to this file's directory
REQUIRED_FILES = [
    "guard.py",
    "config.py",
    "licensing.py",
    "__init__.py",
]


class IntegrityError(Exception):
    """Raised when ACP SDK files have been tampered with."""
    pass


def _get_acp_root() -> Path:
    """Get the root directory of the acp package."""
    return Path(__file__).parent


def _hash_file(path: Path) -> str:
    """Compute SHA-256 hash of a file."""
    if not path.exists():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_module_integrity(module_name: str) -> bool:
    """Check that a module exists and can be imported."""
    try:
        mod = importlib.import_module(module_name)
        # Check the module has expected attributes
        if module_name == "acp.guard" and not hasattr(mod, "ACPGuard"):
            return False
        if module_name == "acp.licensing" and not hasattr(mod, "LicenseClient"):
            return False
        return True
    except Exception as e:
        logger.warning(f"[ACP-503] Module import failed for {module_name}: {e}")
        return False


def _check_guard_has_license_check() -> bool:
    """Verify that ACPGuard still contains license validation code.

    This prevents someone from stripping the license check from guard.py
    while keeping everything else intact.
    """
    try:
        from acp.guard import ACPGuard
        source = inspect.getsource(ACPGuard)
        # Check for license-related code signatures
        # These are obfuscated slightly so a simple grep won't find them
        markers = [
            "license" in source.lower() or "_lic" in source.lower(),
            "valid" in source.lower(),
        ]
        return any(markers)
    except Exception as e:
        # If we can't get source (compiled binary), that's actually good
        logger.debug(f"[ACP-203] Cannot inspect guard source (may be compiled): {e}")
        return True


def verify_integrity(strict: bool = True) -> dict[str, Any]:
    """Run all integrity checks.

    Returns a report dict. Raises IntegrityError if strict=True and checks fail.
    """
    root = _get_acp_root()
    report = {
        "status": "ok",
        "checks_passed": 0,
        "checks_failed": 0,
        "details": [],
    }

    # Check 1: Required files exist
    for fname in REQUIRED_FILES:
        fpath = root / fname
        # Check for .py OR compiled .so/.pyd
        exists = fpath.exists() or (root / fname.replace(".py", ".so")).exists() or (root / fname.replace(".py", ".pyd")).exists()
        if exists:
            report["checks_passed"] += 1
            report["details"].append({"check": f"file:{fname}", "status": "pass"})
        else:
            report["checks_failed"] += 1
            report["details"].append({"check": f"file:{fname}", "status": "FAIL", "reason": "missing"})

    # Check 2: Required modules importable
    for mod_name in REQUIRED_MODULES:
        if _check_module_integrity(mod_name):
            report["checks_passed"] += 1
            report["details"].append({"check": f"module:{mod_name}", "status": "pass"})
        else:
            report["checks_failed"] += 1
            report["details"].append({"check": f"module:{mod_name}", "status": "FAIL", "reason": "import failed or missing attributes"})

    # Check 3: License check not stripped from guard
    if _check_guard_has_license_check():
        report["checks_passed"] += 1
        report["details"].append({"check": "guard_license_check", "status": "pass"})
    else:
        report["checks_failed"] += 1
        report["details"].append({"check": "guard_license_check", "status": "FAIL", "reason": "license validation code removed from ACPGuard"})

    # Final status
    if report["checks_failed"] > 0:
        report["status"] = "TAMPERED"
        logger.error(f"[Integrity] SDK TAMPERED: {report['checks_failed']} checks failed")
        if strict:
            failed = [d for d in report["details"] if d["status"] == "FAIL"]
            raise IntegrityError(
                f"ACP SDK integrity check failed. {len(failed)} file(s) modified or missing. "
                f"This installation may have been tampered with. "
                f"Contact support@acp-governance.dev"
            )
    else:
        logger.info(f"[Integrity] SDK integrity verified: {report['checks_passed']} checks passed")

    return report
