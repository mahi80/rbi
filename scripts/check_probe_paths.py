#!/usr/bin/env python3
"""check_probe_paths.py — verify deploy/probe URL paths match registered backend routes.

Walks deploy/, charts/, infra/, scripts/ recursively and extracts URL-path
strings from probe / healthcheck / curl-style configs. Compares each against
the FastAPI routes registered in acp-dashboard/app.py. Fails if any asserted
path is missing from the registered set (and isn't in the small allowlist
of paths owned by other services).

Catches the bug class where a deploy probe targets a path that isn't a real
backend route — the SPA fallback returns 200 and the probe "passes" without
verifying the backend is alive (motivating example: PR #30 fixed 14 files
where probes hit /api/health instead of /health).

Auto-discovery: no hardcoded file list. Adding a new deploy template
(say deploy/oci/main.tf) is automatically covered.

Run locally:
    python scripts/check_probe_paths.py

CI: see .github/workflows/acp-verifier.yml::probe-paths.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "acp-dashboard" / "app.py"

SCAN_DIRS = ["deploy", "charts", "infra", "scripts"]
SKIP_DIRS = {".terraform", "node_modules", ".git", "__pycache__", "dist", "build", "venv", ".venv"}

# Per-extension regex sets. Each pattern must capture the URL path in group 1.
# Patterns use re.IGNORECASE via the (?i) inline flag so e.g. App Runner's
# "Path: /health" (capital P) matches the same pattern as "path: /health".
EXTRACTORS: dict[str, list[str]] = {
    ".bicep": [r"(?i)path:\s*['\"]?(/[\w\-./{}]+)['\"]?"],
    ".tf": [
        r'(?i)path\s*=\s*"(/[\w\-./{}]+)"',
        r'(?i)request_path\s*=\s*"(/[\w\-./{}]+)"',
    ],
    ".yaml": [r"(?i)path:\s*['\"]?(/[\w\-./{}]+)['\"]?"],
    ".yml": [r"(?i)path:\s*['\"]?(/[\w\-./{}]+)['\"]?"],
    ".sh": [
        r"localhost:\d+(/[\w\-./{}]+)",
        r"dashboard\.acpgovernance\.com(/[\w\-./{}]+)",
    ],
    ".bash": [
        r"localhost:\d+(/[\w\-./{}]+)",
        r"dashboard\.acpgovernance\.com(/[\w\-./{}]+)",
    ],
    ".md": [
        r"dashboard\.acpgovernance\.com(/[\w\-./{}]+)",
        r'"path":\s*"(/[^"]+)"',
    ],
}

# Paths owned by services other than the dashboard backend. Skipped.
ALLOWLIST: set[str] = {
    "/api/v1/public-key",          # license server (acp-license-server, AWS EC2)
    "/api/v1/licenses/validate",   # license server
    "/api/public/health",          # Langfuse's native health endpoint
}

# Paths beginning with these prefixes are filesystem mounts or non-HTTP resource
# paths, not URL probes. Catches false positives like `mount_path: /var/run/secrets`
# or Databricks workspace notebook paths.
FILESYSTEM_PREFIXES = (
    "/var/", "/usr/", "/etc/", "/tmp/", "/root/", "/home/",
    "/app/", "/run/", "/opt/", "/proc/", "/sys/", "/dev/",
    "/mnt/", "/srv/", "/data/",
    "/Workspace/",  # Databricks notebook paths
    "/Repos/",      # Databricks repo paths
)

DECORATOR_RE = re.compile(
    r'@(?:app|router)\.(?:get|post|put|delete|patch|api_route|head|options)'
    r'\(\s*["\']([^"\']+)["\']'
)


def extract_routes() -> set[str]:
    text = BACKEND.read_text(encoding="utf-8", errors="ignore")
    return {m.group(1) for m in DECORATOR_RE.finditer(text)}


def route_matches(route: str, asserted: str) -> bool:
    """Match an asserted path against a registered route, allowing FastAPI {param} placeholders."""
    if route == asserted:
        return True
    if "{" not in route:
        return False
    pattern = re.escape(route)
    pattern = re.sub(r"\\{[^}]+\\}", r"[^/]+", pattern)
    return re.fullmatch(pattern, asserted) is not None


def is_filesystem_path(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in FILESYSTEM_PREFIXES)


def scan_files() -> list[tuple[Path, list[str]]]:
    """Walk SCAN_DIRS, return [(file, extracted_paths), ...] for files with matches."""
    out: list[tuple[Path, list[str]]] = []
    for top in SCAN_DIRS:
        d = REPO / top
        if not d.exists():
            continue
        for f in d.rglob("*"):
            if not f.is_file():
                continue
            if any(part in SKIP_DIRS for part in f.parts):
                continue
            ext = f.suffix.lower()
            if ext not in EXTRACTORS:
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            paths: list[str] = []
            for regex in EXTRACTORS[ext]:
                paths.extend(re.findall(regex, text))
            if paths:
                out.append((f, paths))
    return out


def main() -> int:
    if not BACKEND.exists():
        print(f"FATAL: {BACKEND} not found", file=sys.stderr)
        return 2

    routes = extract_routes()
    if not routes:
        print(
            f"FATAL: zero routes extracted from {BACKEND.relative_to(REPO)} -- regex broken?",
            file=sys.stderr,
        )
        return 2
    print(f"Backend routes registered: {len(routes)} in {BACKEND.relative_to(REPO).as_posix()}")

    seen = 0
    files_scanned = 0
    mismatches: list[tuple[str, str]] = []

    for f, paths in scan_files():
        files_scanned += 1
        rel = f.relative_to(REPO).as_posix()
        for raw in paths:
            asserted = raw.split("?")[0].split("#")[0].rstrip("/")
            if not asserted.startswith("/"):
                continue
            if is_filesystem_path(asserted):
                continue
            if asserted in ALLOWLIST:
                continue
            seen += 1
            if any(route_matches(r, asserted) for r in routes):
                continue
            mismatches.append((rel, raw))

    print(f"Probe paths inspected: {seen} (files with matches: {files_scanned})")

    if mismatches:
        print()
        print("FAIL: the following probe paths are not registered backend routes:")
        for rel, raw in mismatches:
            print(f"  {rel}: {raw!r} -- no @app.get/post matches")
        print()
        print("Fix options:")
        print("  - Add the route to acp-dashboard/app.py")
        print("  - Fix the typo in the deploy config")
        print("  - If the path belongs to another service (license, gateway, etc.),")
        print("    add it to ALLOWLIST in this script with a one-line reason")
        return 1

    print("OK: all probe paths match registered routes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
