"""Framework conformance canary — exercises a govern()-wrapped agent end-to-end.

Phase 2G: LangGraph against the existing loan-origination-agents stack.
Each run pokes the target agent with deterministic traffic, reads the
dashboard back, and asserts the expected audit/control volume appears.
Results persist to the canary_runs table via the dashboard API.

Usage:
    python scripts/run_canary.py \
        --framework langgraph \
        --agent-id agent_lending_loan_processing_disbursement_3aacaf

Exits 0 on pass, 1 on fail. Designed for cron + CI.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from urllib import error as urlerror
from urllib import request as urlrequest


DASHBOARD_URL = os.environ.get("ACP_DASHBOARD_URL", "http://acp-google:3000")
ACP_API_KEY = os.environ.get("ACP_API_KEY", "sk-sbi-acp-2026")
LOAN_TARGET_URL = os.environ.get(
    "LOAN_TARGET_URL", "http://loan-origination-agents-app-1:8000"
)


# Per-framework expectations. Each entry declares which sub-agents + controls
# SHOULD fire during a canary run. Add a new entry when a framework-specific
# canary is added in Phase 3N.
FRAMEWORK_EXPECTATIONS = {
    "langgraph": {
        "min_audit_rows": 1,
        "required_sub_agents": ["intake_collect_info"],
        # Control names match the SDK's class names as reported by
        # /api/agents/{id}/runtime-monitor — not the Q1/Q4 short IDs we
        # use in probes. Match against `in` for tolerance to renames.
        "required_controls": [
            "_LoopGuardControl",
            "_TracingControl",
            "_OutputScanControl",
            "_SLAControl",
        ],
        "poke_fn": "poke_loan_agent",
    },
}


def _http_json(method: str, url: str, body: dict | None = None, headers: dict | None = None, timeout: float = 30.0):
    h = {"content-type": "application/json"}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    req = urlrequest.Request(url, data=data, headers=h, method=method)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, json.loads(raw) if raw else {}
    except urlerror.HTTPError as e:
        return e.code, {"error": e.read().decode(errors="replace")}
    except Exception as e:
        return 0, {"error": str(e)}


def poke_loan_agent(agent_id: str) -> dict:
    """Drive one chat turn through the loan agent. Returns telemetry for the log."""
    token_status, token_resp = _http_json(
        "POST",
        f"{LOAN_TARGET_URL}/api/v1/auth/token",
        {"google_id": "canary", "email": "canary@acpgovernance.com", "name": "Canary"},
    )
    if token_status != 200 or "access_token" not in token_resp:
        return {"ok": False, "stage": "auth", "status": token_status, "resp": token_resp}

    token = token_resp["access_token"]

    # A chat turn on the loan agent triggers the LangGraph supervisor which
    # fans out to intake_collect_info first — that's the sub-agent the canary
    # asserts on. We don't wait for the whole workflow (it pauses on an
    # interrupt); we just need the first audit rows to land.
    # Loan-app /chat/stream accepts `{message: str}` (Vercel AI SDK shape).
    # If conversation_id is supplied it must be a valid UUID matching an
    # existing conversation — we omit it so the server creates a fresh one.
    chat_status, chat_resp = _http_json(
        "POST",
        f"{LOAN_TARGET_URL}/api/v1/chat/stream",
        {"message": "Canary: apply for a small home renovation loan."},
        headers={"authorization": f"Bearer {token}"},
        timeout=30.0,
    )
    # Stream endpoint likely returns immediately (SSE body); we just need it
    # to have been accepted. Any 2xx is fine; the audit rows are what matter.
    return {
        "ok": chat_status < 500,
        "stage": "chat",
        "status": chat_status,
        "resp_keys": list(chat_resp.keys()) if isinstance(chat_resp, dict) else [],
    }


def read_back(agent_id: str) -> dict:
    """Fetch coverage + audit summary from the dashboard."""
    h = {"X-API-Key": ACP_API_KEY}
    _, cov = _http_json(
        "GET", f"{DASHBOARD_URL}/api/agents/{agent_id}/sub-agent-coverage?hours=1", headers=h
    )
    _, mon = _http_json(
        "GET", f"{DASHBOARD_URL}/api/agents/{agent_id}/runtime-monitor", headers=h
    )
    return {"coverage": cov, "monitor": mon}


def evaluate(framework: str, expectations: dict, poke_result: dict, readback: dict) -> tuple[bool, list[str], dict]:
    """Return (pass, reasons_if_fail, observed_summary)."""
    reasons: list[str] = []
    obs = {
        "audit_total": 0,
        "sub_agents_emitted": [],
        "controls_active": [],
    }

    cov = readback.get("coverage") or {}
    if isinstance(cov, dict):
        coverage_rows = cov.get("coverage") or []
        obs["sub_agents_emitted"] = [c["name"] for c in coverage_rows if not c.get("silent")]
        obs["audit_total"] = sum(c.get("emitted_count", 0) for c in coverage_rows)

    mon = readback.get("monitor") or {}
    if isinstance(mon, dict):
        obs["controls_active"] = [c["control_name"] for c in (mon.get("controls") or []) if c.get("status") == "active"]

    if obs["audit_total"] < expectations["min_audit_rows"]:
        reasons.append(
            f"audit_total={obs['audit_total']} < min_audit_rows={expectations['min_audit_rows']}"
        )

    missing_subs = [
        name for name in expectations["required_sub_agents"]
        if name not in obs["sub_agents_emitted"]
    ]
    if missing_subs:
        reasons.append(f"missing_sub_agents={missing_subs}")

    missing_ctrls = [
        c for c in expectations["required_controls"]
        if not any(c in active for active in obs["controls_active"])
    ]
    if missing_ctrls:
        reasons.append(f"missing_controls={missing_ctrls}")

    if not poke_result.get("ok"):
        reasons.append(f"poke_failed_stage={poke_result.get('stage')} status={poke_result.get('status')}")

    return (len(reasons) == 0, reasons, obs)


def persist(framework: str, agent_id: str, status: str, expected: dict, observed: dict, error: str) -> str | None:
    """POST the canary run result to the dashboard so it persists in canary_runs."""
    code, resp = _http_json(
        "POST",
        f"{DASHBOARD_URL}/api/canaries/runs",
        {
            "framework": framework,
            "agent_id": agent_id,
            "status": status,
            "expected_events": expected,
            "observed_events": observed,
            "error_text": error,
        },
        headers={"X-API-Key": ACP_API_KEY},
    )
    if code != 200:
        print(f"[canary] persist failed: {code} {resp}", file=sys.stderr)
        return None
    return resp.get("run_id")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--framework", required=True)
    ap.add_argument("--agent-id", required=True)
    args = ap.parse_args()

    if args.framework not in FRAMEWORK_EXPECTATIONS:
        print(f"[canary] unknown framework {args.framework}", file=sys.stderr)
        return 1

    exp = FRAMEWORK_EXPECTATIONS[args.framework]
    started = datetime.now(timezone.utc)

    print(f"[canary] {args.framework} poke start at {started.isoformat()}")
    poke_fn_name = exp["poke_fn"]
    poke_result = globals()[poke_fn_name](args.agent_id)
    print(f"[canary] poke={json.dumps(poke_result)}")

    # Give audit rows + heartbeat-pushed control status time to land.
    # Heartbeat cadence is 10 s; 20 s covers the typical window.
    time.sleep(20)

    readback = read_back(args.agent_id)
    ok, reasons, observed = evaluate(args.framework, exp, poke_result, readback)

    status = "pass" if ok else "fail"
    error_text = "; ".join(reasons) if reasons else ""

    run_id = persist(
        framework=args.framework,
        agent_id=args.agent_id,
        status=status,
        expected=exp,
        observed=observed,
        error=error_text,
    )

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    print(f"[canary] result={status} duration={duration:.1f}s run_id={run_id} reasons={reasons}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
