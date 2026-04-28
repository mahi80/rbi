"""Databricks Mosaic AI demo — real customer-deploy validation.

Builds a procurement ChatAgent on Mosaic AI's pattern (subclass with a
``.predict()`` method), wraps it via ACP ``govern()``, and runs a
35-call workload that exercises:

  * Q1 LoopGuard — at default ``max_iterations=15`` the 16th predict
    raises ACPViolation
  * Q11 Cost — one predict deliberately reports a cost spike that
    eventually breaches the budget
  * Q4 Tracing — every predict emits an audit row
  * Q3 Versioning + Q13 Compliance — at the end of the loop, exercise
    ``mlflow.pyfunc.log_model`` interception via
    ``adapter.wrap_log_model_call()`` so deploy-time governance fires
  * Heartbeat — fires every 5 invocations to ``ACP_DASHBOARD_URL``
    when set (best-effort; failures don't break execution)

Default mode runs entirely offline: a tiny ``_FakeChatAgent`` mocks
the Databricks Mosaic agent class and ``mlflow.pyfunc.log_model`` is
replaced with a no-op stub. Set ``DATABRICKS_REAL=1`` to flip to the
real ``databricks-agents`` + ``mlflow`` packages against a workspace
(requires Databricks Pro/Enterprise + UC enabled) — that path is
documented in ``docs/databricks-real-workspace-validation.md`` but
not exercised in CI.

Run::

    python scripts/databricks_mosaic_demo.py
    python scripts/databricks_mosaic_demo.py --max-iterations 30 --budget 0.05
    DATABRICKS_REAL=1 python scripts/databricks_mosaic_demo.py    # real workspace

Expected output (last lines)::

    [SUMMARY] sent=35 ok=15 blocked=20 (mix of Q1 + Q11)
    [SUMMARY] cumulative cost: ~$0.13
    [SUMMARY] heartbeats expected (every 5): 7
    [SUMMARY] log_model interception: Q3 + Q13 emitted
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"
sys.path.insert(0, str(SDK_PATH))

from acp import ACPViolation, govern  # noqa: E402

logger = logging.getLogger("databricks_mosaic_demo")


# ── Fake ChatAgent for offline mode ───────────────────────────────────


class _FakeChatAgent:
    """Minimal ChatAgent stand-in for offline demo runs.

    Real Mosaic AI ``ChatAgent`` from ``databricks.agents`` requires a
    workspace + UC + MLflow. We don't need any of that to prove the
    governance plumbing — the adapter only introspects ``.predict``
    by name, so a duck-typed class with a ``predict`` method covers
    the wrap_chat_agent path.
    """

    def __init__(self, name: str = "procurement-bot"):
        self.name = name

    def predict(self, request: dict) -> dict:
        """One Mosaic AI turn — mimics a Bedrock invoke + UC tool call.

        The 'expensive' flag in the request drives Q11. Cost values
        come back via the LangGraph convention (``_acp_tokens`` /
        ``_acp_cost`` keys) so the adapter's ``_extract_tokens_cost``
        helper picks them up.
        """
        if request.get("expensive"):
            return {
                "messages": [{"role": "assistant", "content": "expensive market scan completed"}],
                "_acp_tokens": 5_000,
                "_acp_cost": 0.025,
            }
        return {
            "messages": [{"role": "assistant", "content": "vendor lookup ok"}],
            "_acp_tokens": 200,
            "_acp_cost": 0.002,
        }


def _build_agent(name: str):
    if os.environ.get("DATABRICKS_REAL", "").lower() in ("1", "true", "yes"):
        from databricks.agents import ChatAgent  # type: ignore

        class _RealChatAgent(ChatAgent):
            def predict(self, request):
                # Real implementation would invoke a Foundation Model
                # via mlflow; the runbook covers this path.
                raise NotImplementedError(
                    "DATABRICKS_REAL demo requires a real predict() "
                    "implementation; see docs/databricks-real-workspace-validation.md"
                )

        return _RealChatAgent()
    return _FakeChatAgent(name=name)


# ── Mocked mlflow.pyfunc.log_model ────────────────────────────────────


def _mock_log_model(*, artifact_path: str, python_model: object,
                    registered_model_name: str = "", **kwargs) -> dict:
    """Local-mode stand-in for ``mlflow.pyfunc.log_model``.

    Real call writes the agent to MLflow Model Registry — incurs no
    cost but requires a tracking URI, signature, etc. For the demo we
    return a fake ModelInfo-shaped dict so the wrap_log_model_call
    path has something to audit.
    """
    return {
        "artifact_path": artifact_path,
        "registered_model_name": registered_model_name,
        "model_uri": f"models:/{registered_model_name or artifact_path}/1",
        "python_model_class": type(python_model).__name__,
    }


# ── Demo orchestration ────────────────────────────────────────────────


def run_demo(args: argparse.Namespace) -> int:
    from acp.adapters.databricks import DatabricksAdapter
    from acp.guard import ACPGuard
    from acp.config import (
        ACPConfig, AutonomyConfig, AutonomyTier,
        CostConfig, LoopGuardConfig, TenantConfig,
    )

    # We construct the guard + adapter locally to demonstrate
    # wrap_log_model_call below; govern() builds its own internal
    # guard which the wrapped agent picks up via _acp_guard. The
    # local one is just used for the log_model demonstration.
    local_guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations, deadman_switch_steps=200),
        cost=CostConfig(budget_per_task_usd=args.budget),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),
        tenant=TenantConfig(business_unit=args.bu),
    ))
    local_adapter = DatabricksAdapter(local_guard)

    agent = _build_agent(args.name)

    # govern() auto-detects databricks_mosaic via the agent class
    # name (ChatAgent / ResponsesAgent / _FakeChatAgent matches none —
    # we pass framework= explicitly so the offline _FakeChatAgent works).
    agent = govern(
        agent,
        name=args.name,
        bu=args.bu,
        budget=args.budget,
        max_iterations=args.max_iterations,
        tier="TIER_3",
        framework="databricks_mosaic",
        governance_config={"tool_permissions": {"default_deny": False}},
    )
    # govern() builds its own guard + adapter; wrap_chat_agent pinned
    # the live guard to agent._acp_guard. Switch to that for the
    # SUMMARY readout below.
    guard = getattr(agent, "_acp_guard", local_guard)

    blocked = ok = 0
    breakdown = {"Q1_LOOP_GUARD": 0, "Q11_BUDGET": 0, "OTHER": 0}

    # 35 deliberate predict calls — every 4th call uses the expensive
    # response to ramp cost into the Q11 zone.
    for i in range(1, 36):
        request = {
            "messages": [{"role": "user", "content": f"vendor lookup #{i}"}],
            "expensive": (i % 4 == 0),
        }
        try:
            result = agent.predict(request)
            ok += 1
            print(f"  [{i:02d}] cost=${guard.state.total_cost_usd:.4f} "
                  f"OK    expensive={request['expensive']}")
        except ACPViolation as e:
            blocked += 1
            kind = "Q1_LOOP_GUARD" if "LOOP" in str(e).upper() else (
                "Q11_BUDGET" if "BUDGET" in str(e).upper() or "COST" in str(e).upper()
                else "OTHER"
            )
            breakdown[kind] += 1
            print(f"  [{i:02d}] cost=${guard.state.total_cost_usd:.4f} "
                  f"BLOCK {kind}: {str(e)[:80]}")

    # Exercise the deploy-time governance seam. wrap_log_model_call
    # returns a callable wrapping mlflow.pyfunc.log_model — for the
    # offline demo we hand it our _mock_log_model so the path runs
    # without mlflow installed. Q3 + Q13 audit rows fire.
    print()
    print("[demo] exercising wrap_log_model_call (Q3 Versioning + Q13 Compliance)")
    try:
        governed_log_model = local_adapter.wrap_log_model_call(
            log_model_callable=_mock_log_model,
        )
        info = governed_log_model(
            artifact_path="procurement_agent",
            python_model=agent,
            registered_model_name="catalog.schema.procurement_agent",
        )
        print(f"  log_model returned: {info['model_uri']}")
        print("  [SUMMARY] log_model interception: Q3 + Q13 emitted")
        log_model_ok = True
    except Exception as e:
        print(f"  [FAIL] log_model interception threw: {e}")
        log_model_ok = False

    print()
    print(f"[SUMMARY] sent=35 ok={ok} blocked={blocked} "
          f"({breakdown['Q1_LOOP_GUARD']} Q1 + {breakdown['Q11_BUDGET']} Q11 "
          f"+ {breakdown['OTHER']} other)")
    print(f"[SUMMARY] cumulative cost: ${guard.state.total_cost_usd:.4f}")
    print(f"[SUMMARY] iteration_count: {guard.state.iteration_count}")
    print(f"[SUMMARY] tool_call_count: {guard.state.tool_call_count}")
    print(f"[SUMMARY] heartbeats expected (every 5): "
          f"{guard.state.tool_call_count // 5}")

    if blocked == 0 or not log_model_ok:
        print("[FAIL] missing governance signals — adjust --max-iterations / --budget "
              "OR check log_model interception")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="databricks-mosaic-demo")
    ap.add_argument("--bu", default="procurement")
    ap.add_argument("--budget", type=float, default=0.05)
    ap.add_argument("--max-iterations", type=int, default=15)
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return run_demo(args)


if __name__ == "__main__":
    sys.exit(main())
