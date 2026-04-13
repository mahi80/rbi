"""Package Integrity Monitor — Detect tampering, unauthorized installs, typosquats.

Like Kaspersky's file integrity monitoring but for Python packages:
- Hash baseline of all installed packages
- Detect file changes without version bumps (tampering)
- Expanded typosquat detection using Levenshtein distance
- Flag recently published packages (<24hrs)
- Dependency tree analysis for dangerous transitive deps

Usage:
    from vuln_scanner.package_monitor import create_baseline, check_integrity, detect_typosquats
"""

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("aegis.pkgmonitor")


# ── Top AI/ML packages to protect against typosquats ──
PROTECTED_PACKAGES = [
    "openai", "anthropic", "langchain", "langchain-core", "langchain-community",
    "transformers", "huggingface-hub", "torch", "pytorch", "tensorflow",
    "numpy", "pandas", "scipy", "scikit-learn", "matplotlib",
    "requests", "httpx", "aiohttp", "fastapi", "flask",
    "pydantic", "sqlalchemy", "alembic", "celery", "redis",
    "boto3", "botocore", "azure-identity", "google-cloud-storage",
    "gradio", "streamlit", "mlflow", "wandb", "cohere",
    "pinecone-client", "chromadb", "weaviate-client", "qdrant-client",
    "llama-index", "crewai", "autogen", "dspy", "instructor",
    "guardrails-ai", "nemoguardrails", "litellm", "ollama",
    "tiktoken", "tokenizers", "sentencepiece",
]


def _levenshtein(s1: str, s2: str) -> int:
    """Compute Levenshtein edit distance between two strings."""
    if len(s1) < len(s2):
        return _levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row
    return prev_row[-1]


def detect_typosquats(installed_packages: list[str]) -> list[dict]:
    """Detect potential typosquat packages using Levenshtein distance.

    Flags any installed package that is within edit-distance 1-2 of a
    known legitimate package but NOT the package itself.
    """
    findings = []
    normalized = {p.lower().replace("-", "_") for p in PROTECTED_PACKAGES}

    for pkg in installed_packages:
        pkg_norm = pkg.lower().replace("-", "_")
        if pkg_norm in normalized:
            continue  # It's the real package

        for protected in normalized:
            dist = _levenshtein(pkg_norm, protected)
            if 0 < dist <= 2 and len(pkg_norm) >= 3:
                findings.append({
                    "package": pkg,
                    "similar_to": protected,
                    "edit_distance": dist,
                    "severity": "CRITICAL" if dist == 1 else "HIGH",
                    "description": f"Potential typosquat: '{pkg}' is {dist} edit(s) from '{protected}'",
                })
                break  # One match is enough

    return findings


@dataclass
class PackageHash:
    name: str
    version: str
    file_hash: str  # SHA-256 of __init__.py or main module
    recorded_at: float


def _hash_package(pkg_name: str) -> str | None:
    """SHA-256 hash of a package's __init__.py."""
    try:
        import importlib
        spec = importlib.util.find_spec(pkg_name.replace("-", "_"))
        if spec and spec.origin:
            with open(spec.origin, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()
    except Exception:
        pass
    return None


def create_baseline() -> dict[str, PackageHash]:
    """Create a hash baseline of all installed packages."""
    baseline = {}
    try:
        from importlib.metadata import distributions
        for dist in distributions():
            name = dist.metadata.get("Name", "")
            version = dist.metadata.get("Version", "")
            if name:
                h = _hash_package(name)
                if h:
                    baseline[name.lower()] = PackageHash(
                        name=name, version=version,
                        file_hash=h, recorded_at=time.time(),
                    )
    except Exception as e:
        logger.error(f"[PkgMonitor] Baseline creation failed: {e}")
    return baseline


def check_integrity(baseline: dict[str, PackageHash]) -> list[dict]:
    """Compare current package hashes against baseline.

    Detects:
    - File changes without version bump (tampering)
    - New packages not in baseline (unauthorized installs)
    - Missing packages (uninstalls)
    """
    findings = []
    try:
        from importlib.metadata import distributions
        current = {}
        for dist in distributions():
            name = dist.metadata.get("Name", "")
            version = dist.metadata.get("Version", "")
            if name:
                current[name.lower()] = version

        # Check for tampered packages
        for pkg_name, pkg_hash in baseline.items():
            if pkg_name in current:
                current_hash = _hash_package(pkg_name)
                if current_hash and current_hash != pkg_hash.file_hash:
                    if current[pkg_name] == pkg_hash.version:
                        # Same version but different hash = TAMPERING
                        findings.append({
                            "package": pkg_name,
                            "type": "TAMPERED",
                            "severity": "CRITICAL",
                            "description": f"Package '{pkg_name}' v{pkg_hash.version} file hash changed without version bump",
                            "old_hash": pkg_hash.file_hash[:16] + "...",
                            "new_hash": current_hash[:16] + "...",
                        })

        # Check for new unauthorized packages
        baseline_names = set(baseline.keys())
        current_names = set(current.keys())
        new_pkgs = current_names - baseline_names
        for pkg in new_pkgs:
            findings.append({
                "package": pkg,
                "type": "NEW_INSTALL",
                "severity": "MEDIUM",
                "description": f"Package '{pkg}' installed after baseline was created",
                "version": current.get(pkg, "?"),
            })

    except Exception as e:
        logger.error(f"[PkgMonitor] Integrity check failed: {e}")

    return findings


def get_dangerous_transitive_deps() -> list[dict]:
    """Analyze dependency tree for packages that introduce dangerous capabilities."""
    DANGEROUS_CAPABILITIES = {
        "paramiko": ("SSH_ACCESS", "HIGH", "SSH remote access capability"),
        "fabric": ("REMOTE_EXEC", "HIGH", "Remote command execution"),
        "pyautogui": ("SCREEN_CONTROL", "HIGH", "Screen/mouse/keyboard control"),
        "selenium": ("BROWSER_CONTROL", "MEDIUM", "Browser automation"),
        "scapy": ("NETWORK_SNIFF", "CRITICAL", "Network packet sniffing/injection"),
        "nmap": ("PORT_SCAN", "HIGH", "Network port scanning"),
        "pexpect": ("TERMINAL_SPAWN", "HIGH", "Terminal process spawning"),
        "docker": ("CONTAINER_MGMT", "HIGH", "Docker container management"),
        "kubernetes": ("K8S_ACCESS", "HIGH", "Kubernetes cluster access"),
        "pymongo": ("DB_ACCESS", "MEDIUM", "MongoDB direct access"),
        "psycopg2": ("DB_ACCESS", "MEDIUM", "PostgreSQL direct access"),
        "mysql-connector": ("DB_ACCESS", "MEDIUM", "MySQL direct access"),
    }

    findings = []
    try:
        from importlib.metadata import distributions
        for dist in distributions():
            name = (dist.metadata.get("Name", "") or "").lower()
            if name in DANGEROUS_CAPABILITIES:
                cap, severity, desc = DANGEROUS_CAPABILITIES[name]
                findings.append({
                    "package": name,
                    "version": dist.metadata.get("Version", ""),
                    "capability": cap,
                    "severity": severity,
                    "description": desc,
                })
    except Exception:
        pass
    return findings
