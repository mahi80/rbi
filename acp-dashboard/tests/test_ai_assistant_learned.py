"""v56.3 / v58.1 — heuristic intent classifier picks up "what have you learned?".

ai_assistant._heuristic_intent is a pure function over the prompt text;
no DB / SLM needed. We unit-test it directly.

Dispatch (_dispatch_learned) needs DB access — exercised in integration
tests once the live deploy is up. Local tests just confirm the intent
routing is wired."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import ai_assistant  # noqa: E402


@pytest.mark.parametrize("prompt", [
    "what have you learned?",
    "What have you learnt this week?",
    "what did you learn",
    "How have you evolved?",
    "tell me what you've learned",
    "Have you evolved at all?",
    "any learnings recently?",
])
def test_learned_intent_recognised(prompt):
    out = ai_assistant._heuristic_intent(prompt)
    assert out["intent"] == "learned_question", f"prompt={prompt!r} → {out}"


@pytest.mark.parametrize("prompt", [
    "How do I disable Q14 at runtime?",
    "Generate RBI report",
    "How many incidents do we have?",
    "What does Q29 do?",
    "Hi Mythos",
])
def test_other_intents_not_misrouted(prompt):
    out = ai_assistant._heuristic_intent(prompt)
    assert out["intent"] != "learned_question", f"prompt={prompt!r} mis-routed"


def test_dispatch_learned_handles_no_engine(monkeypatch):
    """When the reader engine is unavailable (no PG URL), return the
    fallback "I can't reach my evolution history" answer rather than
    raising. The chat must always return *some* answer."""
    monkeypatch.setattr(ai_assistant, "_get_reader_engine", lambda: None)
    out = ai_assistant._dispatch_learned()
    assert out["intent"] == "learned_question"
    assert "evolution history" in out["answer"].lower()
    assert isinstance(out.get("artifacts"), list)
