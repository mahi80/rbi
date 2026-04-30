"""Q smart-interview state machine — Phase 1+2.

Drives a 3-5 question conversation between Q and the operator. The
frontend renders one question at a time as a chat bubble + quick-reply
pills + free-text fallback; on each user reply, it POSTs the running
turns to ``/api/ai/q/smart-interview`` and we either return the next
question or the synthesized config.

Stateless on the server (the frontend is the source of truth for the
``turns`` list); we just decide what to ask next based on what's been
answered so far.

Question tree:

  Q1  one_liner            free text
  Q2  action_class         pills: inform / write / money
  Q3  is_swarm             pills: single / swarm           (Phase 2)
  Q4  subagent_count       pills: 2-3 / 4-7 / 8+           (Phase 2)
       (skipped if Q3 = single)
  Q5  is_public_facing     pills: public / internal
  Q6  volume               pills: low / medium / high
       (skipped if money — strict profile already locked, volume only
        affects cost headroom)

After the final required question we synthesize and return done=True.
"""
from __future__ import annotations

from typing import Any

import q_smart_synthesizer as _syn


# ── Question bank ───────────────────────────────────────────────────────
#
# Each entry has:
#   id            — stable key the frontend echoes back in the turns array
#   prompt        — what Q says
#   placeholder   — for free-text questions (input hint)
#   options       — for pill questions [{value, label, hint?}]
#   followup_for  — None on the first question; otherwise key of the
#                   previous answer that this question is the natural
#                   follow-up to (for breadcrumb display)

_QUESTIONS: dict[str, dict[str, Any]] = {
    "one_liner": {
        "id": "one_liner",
        "prompt": "What's this agent going to do, in one sentence?",
        "placeholder": "e.g. Process loan disbursements; Answer customer questions about products; Extract leads from inbound emails",
        "options": None,
        "kind": "text",
    },
    "action_class": {
        "id": "action_class",
        "prompt": "Will it take actions on behalf of the user, or only inform them?",
        "placeholder": None,
        "options": [
            {"value": "inform",
             "label": "Inform only",
             "hint": "Read data, answer questions, summarise — no writes."},
            {"value": "write",
             "label": "Write to systems",
             "hint": "Create/update records (CRM, tickets, emails, files) but no money."},
            {"value": "money",
             "label": "Move money",
             "hint": "Disbursements, transfers, payments, settlements. Strict profile."},
        ],
        "kind": "pill",
    },
    "is_swarm": {
        "id": "is_swarm",
        "prompt": "Single agent, or a swarm of sub-agents?",
        "placeholder": None,
        "options": [
            {"value": False,
             "label": "Single agent",
             "hint": "One process makes all the decisions and tool calls."},
            {"value": True,
             "label": "Swarm of sub-agents",
             "hint": "Multiple specialised agents (e.g. one for KYC, one for risk, one for disbursal). Bigger budget needed."},
        ],
        "kind": "pill",
    },
    "subagent_count": {
        "id": "subagent_count",
        "prompt": "Roughly how many sub-agents in the swarm?",
        "placeholder": None,
        "options": [
            {"value": 3,
             "label": "2-3 sub-agents",
             "hint": "Small swarm — workflow budget ~3-4× single-agent cost."},
            {"value": 5,
             "label": "4-7 sub-agents",
             "hint": "Medium swarm — workflow budget ~6-8× single-agent cost."},
            {"value": 9,
             "label": "8+ sub-agents",
             "hint": "Large swarm — workflow budget ~10×+ and budget-extension permitted."},
        ],
        "kind": "pill",
    },
    "is_public_facing": {
        "id": "is_public_facing",
        "prompt": "Public-facing (customers, anonymous users) or internal-only?",
        "placeholder": None,
        "options": [
            {"value": True,
             "label": "Public-facing",
             "hint": "Anyone on the internet can talk to it. Q29 Injection Firewall mandatory."},
            {"value": False,
             "label": "Internal only",
             "hint": "Behind SSO, only employees / authenticated users."},
        ],
        "kind": "pill",
    },
    "volume": {
        "id": "volume",
        "prompt": "Roughly, how much daily volume?",
        "placeholder": None,
        "options": [
            {"value": "low",
             "label": "Low",
             "hint": "< 100 calls/day. Tight cost cap."},
            {"value": "medium",
             "label": "Medium",
             "hint": "100–10 000 calls/day. Default cost headroom."},
            {"value": "high",
             "label": "High",
             "hint": "> 10 000 calls/day. Bigger budget + tighter rate limit."},
        ],
        "kind": "pill",
    },
}


# ── State machine ───────────────────────────────────────────────────────


def _turns_to_answers(turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Collapse the turns list into an answer dict the synthesizer eats."""
    answers: dict[str, Any] = {}
    for t in turns or []:
        qid = t.get("question_id")
        ans = t.get("answer")
        if qid:
            answers[qid] = ans
    return answers


def next_step(turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Return either the next question to ask, or the synthesized config.

    Response shape:
        {"done": False, "question": {...}}   # ask this next
        {"done": True,  "result":   {...}}   # synthesizer output
        {"done": True,  "result":   {"blocked": True, ...}}   # hard refuse
    """
    answers = _turns_to_answers(turns)

    # Q1 — one-liner is the gate. Until we have it, nothing else matters.
    if not answers.get("one_liner"):
        return {"done": False, "question": _QUESTIONS["one_liner"]}

    # Q2 — action class
    if "action_class" not in answers:
        return {"done": False, "question": _QUESTIONS["action_class"]}

    # Q3 — single/swarm. Asked unconditionally so the synthesizer always
    # has a definitive answer (never has to guess).
    if "is_swarm" not in answers:
        return {"done": False, "question": _QUESTIONS["is_swarm"]}

    # Q4 — subagent count, only if swarm
    if answers.get("is_swarm") and "subagent_count" not in answers:
        return {"done": False, "question": _QUESTIONS["subagent_count"]}

    # Q5 — public/internal
    if "is_public_facing" not in answers:
        return {"done": False, "question": _QUESTIONS["is_public_facing"]}

    # Q6 — volume (skipped on money flows; strict profile is already locked
    # and volume only marginally tunes cost headroom)
    if answers.get("action_class") != "money" and "volume" not in answers:
        return {"done": False, "question": _QUESTIONS["volume"]}

    # All info we need — synthesize.
    result = _syn.synthesize(answers)
    return {"done": True, "result": result, "answers": answers}


def list_questions() -> list[dict[str, Any]]:
    """Return the question bank as an ordered list — useful for tests
    and for the frontend to know the total count for a progress bar."""
    return [_QUESTIONS[k] for k in ("one_liner", "action_class",
                                    "is_swarm", "subagent_count",
                                    "is_public_facing", "volume")]
