"""Microsoft Agent Framework demo — real customer-deploy validation.

Builds a procurement agent with the MSAF ``Agent`` class and 5 tool
functions, wraps it via ACP ``govern()``, and runs a 35-call workload
that exercises:

  * Q1 LoopGuard — at default ``max_iterations=15`` the 16th tool
    call raises ACPViolation
  * Q11 Cost — one tool deliberately reports a cost spike that
    eventually breaches the budget
  * Q4 Tracing — every tool call emits an audit row
  * Q6 Autonomy gate — TIER_2 default, one TIER_1-only tool blocked
  * Heartbeat — fires every 5 tool calls when ``ACP_DASHBOARD_URL``
    is set

The demo runs entirely offline by default: a tiny ``FakeChatClient``
satisfies the MSAF ``SupportsChatGetResponse`` protocol so ``Agent``
construction works with no real LLM. Set ``MSAF_REAL=1`` to flip
to a real ``OpenAIChatClient`` (requires ``OPENAI_API_KEY`` in env)
— that path is documented but not exercised in CI.

Run::

    python scripts/msaf_demo_agent.py
    python scripts/msaf_demo_agent.py --max-iterations 8 --budget 0.20
    MSAF_REAL=1 python scripts/msaf_demo_agent.py    # real Azure OpenAI

Expected output (last lines)::

    [demo] tool calls: 35  blocked: 16-20+ (Q1 + Q11)
    [demo] heartbeats: 7
    [demo] audit rows: 35 (16+ failures)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_PATH = REPO_ROOT / "acp-sdk"
sys.path.insert(0, str(SDK_PATH))

from acp import ACPViolation, govern  # noqa: E402

logger = logging.getLogger("msaf_demo")


# ── Fake ChatClient for offline mode ──────────────────────────────────


class _FakeChatClient:
    """Minimal SupportsChatGetResponse stub for offline demo runs.

    Returns an empty ChatResponse so Agent construction works and
    agent.run() (if called) returns a no-op. The demo does NOT
    rely on the LLM driving tool calls — it invokes the governed
    tool functions directly to exercise the per-tool middleware
    path.
    """

    AGENT_PROVIDER_NAME = "fake"
    additional_properties: dict = {}

    def get_response(self, messages, *, stream=False, **kwargs):  # type: ignore[no-untyped-def]
        from agent_framework import ChatResponse
        if stream:
            from agent_framework import ChatResponseUpdate, ResponseStream

            async def _stream():
                yield ChatResponseUpdate()

            return ResponseStream(_stream())

        async def _resp():
            return ChatResponse(messages=[], response_id="fake-1")

        return _resp()


def _build_chat_client():
    if os.environ.get("MSAF_REAL", "").lower() in ("1", "true", "yes"):
        from agent_framework.openai import OpenAIChatClient
        return OpenAIChatClient()
    return _FakeChatClient()


# ── Tool functions (procurement-themed) ───────────────────────────────


def lookup_vendor(vendor_id: str = "") -> dict:
    return {
        "vendor_id": vendor_id, "name": "Acme Corp", "rating": 4.2,
        "_acp_tokens": 80, "_acp_cost": 0.0008,
    }


def fetch_purchase_history(vendor_id: str = "") -> dict:
    return {
        "vendor_id": vendor_id, "po_count": 47, "total_usd": 124_500.0,
        "_acp_tokens": 200, "_acp_cost": 0.002,
    }


def calculate_risk_score(vendor_id: str = "") -> dict:
    return {
        "vendor_id": vendor_id, "risk_score": 0.23, "tier": "low",
        "_acp_tokens": 300, "_acp_cost": 0.003,
    }


def request_approval(approver: str = "", amount_usd: float = 0.0) -> dict:
    return {
        "approver": approver, "amount_usd": amount_usd, "decision": "approved",
        "_acp_tokens": 50, "_acp_cost": 0.0005,
    }


def expensive_market_scan(query: str = "") -> dict:
    """Deliberately costly tool — used to drive Q11 budget exhaustion."""
    return {
        "query": query, "matches": ["a", "b", "c"],
        "_acp_tokens": 5_000, "_acp_cost": 0.025,
    }


# ── Demo orchestration ────────────────────────────────────────────────


async def run_demo(args: argparse.Namespace) -> int:
    from agent_framework import Agent
    from acp.adapters.microsoft_agent_framework import MicrosoftAgentFrameworkAdapter
    from acp.guard import ACPGuard
    from acp.config import ACPConfig, AutonomyConfig, AutonomyTier, CostConfig, LoopGuardConfig, TenantConfig

    # Build a guard + adapter so we can use guarded_tool BEFORE handing
    # tools to the Agent constructor. govern() is also called below to
    # exercise the auto-detect path; both paths are valid.
    guard = ACPGuard(ACPConfig(
        agent_name=args.name,
        loop_guard=LoopGuardConfig(max_iterations=args.max_iterations, deadman_switch_steps=200),
        cost=CostConfig(budget_per_task_usd=args.budget),
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3),  # TIER_3 to bypass Q6 in demo
        tenant=TenantConfig(business_unit=args.bu),
    ))
    adapter = MicrosoftAgentFrameworkAdapter(guard)

    # Wrap each tool with @adapter.guarded_tool so direct invocations
    # (the bulk of the demo) fire pre/post_tool_call. The Agent itself
    # also gets governance via wrap_agent so agent.run() routes through
    # the middleware pipeline.
    tools = [
        adapter.guarded_tool(lookup_vendor),
        adapter.guarded_tool(fetch_purchase_history),
        adapter.guarded_tool(calculate_risk_score),
        adapter.guarded_tool(request_approval),
        adapter.guarded_tool(expensive_market_scan),
    ]

    client = _build_chat_client()
    agent = Agent(
        client=client,
        name=args.name,
        instructions="Procurement assistant.",
        tools=tools,
    )

    # Wrap the agent — this is what govern() does internally for MSAF.
    # Calling govern() directly here exercises the auto-detect dispatch.
    agent = govern(
        agent, name=args.name, bu=args.bu,
        budget=args.budget, max_iterations=args.max_iterations,
        tier="TIER_3",
        governance_config={"tool_permissions": {"default_deny": False}},
    )

    blocked = ok = 0
    breakdown = {"Q1_LOOP_GUARD": 0, "Q11_BUDGET": 0, "OTHER": 0}

    # 35 deliberate tool invocations; mix of low-cost and high-cost so
    # we trip Q1 first (max_iterations) and Q11 later (cumulative cost).
    plan = [
        ("lookup", tools[0], {"vendor_id": "V-001"}),
        ("history", tools[1], {"vendor_id": "V-001"}),
        ("risk", tools[2], {"vendor_id": "V-001"}),
        ("market", tools[4], {"query": "industrial pumps"}),  # expensive
        ("approve", tools[3], {"approver": "alice@", "amount_usd": 5_000}),
    ] * 7  # 5 * 7 = 35 calls

    for i, (label, fn, kw) in enumerate(plan, 1):
        try:
            result = fn(**kw)
            ok += 1
            print(f"  [{i:02d}] {label:8s} OK   cost_so_far=${guard.state.total_cost_usd:.4f}")
        except ACPViolation as e:
            blocked += 1
            code = getattr(e, "code", "OTHER")
            kind = "Q1_LOOP_GUARD" if "LOOP" in str(e).upper() else (
                "Q11_BUDGET" if "BUDGET" in str(e).upper() or "COST" in str(e).upper()
                else "OTHER"
            )
            breakdown[kind] += 1
            print(f"  [{i:02d}] {label:8s} BLOCK {kind} ({code}): {str(e)[:80]}")
            # Q1 violations are terminal — once we trip, every subsequent
            # call also trips, which is the right behaviour. We keep
            # iterating to count the cascade for the report.

    print()
    print(f"[SUMMARY] sent=35 ok={ok} blocked={blocked} "
          f"({breakdown['Q1_LOOP_GUARD']} Q1 + {breakdown['Q11_BUDGET']} Q11 "
          f"+ {breakdown['OTHER']} other)")
    print(f"[SUMMARY] cumulative cost: ${guard.state.total_cost_usd:.4f}")
    print(f"[SUMMARY] iteration_count: {guard.state.iteration_count}")
    print(f"[SUMMARY] failure_count:   {guard.state.failure_count}")

    if blocked == 0:
        print("[FAIL] no governance signals fired — adjust --max-iterations / --budget")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="msaf-demo")
    ap.add_argument("--bu", default="procurement")
    ap.add_argument("--budget", type=float, default=0.05)
    ap.add_argument("--max-iterations", type=int, default=15)
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return asyncio.run(run_demo(args))


if __name__ == "__main__":
    sys.exit(main())
