"""End-to-end demo runner — drives all five scenarios through the agent
in-process (no FastAPI server required).

Run:
    python run_demo.py            # all scenarios
    python run_demo.py clean      # just the clean approval flow
    python run_demo.py kyc_fail   # just the KYC-fail decline flow

Output is one line per step + a final outcome banner, so you can paste
the whole thing into a sales deck or a regulator-facing demo doc.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
from pathlib import Path

# Force UTF-8 stdout so ₹ + emoji print on Windows (default cp1252 chokes).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "src"))
sys.path.insert(0, str(_HERE.parent.parent / "acp-sdk"))

from agent import _run_scenario  # noqa: E402
from sample_data import SAMPLE_APPLICATIONS  # noqa: E402


DECISION_BADGE = {
    "APPROVE": "✅ APPROVE — disbursal queued",
    "DECLINE": "🚫 DECLINE",
    "REFER_HUMAN": "👤 REFER — Q5 HumanInLoop fired, awaiting BU manager",
    "BLOCKED_KYC": "🛡️  BLOCKED — KYC integrity gate",
}


def _print_banner(text: str, ch: str = "="):
    print()
    print(ch * 78)
    print(text)
    print(ch * 78)


def _print_step(step: dict):
    name = step["name"]
    outcome = step["outcome"]
    if outcome.get("blocked"):
        print(f"  [step {step['step']}] {name:25}  🛡️  BLOCKED  ({outcome.get('code')})")
        print(f"      reason: {outcome.get('reason')}")
        return
    result = outcome.get("result", {})
    trace = outcome.get("trace") or {}
    headline = _summarise(name, result)
    pii_note = (
        f"  [PII args: {', '.join(trace.get('pii_keys_in_args') or [])}]"
        if trace.get("pii_detected") else ""
    )
    print(f"  [step {step['step']}] {name:25}  →  {headline}  "
          f"({trace.get('latency_ms', 0)} ms){pii_note}")


def _summarise(tool: str, result: dict) -> str:
    if tool == "verify_kyc":
        return ("✓ verified" if result.get("verified")
                else f"✗ {result.get('reason')}")
    if tool == "fetch_credit_score":
        if not result.get("found"):
            return f"✗ {result.get('reason')}"
        return f"score={result['score']} band={result['score_band']}"
    if tool == "calculate_eligibility":
        if not result.get("eligible"):
            return f"✗ ineligible: {result.get('reason')}"
        return (f"max=₹{result['max_eligible_amount_inr']:,.0f} "
                f"EMI=₹{result['monthly_emi_inr']:,.0f}/mo "
                f"fits={result['fits_request']}")
    if tool == "decide_underwriting":
        decision = result.get("decision", "?")
        reason = result.get("reason", "")
        extra = ""
        if "counter_offer_inr" in result:
            extra = f" counter=₹{result['counter_offer_inr']:,.0f}"
        return f"{decision} ({reason}){extra}"
    if tool == "propose_disbursal":
        if not result.get("queued"):
            return f"✗ not queued: {result.get('reason')}"
        return (f"queued ₹{result['amount_inr']:,.0f} → {result['account_masked']} "
                f"({result['ifsc']})")
    return json.dumps(result)[:80]


async def run_one(scenario: str) -> dict:
    if scenario not in SAMPLE_APPLICATIONS:
        print(f"  unknown scenario '{scenario}' — choose from {list(SAMPLE_APPLICATIONS)}")
        return {}
    app = SAMPLE_APPLICATIONS[scenario]
    _print_banner(
        f" Scenario: {scenario.upper()}  ·  applicant: {app['applicant_name']}  "
        f"·  ₹{app['requested_amount_inr']:,.0f}",
    )
    print(f"  Expected outcome: {app['expected_outcome']}")
    result = await _run_scenario(app)
    print()
    print("  Step-by-step trace:")
    for step in result["steps"]:
        _print_step(step)
    print()
    print(f"  Final decision: {DECISION_BADGE.get(result['final_decision'], result['final_decision'])}")
    if result.get("payload"):
        print(f"  Payload: {json.dumps(result['payload'], default=str)[:200]}")
    return result


async def main():
    args = sys.argv[1:]
    scenarios = args if args else list(SAMPLE_APPLICATIONS.keys())
    _print_banner(" ACP × Copilot Studio — Loan Origination End-to-End Demo ", ch="#")
    print("  Agent config: TIER_2 supervised · Lending BU · rbi_free_ai + dpdpa")
    print("  Runtime governance: Q1 LoopGuard + Q4 Tracing + Q5 HITL + Q25 PII/DLP")
    for s in scenarios:
        await run_one(s)
    _print_banner(" Demo complete ", ch="#")


if __name__ == "__main__":
    asyncio.run(main())
