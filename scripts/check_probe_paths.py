#!/usr/bin/env python3
"""check_probe_paths.py — verify deploy probe paths match registered backend routes.

Catches the class of bug where a deploy config (cloud probe, healthcheck,
script) asserts a URL path that isn't actually a registered FastAPI route.
The probes will silently 200 via the SPA fallback, hiding backend death.

Concrete example: PR #30 fixed 14 files where probes targeted `/api/health`,
which has no backend route — the SPA's catch-all returned 200 and the probes
"passed" without ever verifying the backend was alive.

The check parses:
  - Registered routes from acp-dashboard/app.py (@app.get/post/...)
  - Asserted paths from a curated list of probe-config files

It fails if any asserted path is missing from the registered set (and isn't
in the small allowlist of paths owned by other services like the license
server). Run it locally:

    python scripts/check_probe_paths.py

Or via CI: see .github/workflows/acp-verifier.yml::probe-paths.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "acp-dashboard" / "app.py"

PROBE_FILES: list[tuple[str, str]] = [
    ("deploy/azure/aca.bicep",     r"httpGet:\s*\{[^}]*path:\s*'([^']+)'"),
    ("deploy/gcp/cloudrun.tf",     r'http_get\s*\{[^}]*path\s*=\s*"([^"]+)"'),
    ("deploy/aws/apprunner.yaml",  r"Path:\s*(/\S+)"),
    ("deploy/docker-compose.yml",  r'localhost:\d+(/\S+?)"'),
    ("charts/acp/values.yaml",     r"path:\s*(/\S+)"),
    ("deploy/dr/runbook.md",       r"dashboard\.acpgovernance\.com(/\S+?)\s"),
    ("deploy/dr/cloudflare-lb.md", r'"path":\s*"([^"]+)"'),
    ("scripts/dr-activate.sh",     r"localhost:\d+(/\S+?)\s"),
]

ALLOWLIST: set[str] = {
    "/api/v1/public-key",
    "/api/v1/licenses/validate",
}

DECORATOR_RE = re.compile(
    r'@(?:app|router)\.(?:get|post|put|delete|patch|api_route|head|options)\(\s*["\']([^"\']+)["\']'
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


def main() -> int:
    if not BACKEND.exists():
        print(f"FATAL: {BACKEND} not found", file=sys.stderr)
        return 2

    routes = extract_routes()
    if not routes:
        print(f"FATAL: zero routes extracted from {BACKEND.relative_to(REPO)} — regex broken?",
              file=sys.stderr)
        return 2
    print(f"Backend routes registered: {len(routes)} in {BACKEND.relative_to(REPO).as_posix()}")

    mismatches: list[tuple[str, str]] = []
    seen = 0
    for rel, regex in PROBE_FILES:
        f = REPO / rel
        if not f.exists():
            print(f"  skip (missing): {rel}")
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        paths = re.findall(regex, text)
        if not paths:
            print(f"  {rel}: no probe paths matched (regex may need updating)")
            continue
        for raw in paths:
            seen += 1
            asserted = raw.split("?")[0].split("#")[0].rstrip("/")
            if not asserted.startswith("/"):
                continue
            if asserted in ALLOWLIST:
                continue
            if any(route_matches(r, asserted) for r in routes):
                continue
            mismatches.append((rel, raw))

    print(f"Probe paths inspected: {seen} across {len(PROBE_FILES)} files")

    if mismatches:
        print()
        print("FAIL: the following probe paths are not registered backend routes:")
        for rel, raw in mismatches:
            print(f"  {rel}: {raw!r} -- no @app.get/post matches")
        print()
        print("Fix: either add the route to acp-dashboard/app.py, fix the probe path,")
        print("or (if the path belongs to another service) add it to ALLOWLIST in this script.")
        return 1

    print("OK: all probe paths match registered routes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
