"""Copilot Studio simulator — POSTs synthetic Power Automate events.

Pairs with ``copilot_studio_demo.py``: starts that host first, then
this script POSTs a mix of LLM spans, tool invocations, and HITL
pauses across a small set of conversation_ids. Two of the events
deliberately trip Q1 LoopGuard and Q11 Cost so an operator can
verify the governance signals end-to-end.

Run::

    # terminal 1
    python scripts/copilot_studio_demo.py --port 8765 \
        --budget 0.05 --max-iterations 6

    # terminal 2
    python scripts/copilot_studio_simulator.py \
        --target http://localhost:8765 --events 50

Expected output (last few lines)::

    ...
    [POST] conv=conv-1 turn=6 -> 200 ok=True              (last allowed)
    [POST] conv=conv-1 turn=7 -> 200 BLOCKED Q1            (LoopGuard)
    [POST] conv=conv-2 turn=4 -> 200 BLOCKED Q11           (Cost)
    [SUMMARY] sent=50 ok=48 blocked=2 (1 Q1 + 1 Q11)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
import urllib.error
from typing import Any


def make_event(conv_id: str, turn: int, *, kind: str = "llm",
               tool_name: str = "", input_tokens: int = 800,
               output_tokens: int = 200) -> dict[str, Any]:
    """Build a Copilot Studio telemetry event payload."""
    base = {
        "conversation_id": conv_id,
        "turn_index": turn,
        "model": "gpt-4o",
        "latency_ms": 600 + turn * 50,
    }
    if kind == "llm":
        base.update({
            "event_type": "bot_reply",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "user_message": f"Turn {turn} on {conv_id}",
            "bot_reply": f"Acknowledged turn {turn}.",
        })
    elif kind == "tool":
        base.update({
            "event_type": "tool_invoked",
            "tool_name": tool_name or "lookupCustomer",
            "tool_input": {"q": f"q-{turn}"},
            "tool_output": {"result": "ok"},
            "success": True,
        })
    elif kind == "hitl":
        base.update({
            "event_type": "user_input_requested",
            "adaptive_card": {"title": "Approve action?"},
        })
    return base


def post_event(target: str, event: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    body = json.dumps(event).encode("utf-8")
    req = urllib.request.Request(
        url=target.rstrip("/") + "/api/copilot/telemetry",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
            return resp.status, payload
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            payload = {"error": str(e)}
        return e.code, payload


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", default="http://127.0.0.1:8765")
    ap.add_argument("--events", type=int, default=50)
    ap.add_argument("--conversations", type=int, default=3,
                    help="Spread events across this many conversation_ids")
    ap.add_argument("--delay-ms", type=int, default=20)
    args = ap.parse_args()

    sent = ok = q1_blocks = q11_blocks = 0

    # Layout: deliberately stack one conversation past max_iterations,
    # and pump another conversation past budget. The remaining
    # conversation stays under both limits as the "happy path"
    # evidence.
    conv_ids = [f"conv-{i + 1}" for i in range(max(args.conversations, 2))]

    for n in range(args.events):
        # conv-1 gets every 3rd event — fastest path to Q1
        # conv-2 gets every other event — Q11 trips first because
        #         we set output_tokens deliberately high
        # conv-3+ takes the rest
        conv_idx = n % len(conv_ids)
        conv_id = conv_ids[conv_idx]
        turn = (n // len(conv_ids)) + 1

        kind = "llm"
        tool_name = ""
        input_tokens = 800
        output_tokens = 200
        if conv_idx == 1:
            # Pump cost — large output to burn through the budget
            output_tokens = 8000
        if n % 7 == 5:
            kind = "tool"
            tool_name = "lookupCustomer"
        elif n % 11 == 10:
            kind = "hitl"

        evt = make_event(
            conv_id, turn, kind=kind, tool_name=tool_name,
            input_tokens=input_tokens, output_tokens=output_tokens,
        )
        status, body = post_event(args.target, evt)
        sent += 1
        if status == 200 and body.get("blocked"):
            code = body.get("code", "")
            print(f"  [POST] conv={conv_id} turn={turn} -> {status} BLOCKED {code}: {body.get('reason', '')[:80]}")
            if code == "ACP-Q1":
                q1_blocks += 1
            elif code == "ACP-Q11":
                q11_blocks += 1
        elif status == 200:
            ok += 1
            print(f"  [POST] conv={conv_id} turn={turn} kind={kind} -> {status} ok")
        else:
            print(f"  [POST] conv={conv_id} turn={turn} -> {status} ERROR {body}")

        if args.delay_ms:
            time.sleep(args.delay_ms / 1000.0)

    blocked = q1_blocks + q11_blocks
    print(f"\n[SUMMARY] sent={sent} ok={ok} blocked={blocked} ({q1_blocks} Q1 + {q11_blocks} Q11)")

    # Non-zero exit if no governance signal fired — that means the
    # demo is misconfigured (budget/max_iter set too high).
    if blocked == 0:
        print("[FAIL] no Q1/Q11 violations observed — adjust --budget/--max-iterations on the demo host")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
