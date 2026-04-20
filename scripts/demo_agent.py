#!/usr/bin/env python3
"""ACP Demo Agent — simulates a credit-card-underwriting agent running
against the live ACP dashboard.

Demonstrates end-to-end governance:
  1. Registration
  2. Heartbeats through 7 pipeline stages
  3. Budget climb triggering over-budget alert
  4. Mascot reaction (watch the dashboard)

Usage:
  python demo_agent.py
  python demo_agent.py --dashboard https://dashboard.acpgovernance.com --api-key sk-sbi-acp-2026
"""
import argparse
import json
import random
import time
import urllib.request


STAGES = [
    ("intake",         "Application received"),
    ("kyc",            "KYC verification"),
    ("bureau",         "Credit bureau pull"),
    ("risk_assessment","AI risk scoring"),
    ("compliance",     "Regulatory check"),
    ("decision",       "Underwriting decision"),
    ("issuance",       "Card issuance"),
]


def api_post(base: str, path: str, payload: dict, api_key: str) -> dict:
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return {"error": f"HTTP {e.code}", "detail": body}


def api_delete(base: str, path: str, api_key: str) -> dict:
    req = urllib.request.Request(
        f"{base}{path}",
        headers={"X-API-Key": api_key},
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except Exception as e:
        return {"error": str(e)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dashboard", default="https://dashboard.acpgovernance.com")
    p.add_argument("--api-key", default="sk-sbi-acp-2026")
    p.add_argument("--budget", type=float, default=0.50,
                   help="Cost budget in USD (low value triggers over-budget alert)")
    p.add_argument("--delete-after", action="store_true",
                   help="Delete the demo agent after run (cleanup)")
    args = p.parse_args()

    base = args.dashboard.rstrip("/")
    key = args.api_key

    print("─" * 60)
    print(" ACP Demo Agent — Credit Card Underwriting")
    print("─" * 60)
    print(f"  Dashboard: {base}")
    print(f"  Budget:    ${args.budget:.2f}")
    print()

    # Step 1: Register
    print("[1] Registering agent...")
    r = api_post(base, "/api/agents/register", {
        "name": "cc-underwriting-demo",
        "agent_code": "LND-CCU-DEMO",
        "bu": "Lending",
        "framework": "langgraph",
        "autonomy_tier": "TIER_2",
        "max_iterations": 15,
        "cost_budget": args.budget,
        "token_budget": 50000,
        "is_workflow": True,
        "sub_agents": [s[0] for s in STAGES],
    }, key)

    if "error" in r:
        print(f"    FAILED: {r}")
        return

    agent_id = r.get("agent_id", "")
    print(f"    Agent ID: {agent_id}")
    print(f"    URL:      {base}/agents/{agent_id}/monitor")
    print()

    # Step 2: Loop through stages with heartbeats
    print("[2] Executing pipeline (watch dashboard + mascot)...")
    print()

    cost = 0.0
    iterations = 0
    tool_calls = 0

    for stage_idx, (stage_id, stage_desc) in enumerate(STAGES):
        iterations += 1
        stage_progress = int((stage_idx + 1) * 100 / len(STAGES))

        # Simulate 1-3 tool calls per stage
        stage_calls = random.randint(1, 3)
        stage_cost = 0.0
        for _ in range(stage_calls):
            tool_calls += 1
            call_cost = round(random.uniform(0.03, 0.10), 4)
            cost += call_cost
            stage_cost += call_cost

        utilization = cost / args.budget
        icon = "[OK]" if utilization < 0.8 else "[WARN]" if utilization < 1.0 else "[BLOCKED]"

        payload = {
            "status": "active",
            "iterations": iterations,
            "cost_usd": round(cost, 4),
            "tool_calls": tool_calls,
            "agent_name": "cc-underwriting-demo",
            "bu": "Lending",
            "current_stage": stage_id,
            "completion_pct": stage_progress,
            "accuracy": round(random.uniform(0.85, 0.98), 3),
        }

        r = api_post(base, f"/api/agents/{agent_id}/heartbeat", payload, key)
        action = r.get("action")

        print(f"  Stage {stage_idx + 1}/7  {icon:10s} {stage_id:18s} "
              f"cost=${cost:.4f} ({utilization:.0%})  calls={stage_calls}  "
              + (f"action={action}" if action else ""))
        print(f"           {stage_desc}")

        if utilization >= 1.0 and stage_idx < len(STAGES) - 1:
            print(f"           >>> BUDGET EXCEEDED — watch mascot turn yellow <<<")

        if action == "stop":
            print(f"           Agent STOPPED by dashboard (action=stop)")
            break
        if action == "pause":
            print(f"           Agent PAUSED by dashboard")

        time.sleep(3)  # 3s between stages

    # Step 3: Final heartbeat (completed)
    print()
    print("[3] Marking task complete...")
    api_post(base, f"/api/agents/{agent_id}/heartbeat", {
        "status": "completed",
        "iterations": iterations,
        "cost_usd": round(cost, 4),
        "tool_calls": tool_calls,
        "agent_name": "cc-underwriting-demo",
        "bu": "Lending",
        "current_stage": "issuance",
        "completion_pct": 100,
    }, key)

    print()
    print("─" * 60)
    print(f" Summary")
    print("─" * 60)
    print(f"  Iterations:    {iterations}")
    print(f"  Tool calls:    {tool_calls}")
    print(f"  Total cost:    ${cost:.4f} / ${args.budget:.2f}")
    print(f"  Final status:  completed")
    print(f"  Dashboard:     {base}/agents/{agent_id}/monitor")
    print(f"  Audit log:     {base}/audit")
    print(f"  Cost center:   {base}/cost")
    print()

    if args.delete_after:
        print("[4] Cleaning up...")
        api_delete(base, f"/api/agents/{agent_id}", key)
        print(f"    Deleted agent {agent_id}")


if __name__ == "__main__":
    main()
