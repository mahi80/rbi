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
import logging
import os
import sys
import time
from datetime import datetime, timezone
from urllib import error as urlerror
from urllib import request as urlrequest


# Use the acp.dashboard logger so canary ticks fired by APScheduler inside
# the acp-google container surface in `docker logs acp-google` via uvicorn's
# stdout capture, alongside all other dashboard logs. CLI invocations still
# see output because logging defaults to stderr.
logger = logging.getLogger("acp.canary")
if not logger.handlers and __name__ == "__main__":
    # When run as a CLI (not imported by app.py), wire a basic handler so
    # output still reaches the terminal.
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [canary] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)


DASHBOARD_URL = os.environ.get("ACP_DASHBOARD_URL", "http://acp-google:3000")
ACP_API_KEY = os.environ.get("ACP_API_KEY", "")

# Safety: refuse to run with the legacy demo API key. Customers must set their
# own ACP_API_KEY per the on-prem deploy guide. Called by both the CLI path
# and the APScheduler entry point.
_LEGACY_DEMO_KEY = "sk-sbi-acp-2026"


def _require_api_key() -> None:
    if not ACP_API_KEY or ACP_API_KEY == _LEGACY_DEMO_KEY:
        raise SystemExit(
            f"[canary] ACP_API_KEY is unset or equals the demo placeholder "
            f"{_LEGACY_DEMO_KEY!r}. Set ACP_API_KEY in the acp-google env-file "
            "before enabling the canary scheduler."
        )


# Per-framework expectations. Each entry declares which sub-agents + controls
# SHOULD fire during a canary run + how to poke the target.
#
# Two modes of poke_fn:
#   - "poke_loan_agent" — LangGraph special-case; drives the loan-app.
#   - "poke_registered_target" — generic; reads `{FRAMEWORK}_CANARY_TARGET_URL`
#     env var + posts a deterministic payload. When the env var is unset the
#     canary records status=skip (not a failure) so the Conformance page shows
#     "not yet registered" rather than a red card.
#
# Controls are matched by substring against the SDK's class names reported in
# /api/agents/{id}/runtime-monitor. Every govern()-wrapped agent emits
# `_LoopGuardControl` and `_TracingControl` at minimum.
_COMMON_CONTROLS = ["_LoopGuardControl", "_TracingControl"]

FRAMEWORK_EXPECTATIONS = {
    "langgraph": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS + ["_OutputScanControl", "_SLAControl"],
        "poke_fn": "poke_agent",
        "target_payload": {"message": "Canary: deterministic probe for LangGraph govern() wrap."},
    },
    "crewai": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "CREWAI_CANARY_TARGET_URL",
        "target_payload": {"task": "Canary deterministic probe for CrewAI govern() wrap."},
    },
    "openai": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "OPENAI_CANARY_TARGET_URL",
        "target_payload": {"input": "Canary deterministic probe for OpenAI Agents SDK govern() wrap."},
    },
    "mcp": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "MCP_CANARY_TARGET_URL",
        "target_payload": {"method": "tools/list", "id": "canary"},
    },
    "a2a": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "A2A_CANARY_TARGET_URL",
        "target_payload": {"message": {"parts": [{"text": "canary ping"}]}, "sessionId": "canary"},
    },
    "azure": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "AZURE_CANARY_TARGET_URL",
        "target_payload": {"thread_id": "canary", "message": "Canary for Azure AI Agent govern() wrap."},
    },
    "bedrock": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "BEDROCK_CANARY_TARGET_URL",
        "target_payload": {"sessionId": "canary", "inputText": "Canary for Bedrock AgentCore govern() wrap."},
    },
    "databricks": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "DATABRICKS_CANARY_TARGET_URL",
        "target_payload": {"input": "Canary for Databricks Mosaic govern() wrap."},
    },
    "copilot": {
        "min_audit_rows": 1,
        "required_sub_agents": [],
        "required_controls": _COMMON_CONTROLS,
        "poke_fn": "poke_registered_target",
        "target_env": "COPILOT_CANARY_TARGET_URL",
        "target_payload": {"message": "Canary for Copilot Studio govern() wrap."},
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


def poke_agent(endpoint: str, framework: str, expectations: dict) -> dict:
    """Generic poke used by auto-discovery for every registered agent.

    Posts the framework's declared `target_payload` to the agent's registered
    `endpoint`. No framework-specific auth flow — customer agents are expected
    to expose a govern()-wrapped HTTP endpoint that accepts a JSON body with
    the per-framework payload shape. Return shape mirrors `poke_registered_target`
    so the evaluator path stays unchanged.
    """
    if not endpoint:
        return {
            "ok": True,
            "stage": "no_endpoint",
            "status": 0,
            "hint": "Agent has canary_enabled=true but no endpoint column set.",
        }
    payload = expectations.get("target_payload", {"message": "canary"})
    status, resp = _http_json("POST", endpoint, payload, timeout=30.0)
    return {
        "ok": 200 <= status < 500,
        "stage": "chat",
        "status": status,
        "framework": framework,
        "resp_keys": list(resp.keys()) if isinstance(resp, dict) else [],
    }


def poke_registered_target(agent_id: str, framework: str, expectations: dict) -> dict:
    """Generic poke for Phase 3N frameworks — reads target URL from env.

    When the env var for a framework is unset we emit a `not_registered`
    stage so the orchestrator records status=skip rather than fail. As soon
    as the operator sets e.g. CREWAI_CANARY_TARGET_URL the same canary
    becomes live without code changes.
    """
    target_env = expectations.get("target_env", "")
    target_url = os.environ.get(target_env, "") if target_env else ""
    if not target_url:
        return {
            "ok": True,  # skip is not a poke failure
            "stage": "not_registered",
            "status": 0,
            "target_env": target_env,
            "hint": f"Set {target_env} to enable this canary.",
        }
    payload = expectations.get("target_payload", {"message": "canary"})
    status, resp = _http_json("POST", target_url, payload, timeout=30.0)
    return {
        "ok": 200 <= status < 500,
        "stage": "chat",
        "status": status,
        "resp_keys": list(resp.keys()) if isinstance(resp, dict) else [],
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
        logger.warning(f"persist failed: {code} {resp}")
        return None
    return resp.get("run_id")


def _normalize_framework(fw: str) -> str:
    """Normalize agent.framework values (LangGraph, langgraph, LangGraphSupervisor)
    to the lowercase short names used as FRAMEWORK_EXPECTATIONS keys."""
    if not fw:
        return ""
    fw_lower = fw.lower().strip()
    # Collapse common variants
    if fw_lower.startswith("langgraph"):
        return "langgraph"
    if fw_lower.startswith("crewai"):
        return "crewai"
    if "openai" in fw_lower:
        return "openai"
    if fw_lower.startswith("mcp"):
        return "mcp"
    if fw_lower.startswith("a2a"):
        return "a2a"
    if "azure" in fw_lower:
        return "azure"
    if "bedrock" in fw_lower:
        return "bedrock"
    if "databricks" in fw_lower or "mosaic" in fw_lower:
        return "databricks"
    if "copilot" in fw_lower:
        return "copilot"
    return fw_lower


def discover_and_run() -> int:
    """Auto-discover one agent per framework and canary it.

    Rotation: picks the agent with the oldest `last_canary_at` per framework
    (NULLs first). This keeps canary traffic O(frameworks), not O(agents),
    regardless of fleet size.

    Called by the in-container APScheduler every ACP_CANARY_INTERVAL_HOURS.
    Returns 0 if no run failed, non-zero if at least one framework failed.
    """
    _require_api_key()

    # Import lazily so this module stays CLI-runnable without the whole
    # dashboard stack loaded.
    from datetime import datetime as _dt
    try:
        from db import AgentModel, PersistentAgentStore  # type: ignore
    except ImportError:
        # When invoked from within the acp-google container at /app, db.py is
        # importable; from the host CLI it may not be.
        logger.error("db.py not importable — discover_and_run requires container runtime")
        return 2

    store = PersistentAgentStore()
    any_failed = False
    tick_summary: list[tuple[str, str, str]] = []  # (framework, agent_id, status)

    with store._Session() as s:
        candidates = s.query(AgentModel).filter(
            AgentModel.canary_enabled.is_(True),
            AgentModel.is_test_agent.is_(False),
            AgentModel.endpoint != "",
        ).all()

        by_framework: dict[str, list] = {}
        for a in candidates:
            fw = _normalize_framework(a.framework or "")
            if not fw:
                continue
            by_framework.setdefault(fw, []).append(a)

        for fw, agents in by_framework.items():
            # Oldest last_canary_at first (NULL = never canaried, highest priority)
            agents.sort(key=lambda a: (a.last_canary_at is not None, a.last_canary_at or _dt.min))
            picked = agents[0]

            if fw not in FRAMEWORK_EXPECTATIONS:
                run_id = persist(
                    framework=fw,
                    agent_id=picked.id,
                    status="skip",
                    expected={},
                    observed={"sub_agents_emitted": [], "controls_active": [], "audit_total": 0},
                    error=f"no_expectations_for_framework:{fw}",
                )
                tick_summary.append((fw, picked.id, "skip:no_expectations"))
                continue

            exp = FRAMEWORK_EXPECTATIONS[fw]
            logger.info(f"{fw} → {picked.id} (endpoint={picked.endpoint})")
            poke_fn_name = exp["poke_fn"]
            if poke_fn_name == "poke_agent":
                poke_result = poke_agent(picked.endpoint or "", fw, exp)
            elif poke_fn_name == "poke_registered_target":
                poke_result = poke_registered_target(picked.id, fw, exp)
            else:
                # Unknown poke fn — graceful skip
                poke_result = {"ok": False, "stage": "unknown_poke_fn", "status": 0}

            if poke_result.get("stage") in ("no_endpoint", "not_registered", "unknown_poke_fn"):
                persist(
                    framework=fw,
                    agent_id=picked.id,
                    status="skip",
                    expected=exp,
                    observed={"sub_agents_emitted": [], "controls_active": [], "audit_total": 0},
                    error=f"{poke_result.get('stage')}: {poke_result.get('hint', '')}",
                )
                tick_summary.append((fw, picked.id, f"skip:{poke_result.get('stage')}"))
            else:
                time.sleep(20)
                readback = read_back(picked.id)
                ok, reasons, observed = evaluate(fw, exp, poke_result, readback)
                status = "pass" if ok else "fail"
                error_text = "; ".join(reasons) if reasons else ""
                persist(
                    framework=fw,
                    agent_id=picked.id,
                    status=status,
                    expected=exp,
                    observed=observed,
                    error=error_text,
                )
                tick_summary.append((fw, picked.id, status))
                if not ok:
                    any_failed = True

            picked.last_canary_at = _dt.utcnow()
            s.commit()

    logger.info(f"tick summary: {tick_summary}")
    return 0 if not any_failed else 1


def _run_one(framework: str, agent_id: str) -> int:
    if framework not in FRAMEWORK_EXPECTATIONS:
        logger.error(f"unknown framework {framework}")
        return 1

    exp = FRAMEWORK_EXPECTATIONS[framework]
    started = datetime.now(timezone.utc)
    logger.info(f"{framework} poke start at {started.isoformat()}")

    poke_fn_name = exp["poke_fn"]
    # CLI path: pokes take the agent_id directly or an endpoint. For poke_agent
    # we need the endpoint, which the CLI doesn't have; fall back to the env
    # var shape (poke_registered_target) when a target_env is declared.
    if poke_fn_name == "poke_agent":
        # CLI mode — agent_id only; use env-registered target if present
        target_env = exp.get("target_env", f"{framework.upper()}_CANARY_TARGET_URL")
        endpoint = os.environ.get(target_env, "")
        poke_result = poke_agent(endpoint, framework, exp)
    elif poke_fn_name == "poke_registered_target":
        poke_result = poke_registered_target(agent_id, framework, exp)
    else:
        poke_result = {"ok": False, "stage": "unknown_poke_fn", "status": 0}
    logger.info(f"poke={json.dumps(poke_result)}")

    # Short-circuit: unregistered/no-endpoint target → skip without evaluating audit state.
    if poke_result.get("stage") in ("not_registered", "no_endpoint", "unknown_poke_fn"):
        run_id = persist(
            framework=framework,
            agent_id=agent_id,
            status="skip",
            expected=exp,
            observed={"sub_agents_emitted": [], "controls_active": [], "audit_total": 0},
            error=f"not_registered: {poke_result.get('hint', '')}",
        )
        duration = (datetime.now(timezone.utc) - started).total_seconds()
        logger.info(f"result=skip duration={duration:.1f}s run_id={run_id}")
        return 0

    # Give audit rows + heartbeat-pushed control status time to land.
    time.sleep(20)

    readback = read_back(agent_id)
    ok, reasons, observed = evaluate(framework, exp, poke_result, readback)

    status = "pass" if ok else "fail"
    error_text = "; ".join(reasons) if reasons else ""

    run_id = persist(
        framework=framework,
        agent_id=agent_id,
        status=status,
        expected=exp,
        observed=observed,
        error=error_text,
    )

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    logger.info(f"result={status} duration={duration:.1f}s run_id={run_id} reasons={reasons}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--framework", help="Specific framework (omit with --all-frameworks).")
    ap.add_argument("--agent-id", required=True, help="Target agent id. For unregistered Phase 3N frameworks use a placeholder like 'canary-<framework>'.")
    ap.add_argument("--all-frameworks", action="store_true", help="Run every framework in the expectations table; skip those without a registered target.")
    args = ap.parse_args()

    if args.all_frameworks:
        any_failed = False
        for fw in FRAMEWORK_EXPECTATIONS:
            rc = _run_one(fw, args.agent_id)
            if rc != 0:
                any_failed = True
        return 0 if not any_failed else 1

    if not args.framework:
        logger.error("--framework required unless --all-frameworks is set")
        return 2
    return _run_one(args.framework, args.agent_id)


if __name__ == "__main__":
    sys.exit(main())
