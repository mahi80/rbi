#!/usr/bin/env python3
"""check_frontend_api.py — verify frontend API calls hit registered backend routes.

Walks acp-dashboard/frontend/src/ for `api.get/post/put/delete/patch(...)` calls
(axios wrapper from src/api/client.ts) and confirms each path corresponds to
a real route in acp-dashboard/app.py.

Catches the bug class where a backend rename of `/api/agents/{id}/heartbeat`
to `/api/agents/{id}/hb` silently breaks the frontend at runtime — typecheck
won't catch it, vite build won't catch it, only a real user clicking the
button surfaces the 404.

Path matching is segment-aware:
  - Both frontend ${id} and backend {id} normalize to wildcard segments.
  - Number of segments must match.
  - Literal segments must match exactly.
  - Trailing query strings (?...) and fragments (#...) are stripped.

Run locally:
    python scripts/check_frontend_api.py

CI: see .github/workflows/acp-verifier.yml::frontend-api.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "acp-dashboard" / "app.py"
FRONTEND_SRC = REPO / "acp-dashboard" / "frontend" / "src"

API_CALL_RE = re.compile(
    r'\bapi\.(get|post|put|delete|patch)\s*\(\s*([\'"`])([^\'"`]+?)\2'
)

DECORATOR_RE = re.compile(
    r'@(?:app|router)\.(?:get|post|put|delete|patch|api_route|head|options|websocket)'
    r'\(\s*["\']([^"\']+)["\']'
)

# Frontend paths whose backend route is intentionally unimplemented on `main`.
# Express these in route-template form (FastAPI {id} style) — they're matched
# segment-aware against frontend calls, the same way as registered routes.
# Add an entry here with a one-line reason if a frontend hits an external
# API or a route served by an unmerged branch.
ALLOWLIST_ROUTES: set[str] = {
    # acp-evolve module — implementation lives on feat/evolution-ui branch
    # and isn't merged to main. UI hooks are dormant on main; calling them
    # 404s. Tracked but not blocking.
    "/api/evolution/runs",
    "/api/evolution/runs/{id}",
    "/api/evolution/run/{id}",
    "/api/evolution/promote/{id}",
    # Legacy SSR endpoint replaced by /api/audit (JSON). useAudit.ts still
    # references it but discards the result — useAuditJSON is the live path.
    # TODO: delete the dead-code call in useAudit.ts.
    "/partials/audit",
    # useControlDetail hook is declared in useControls.ts:13 but never
    # imported anywhere. Backend has /api/controls (list) but no per-id
    # GET. TODO: either delete the dead hook or implement the route.
    "/api/controls/{id}",
}


def extract_routes() -> set[str]:
    text = BACKEND.read_text(encoding="utf-8", errors="ignore")
    return {m.group(1) for m in DECORATOR_RE.finditer(text)}


def normalize_segments(path: str) -> tuple[str | None, ...]:
    """Convert a path to a tuple of segments where None marks a wildcard.

    Handles both frontend interpolation `${id}` and FastAPI templates `{id}`.
    Strips query strings and fragments.

    >>> normalize_segments("/api/agents/${id}/heartbeat")
    (None, 'api', 'agents', None, 'heartbeat')
    """
    p = path.split("?", 1)[0].split("#", 1)[0]
    if not p.startswith("/"):
        return ()
    parts = p.split("/")
    return tuple(
        None if ("${" in s or "{" in s or "}" in s) else s
        for s in parts
    )


def segments_match(asserted: tuple, route: tuple) -> bool:
    if len(asserted) != len(route):
        return False
    for a, r in zip(asserted, route):
        if a is None or r is None:
            continue
        if a != r:
            return False
    return True


def matches_any_route(asserted: str, routes: set[str]) -> bool:
    a_seg = normalize_segments(asserted)
    if not a_seg:
        return False
    return any(segments_match(a_seg, normalize_segments(r)) for r in routes)


def scan_frontend() -> list[tuple[Path, str, str]]:
    out: list[tuple[Path, str, str]] = []
    for ext in ("*.ts", "*.tsx"):
        for f in FRONTEND_SRC.rglob(ext):
            if not f.is_file():
                continue
            if "node_modules" in f.parts or "dist" in f.parts:
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            for m in API_CALL_RE.finditer(text):
                method, _, path = m.group(1), m.group(2), m.group(3)
                if not path.startswith("/"):
                    continue
                out.append((f, method, path))
    return out


def main() -> int:
    if not BACKEND.exists():
        print(f"FATAL: {BACKEND} not found", file=sys.stderr)
        return 2
    if not FRONTEND_SRC.exists():
        print(f"FATAL: {FRONTEND_SRC} not found", file=sys.stderr)
        return 2

    routes = extract_routes()
    if not routes:
        print("FATAL: zero routes extracted from acp-dashboard/app.py", file=sys.stderr)
        return 2
    print(f"Backend routes registered: {len(routes)}")

    calls = scan_frontend()
    print(f"Frontend api.* calls found: {len(calls)}")

    accepted = routes | ALLOWLIST_ROUTES
    mismatches: list[tuple[str, str, str]] = []
    for f, method, path in calls:
        if matches_any_route(path, accepted):
            continue
        mismatches.append((f.relative_to(REPO).as_posix(), method, path))

    if mismatches:
        print()
        print(f"FAIL: {len(mismatches)} frontend calls hit paths that don't match any backend route:")
        for rel, method, path in mismatches:
            print(f"  {rel}: api.{method}({path!r})")
        print()
        print("Fix options:")
        print("  - Add the route to acp-dashboard/app.py")
        print("  - Fix the typo in the frontend hook")
        print("  - Add to ALLOWLIST in this script (with reason) if it's an external API")
        return 1

    print(f"OK: all {len(calls)} frontend calls match registered routes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
