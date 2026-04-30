"""Tests for Q's EU AI Act Compliance Pack intent routing.

Q's chat backend (ai_assistant) classifies operator messages and dispatches
to typed handlers. Sprint 4 adds an ``eu_ai_act_pack`` report type so an
operator can ask in natural language ("generate the compliance pack for
the lending agent") and Q resolves the agent + returns artifacts pointing
at /api/eu-ai-act/agent/{id}/pack.

Tests cover:
  - Heuristic intent classifier — routes phrasings correctly
  - Agent-id extraction across "for X agent" / "pack for X" / "for the X"
  - Dispatch — emits the right artifacts when the agent resolves vs not
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import ai_assistant as aa  # noqa: E402


# ── Heuristic intent classifier ────────────────────────────────────────


@pytest.mark.parametrize(
    "text,expected_rt",
    [
        ("generate eu ai act pack for lending agent", "eu_ai_act_pack"),
        ("compliance pack for NAV-001", "eu_ai_act_pack"),
        ("I need the conformity pack for credit-bot", "eu_ai_act_pack"),
        ("article 43 zip for the loan agent", "eu_ai_act_pack"),
        ("notified body pack for agent lending", "eu_ai_act_pack"),
        ("eu ai act pack", "eu_ai_act_pack"),
        ("article 43 conformity pack", "eu_ai_act_pack"),
        # Org-wide compliance map — different report
        ("generate eu ai act report", "eu_ai_act"),
        # Other reports unaffected
        ("generate rbi quarterly report", "rbi_quarterly"),
        ("vuln report for agent NAV-01", "vuln"),
    ],
)
def test_heuristic_routes_pack_phrases(text, expected_rt):
    out = aa._heuristic_intent(text)
    assert out["intent"] == "report_request"
    assert out["report_type"] == expected_rt


@pytest.mark.parametrize(
    "text,expected_agent",
    [
        ("generate eu ai act pack for lending agent", "lending"),
        ("compliance pack for NAV-001", "NAV-001"),
        ("conformity pack for credit-bot", "credit-bot"),
        ("article 43 zip for the loan agent", "loan"),
        ("notified body pack for agent lending", "lending"),
        ("conformity pack for the loan-approval agent", "loan-approval"),
    ],
)
def test_heuristic_extracts_agent_for_pack(text, expected_agent):
    out = aa._heuristic_intent(text)
    aid = out.get("agent_id")
    assert aid is not None
    assert expected_agent.lower() in aid.lower()


def test_heuristic_pack_keywords_dont_match_unrelated_phrases():
    """'compliance' alone shouldn't fire pack — needs 'compliance pack'."""
    out = aa._heuristic_intent("show me compliance status")
    # Falls through — not a report_request
    assert out["report_type"] != "eu_ai_act_pack"


def test_heuristic_skip_words_not_captured_as_agent():
    """Stop words like 'the', 'a', 'an', 'agent' must not become agent_id."""
    out = aa._heuristic_intent("conformity pack for the agent")
    aid = out.get("agent_id")
    assert aid not in ("the", "a", "an", "agent")


# ── Operator-question / non-report intents — preserved ─────────────────


def test_what_does_article_14_require_routes_operator_question():
    """A question about an EU AI Act article should hit operator_question
    so Q answers from the grounded ai_guide.md, not report_request."""
    out = aa._heuristic_intent("what does article 14 require")
    assert out["intent"] == "operator_question"
    assert out["report_type"] is None


# ── Dispatch — agent resolves ──────────────────────────────────────────


def test_dispatch_emits_pack_action_when_agent_resolves():
    fake_resolve = ("agent_pk_1", "LEND-001", "Lending Agent", "high_risk")
    with patch.object(aa, "_resolve_eu_ai_act_agent", return_value=fake_resolve):
        result = aa._dispatch_report({
            "report_type": "eu_ai_act_pack",
            "agent_id": "lending",
        })
    assert "Lending Agent" in result["answer"]
    assert "high_risk" in result["answer"]
    artifacts = result["artifacts"]
    # Three artifacts: page link, pack action, history link
    assert len(artifacts) == 3
    pack_action = next(a for a in artifacts if a.get("action") == "post_pack")
    assert pack_action["endpoint"] == "/api/eu-ai-act/agent/agent_pk_1/pack"
    assert pack_action["body"]["exported_by"] == "q-chat"


def test_dispatch_warns_when_agent_resolves_but_not_high_risk():
    fake_resolve = ("agent_pk_2", "DEMO-002", "Demo Agent", "minimal_risk")
    with patch.object(aa, "_resolve_eu_ai_act_agent", return_value=fake_resolve):
        result = aa._dispatch_report({
            "report_type": "eu_ai_act_pack",
            "agent_id": "demo",
        })
    # Mentions tier and tells user the full pack is high-risk-only
    assert "minimal_risk" in result["answer"]
    assert "high-risk" in result["answer"]


def test_dispatch_lists_high_risk_when_agent_unresolved():
    fake_resolve = None  # _resolve_eu_ai_act_agent returns None — agent not found
    fake_high_risk = [
        ("agent_pk_a", "LEND-001", "Lending Agent"),
        ("agent_pk_b", "INSUR-001", "Insurance Agent"),
    ]
    with patch.object(aa, "_resolve_eu_ai_act_agent", return_value=fake_resolve), \
         patch.object(aa, "_recent_eu_ai_act_high_risk_agents", return_value=fake_high_risk):
        result = aa._dispatch_report({
            "report_type": "eu_ai_act_pack",
            "agent_id": "no-such-agent",
        })
    assert "couldn't find" in result["answer"].lower()
    pack_actions = [a for a in result["artifacts"] if a.get("action") == "post_pack"]
    assert len(pack_actions) == 2
    assert pack_actions[0]["endpoint"] == "/api/eu-ai-act/agent/agent_pk_a/pack"


def test_dispatch_lists_high_risk_when_no_agent_specified():
    fake_high_risk = [
        ("agent_pk_a", "LEND-001", "Lending Agent"),
        ("agent_pk_b", "INSUR-001", "Insurance Agent"),
    ]
    with patch.object(aa, "_recent_eu_ai_act_high_risk_agents", return_value=fake_high_risk):
        result = aa._dispatch_report({
            "report_type": "eu_ai_act_pack",
            "agent_id": None,
        })
    assert "Which" in result["answer"]
    assert any(a.get("action") == "post_pack" for a in result["artifacts"])


def test_dispatch_no_high_risk_agents_explains_classification_first():
    with patch.object(aa, "_recent_eu_ai_act_high_risk_agents", return_value=[]):
        result = aa._dispatch_report({
            "report_type": "eu_ai_act_pack",
            "agent_id": None,
        })
    assert "high-risk" in result["answer"].lower()
    assert "wizard" in result["answer"].lower() or "classify" in result["answer"].lower()
    page_artifact = next(a for a in result["artifacts"] if a.get("href") == "/eu-ai-act")
    assert page_artifact is not None


# ── Existing reports unaffected ────────────────────────────────────────


def test_eu_ai_act_org_wide_report_still_routes_to_old_endpoint():
    """The org-wide compliance map (different from the pack) still works."""
    result = aa._dispatch_report({"report_type": "eu_ai_act"})
    assert result["artifacts"][0]["endpoint"] == "/api/reports/generate"
    assert result["artifacts"][0]["body"]["report_type"] == "eu_ai_act"
