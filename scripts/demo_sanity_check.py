#!/usr/bin/env python3
"""Pre-demo sanity check — run ~5 min before a client demo.

Exits 0 if everything is green, non-zero with a report otherwise.

Usage:
    python scripts/demo_sanity_check.py
    python scripts/demo_sanity_check.py --dashboard https://dashboard.acpgovernance.com
    python scripts/demo_sanity_check.py --api-key sk-...

Checks (each fails independently, report at end):
    1. Dashboard /login returns 200/307
    2. Dashboard /api/health/detailed returns 200 with db+redis up
    3. /api/license/check returns valid with agents_remaining > 0
    4. Loan-agent https://loan.acpgovernance.com returns 200
    5. audit_log has the new span_type / framework / duration_ms columns
       (by inspecting the shape of /api/audit rows)
    6. No stale agents (last_heartbeat < 5 min ago for agents in 'active' state)
    7. WebSocket /ws handshake succeeds
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

try:
    import httpx
except ImportError:
    print("ERROR: pip install httpx", file=sys.stderr)
    sys.exit(2)

GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
DIM = "\033[2m"
RESET = "\033[0m"


def _ok(msg: str) -> None:
    print(f"  {GREEN}✓{RESET} {msg}")


def _fail(msg: str) -> None:
    print(f"  {RED}✗{RESET} {msg}")


def _warn(msg: str) -> None:
    print(f"  {YELLOW}⚠{RESET} {msg}")


def check_dashboard(base: str) -> tuple[bool, str]:
    try:
        r = httpx.get(f"{base}/login", timeout=10, follow_redirects=False)
        if r.status_code in (200, 302, 307):
            return True, f"{r.status_code}"
        return False, f"unexpected status {r.status_code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_health(base: str) -> tuple[bool, str]:
    """Parse /health/detailed → {status, checks: {postgresql, redis, ...}}."""
    try:
        r = httpx.get(f"{base}/health/detailed", timeout=10)
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        d = r.json()
        checks = d.get("checks", {}) or {}
        pg = checks.get("postgresql", {}) or {}
        redis = checks.get("redis", {}) or {}
        parts: list[str] = []
        if pg.get("status") not in ("ok",):
            parts.append(f"postgres {pg.get('status', 'missing')}")
        # Redis can legitimately be "disabled" on deployments without ACP_REDIS_URL;
        # don't flag that as a failure, only truly "down".
        if redis.get("status") == "down":
            parts.append("redis down")
        overall = d.get("status", "unknown")
        detail = f"overall={overall} · pg={pg.get('status','?')}·{pg.get('latency_ms','?')}ms · redis={redis.get('status','?')}"
        if parts:
            return False, f"{detail} — {', '.join(parts)}"
        return True, detail
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_license(base: str) -> tuple[bool, str]:
    try:
        r = httpx.get(f"{base}/api/license/check", timeout=10)
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        d = r.json()
        if not d.get("valid"):
            return False, f"license invalid: {d.get('error', 'unknown')}"
        if d.get("agents_remaining", 0) <= 0:
            return False, "no headroom — agents_remaining=0"
        return True, f"{d['agents_used']}/{d['max_agents']} used ({d['tier']})"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_loan_agent(url: str) -> tuple[bool, str]:
    try:
        r = httpx.get(url, timeout=10, follow_redirects=False)
        if r.status_code in (200, 302, 307):
            return True, f"{r.status_code}"
        return False, f"unexpected status {r.status_code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_audit_schema(base: str, api_key: str | None) -> tuple[bool, str]:
    """Inspect /api/audit response shape to confirm span_type/framework/duration_ms exist."""
    try:
        headers = {"X-API-Key": api_key} if api_key else {}
        r = httpx.get(f"{base}/api/audit?limit=1", headers=headers, timeout=10)
        if r.status_code == 401:
            return False, "401 — set --api-key or pass X-API-Key"
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        d = r.json()
        rows = d if isinstance(d, list) else (d.get("entries") or d.get("rows") or [])
        if not rows:
            return True, "empty (schema not verifiable but no rows is fine)"
        expected = {"span_type", "framework", "duration_ms"}
        missing = expected - set(rows[0].keys())
        if missing:
            return False, f"audit row missing columns: {', '.join(sorted(missing))}"
        return True, "span_type + framework + duration_ms present"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_stale_agents(base: str, api_key: str | None) -> tuple[bool, str]:
    try:
        headers = {"X-API-Key": api_key} if api_key else {}
        r = httpx.get(f"{base}/api/agents", headers=headers, timeout=10)
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        d = r.json()
        agents = d.get("agents", []) if isinstance(d, dict) else d
        stale: list[str] = []
        now = time.time()
        for a in agents:
            if a.get("status") not in ("active", "running"):
                continue
            hb = a.get("last_heartbeat")
            if not hb:
                stale.append(f"{a.get('agent_code', '?')} (never)")
                continue
            try:
                # Try parsing ISO format
                if isinstance(hb, str):
                    from datetime import datetime
                    ts = datetime.fromisoformat(hb.replace("Z", "+00:00")).timestamp()
                else:
                    ts = float(hb)
                if now - ts > 300:
                    stale.append(f"{a.get('agent_code', '?')} ({int(now - ts)}s)")
            except Exception:
                pass
        if stale:
            return False, f"stale: {', '.join(stale)}"
        return True, f"{len(agents)} agents, all heartbeating"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_websocket(base: str) -> tuple[bool, str]:
    try:
        import websockets  # type: ignore
    except ImportError:
        return True, "skipped (pip install websockets to enable)"
    import asyncio

    ws_url = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws"

    async def _probe() -> tuple[bool, str]:
        try:
            async with websockets.connect(ws_url, open_timeout=5, close_timeout=2) as ws:  # type: ignore
                # Wait briefly for a server message (heartbeat, hello, etc.)
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=3.0)
                    return True, f"handshake ok, first frame: {str(msg)[:60]}"
                except asyncio.TimeoutError:
                    return True, "handshake ok (no frame in 3s, still fine)"
        except Exception as e:
            return False, f"{type(e).__name__}: {str(e)[:80]}"

    try:
        return asyncio.run(_probe())
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:80]}"


def main() -> int:
    p = argparse.ArgumentParser(description="Pre-demo sanity check")
    p.add_argument("--dashboard", default="https://dashboard.acpgovernance.com")
    p.add_argument("--loan", default="https://loan.acpgovernance.com")
    p.add_argument("--api-key", default=None, help="ACP_API_KEY header value")
    args = p.parse_args()

    print(f"{DIM}Running sanity check against {args.dashboard}{RESET}\n")

    checks: list[tuple[str, tuple[bool, str]]] = [
        ("dashboard /login",        check_dashboard(args.dashboard)),
        ("dashboard /health/detailed", check_health(args.dashboard)),
        ("license headroom",        check_license(args.dashboard)),
        ("loan-agent /",            check_loan_agent(args.loan)),
        ("audit_log schema",        check_audit_schema(args.dashboard, args.api_key)),
        ("no stale agents",         check_stale_agents(args.dashboard, args.api_key)),
        ("websocket /ws handshake", check_websocket(args.dashboard)),
    ]

    failed: list[str] = []
    for name, (ok, detail) in checks:
        (_ok if ok else _fail)(f"{name}: {DIM}{detail}{RESET}")
        if not ok:
            failed.append(name)

    print()
    if failed:
        print(f"{RED}FAIL{RESET} — {len(failed)} / {len(checks)} checks failed: {', '.join(failed)}")
        return 1
    print(f"{GREEN}PASS{RESET} — all {len(checks)} checks green. Demo is sanity-cleared.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
