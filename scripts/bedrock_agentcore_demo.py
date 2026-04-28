"""AWS Bedrock AgentCore demo — real customer-deploy validation.

Builds a procurement agent on the BedrockAgentCoreApp pattern with
@app.entrypoint, wraps it via ACP ``govern()``, and runs a 35-call
workload that exercises:

  * Q1 LoopGuard — at default ``max_iterations=15`` the 16th invoke
    raises ACPViolation
  * Q11 Cost — one entrypoint call deliberately reports a cost spike
    that eventually breaches the budget
  * Q4 Tracing — every invoke emits an audit row
  * Heartbeat — fires every 5 invocations to ``ACP_DASHBOARD_URL``
    when set (best-effort; failures don't break execution)

Default mode runs entirely offline: a tiny ``_FakeAgentCoreApp`` mocks
the SDK's app object and ``boto3.client("bedrock-runtime").invoke_model``
returns canned responses. Set ``BEDROCK_REAL=1`` to flip to real
``agentcore launch`` mode (requires AWS credentials + the bedrock-
agentcore SDK installed) — that path is documented but not exercised
in CI.

Run::

    python scripts/bedrock_agentcore_demo.py
    python scripts/bedrock_agentcore_demo.py --max-iterations 30 --budget 0.05
    BEDROCK_REAL=1 python scripts/bedrock_agentcore_demo.py    # real AgentCore

Expected output (last lines)::

    [SUMMARY] sent=35 ok=18+ blocked=17- (mix of Q1 + Q11)
    [SUMMARY] cumulative cost: ~$0.19
    [SUMMARY] heartbeats fired: 3-7 (depends on max_iter)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"
sys.path.insert(0, str(SDK_PATH))

from acp import ACPViolation, govern  # noqa: E402

logger = logging.getLogger("bedrock_agentcore_demo")


# ── Fake AgentCoreApp for offline mode ────────────────────────────────


class _FakeAgentCoreApp:
    """Minimal BedrockAgentCoreApp stand-in for offline demo runs.

    The wrap_agentcore_app() adapter looks for ``_entrypoint`` and/or
    ``handlers`` to find the registered function. This stub exposes
    both attributes the SDK uses, so the wrap path works without the
    real ``bedrock-agentcore`` package installed.
    """

    def __init__(self) -> None:
        self._entrypoint = None
        self.handlers: dict[str, Any] = {}

    def entrypoint(self, fn):  # decorator
        self._entrypoint = fn
        self.handlers[getattr(fn, "__name__", "default")] = fn
        return fn

    def invoke(self, event: dict) -> dict:
        """Local-mode equivalent of `app.run()` — call the entrypoint
        once with the supplied event. Real AgentCore runtime calls the
        entrypoint via the ECS-hosted server; we just call it directly."""
        if self._entrypoint is None:
            raise RuntimeError("no entrypoint registered")
        return self._entrypoint(event)


def _build_app():
    if os.environ.get("BEDROCK_REAL", "").lower() in ("1", "true", "yes"):
        from bedrock_agentcore.runtime import BedrockAgentCoreApp  # type: ignore
        return BedrockAgentCoreApp()
    return _FakeAgentCoreApp()


# ── Mocked Bedrock invoke_model ───────────────────────────────────────


def _bedrock_invoke_mock(*, model_id: str, prompt: str, expensive: bool = False) -> dict:
    """Return a fixed shape that mimics ``boto3 bedrock-runtime invoke_model``.

    The real call goes to AWS and incurs charges. For the demo we
    just stamp deterministic token + cost values and let the
    governance pipeline compute Q11 from them.
    """
    if expensive:
        return {
            "model_id": model_id,
            "completion": "mocked expensive response",
            "_acp_tokens": 5_000,
            "_acp_cost": 0.025,
        }
    return {
        "model_id": model_id,
        "completion": "mocked cheap response",
        "_acp_tokens": 200,
        "_acp_cost": 0.002,
    }


# ── Demo orchestration ────────────────────────────────────────────────


def run_demo(args: argparse.Namespace) -> int:
    from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter
    from acp.guard import ACPGuard
    from acp.config import (
        ACPConfig, AutonomyConfig, AutonomyTier,
        CostConfig, LoopGuardConfig, TenantConfig,
    )

    guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations, deadman_switch_steps=200),
        cost=CostConfig(budget_per_task_usd=args.budget),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
        tenant=TenantConfig(business_unit=args.bu),
    ))
    adapter = BedrockAgentCoreAdapter(guard)

    app = _build_app()

    @app.entrypoint
    def procurement_handler(event: dict) -> dict:
        """One AgentCore turn — invokes Bedrock once with the operator's
        request. The 'expensive' flag in the event drives Q11."""
        result = _bedrock_invoke_mock(
            model_id="anthropic.claude-3-haiku-20240307-v1:0",
            prompt=event.get("query", ""),
            expensive=bool(event.get("expensive", False)),
        )
        return result

    # govern() auto-detects bedrock_agentcore via the FakeAgentCoreApp
    # class name (or BedrockAgentCoreApp in --cloud mode). Equivalent
    # explicit form: govern(app, framework="bedrock_agentcore", ...).
    app = govern(
        app,
        name=args.name,
        bu=args.bu,
        budget=args.budget,
        max_iterations=args.max_iterations,
        tier="TIER_3",
        framework="bedrock_agentcore",  # explicit so Fake is recognized
        governance_config={"tool_permissions": {"default_deny": False}},
    )
    # govern() builds its own guard + adapter; the local ones above
    # were just for the @adapter.guarded_tool decorator path. Switch
    # to the live guard for the SUMMARY readout below.
    guard = getattr(app, "_acp_guard", guard)

    blocked = ok = 0
    breakdown = {"Q1_LOOP_GUARD": 0, "Q11_BUDGET": 0, "OTHER": 0}

    # 35 deliberate invocations — every 4th call uses the expensive
    # mock to ramp cost into the Q11 zone.
    for i in range(1, 36):
        event = {
            "query": f"vendor lookup #{i}",
            "expensive": (i % 4 == 0),  # 25% of calls are pricey
        }
        try:
            result = app.invoke(event)
            ok += 1
            print(f"  [{i:02d}] cost=${guard.state.total_cost_usd:.4f} "
                  f"OK    expensive={event['expensive']}")
        except ACPViolation as e:
            blocked += 1
            kind = "Q1_LOOP_GUARD" if "LOOP" in str(e).upper() else (
                "Q11_BUDGET" if "BUDGET" in str(e).upper() or "COST" in str(e).upper()
                else "OTHER"
            )
            breakdown[kind] += 1
            print(f"  [{i:02d}] cost=${guard.state.total_cost_usd:.4f} "
                  f"BLOCK {kind}: {str(e)[:80]}")

    print()
    print(f"[SUMMARY] sent=35 ok={ok} blocked={blocked} "
          f"({breakdown['Q1_LOOP_GUARD']} Q1 + {breakdown['Q11_BUDGET']} Q11 "
          f"+ {breakdown['OTHER']} other)")
    print(f"[SUMMARY] cumulative cost: ${guard.state.total_cost_usd:.4f}")
    print(f"[SUMMARY] iteration_count: {guard.state.iteration_count}")
    print(f"[SUMMARY] tool_call_count: {guard.state.tool_call_count}")
    print(f"[SUMMARY] heartbeats expected (every {5}): "
          f"{guard.state.tool_call_count // 5}")

    if blocked == 0:
        print("[FAIL] no governance signals fired — adjust --max-iterations / --budget")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="bedrock-agentcore-demo")
    ap.add_argument("--bu", default="procurement")
    ap.add_argument("--budget", type=float, default=0.05)
    ap.add_argument("--max-iterations", type=int, default=15)
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run_demo(args)


if __name__ == "__main__":
    sys.exit(main())
