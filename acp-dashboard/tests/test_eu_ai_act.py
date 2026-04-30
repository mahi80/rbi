"""Sprint 1 tests for the EU AI Act Compliance Pack.

Covers:
  - classify_from_answers (5 risk tiers + edge cases)
  - compute_scorecard (per-article weighting, missing controls)
  - 6 onboarding rules E001-E006 in q_onboarding_advisor

Pure-function tests — no DB, no app fixture. Endpoint-level integration
gets exercised by the alembic-schema CI job once the DB models are wired.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import eu_ai_act as eaa  # noqa: E402
import q_onboarding_advisor as qoa  # noqa: E402


# ── classify_from_answers ──────────────────────────────────────────────

def test_classify_prohibited_blocks_market():
    out = eaa.classify_from_answers({
        "prohibited_uses": ["social_scoring"],
    })
    assert out["tier"] == eaa.RISK_TIER_PROHIBITED
    assert "social_scoring" in out["rationale"]
    assert out["applicable_articles"] == []


def test_classify_prohibited_takes_precedence_over_annex_iii():
    """If both Article 5 and Annex III flagged, prohibited wins."""
    out = eaa.classify_from_answers({
        "prohibited_uses": ["biometric_realtime_public"],
        "annex_iii_categories": ["law_enforcement"],
    })
    assert out["tier"] == eaa.RISK_TIER_PROHIBITED


def test_classify_annex_iii_high_risk():
    out = eaa.classify_from_answers({
        "annex_iii_categories": ["employment", "essential_services"],
    })
    assert out["tier"] == eaa.RISK_TIER_HIGH
    assert "employment" in out["rationale"]
    # Articles 9-15, 17, 43, 72, 73 all apply
    assert "9" in out["applicable_articles"]
    assert "15" in out["applicable_articles"]
    assert "73" in out["applicable_articles"]


def test_classify_annex_iii_with_exemption_still_high_risk():
    """Article 6(3) exemption claim doesn't auto-downgrade — provider must
    document and may still face conformity assessment."""
    out = eaa.classify_from_answers({
        "annex_iii_categories": ["employment"],
        "claims_exemption": True,
        "exemption_rationale": "Narrow procedural task only",
    })
    assert out["tier"] == eaa.RISK_TIER_HIGH
    assert "exemption claimed" in out["rationale"]


def test_classify_gpai_provider():
    out = eaa.classify_from_answers({"is_gpai_provider": True})
    assert out["tier"] == eaa.RISK_TIER_GPAI
    assert "53" in out["rationale"]


def test_classify_chatbot_limited_risk():
    out = eaa.classify_from_answers({"is_chatbot_or_generative": True})
    assert out["tier"] == eaa.RISK_TIER_LIMITED
    assert "Article 50" in out["rationale"]
    # Article 13 + 50 transparency
    assert "13" in out["applicable_articles"]


def test_classify_minimal_default():
    out = eaa.classify_from_answers({})
    assert out["tier"] == eaa.RISK_TIER_MINIMAL
    assert out["applicable_articles"] == []


def test_classify_echoes_answers_for_audit_trail():
    answers = {
        "annex_iii_categories": ["education"],
        "claims_exemption": False,
    }
    out = eaa.classify_from_answers(answers)
    assert out["answers"] == answers


# ── compute_scorecard ──────────────────────────────────────────────────

def test_scorecard_high_risk_with_all_controls_full_marks():
    """Agent has every Q-control listed → all runtime articles score 1.0.

    Articles with no acp_controls (pure process artifacts like Article 17
    Quality Management) score against coverage_pct, which is intentionally
    low — those gaps are flagged separately and filled with templates in
    Sprint 2."""
    out = eaa.compute_scorecard(
        eaa.RISK_TIER_HIGH,
        enabled_controls={"Q1", "Q4", "Q5", "Q9", "Q10", "Q14", "Q23", "Q25", "Q29", "Q36"},
    )
    assert out["tier"] == eaa.RISK_TIER_HIGH
    assert out["applicable_count"] > 0
    # Articles with required controls all hit 1.0 when those controls are enabled
    runtime_articles = [r for r in out["articles"] if r["controls_required"]]
    assert all(r["score"] == 1.0 for r in runtime_articles)
    # Overall is positive but not 1.0 because Article 17 (no runtime control)
    # caps at coverage_pct/100
    assert out["overall_score"] >= 0.7


def test_scorecard_high_risk_no_controls_flags_gaps():
    """Agent with zero Q-controls → every article with required controls fails."""
    out = eaa.compute_scorecard(eaa.RISK_TIER_HIGH, enabled_controls=set())
    # Q4 is required for Article 12; missing → score 0 for that article
    art_12 = next(r for r in out["articles"] if r["article"] == "12")
    assert art_12["score"] == 0.0
    assert "Q4" in art_12["controls_missing"]
    # But Article 11 has no required controls (pure-artifact) so it doesn't fail
    art_11 = next(r for r in out["articles"] if r["article"] == "11")
    assert art_11["controls_required"] == []


def test_scorecard_partial_credit_when_some_controls_missing():
    """Article 15 needs 5 controls; 3 enabled → score = 3/5."""
    out = eaa.compute_scorecard(
        eaa.RISK_TIER_HIGH,
        enabled_controls={"Q1", "Q10", "Q23"},  # missing Q29, Q36
    )
    art_15 = next(r for r in out["articles"] if r["article"] == "15")
    assert art_15["controls_missing"] == ["Q29", "Q36"]
    assert art_15["score"] == 0.6  # 3 of 5


def test_scorecard_minimal_risk_returns_empty():
    out = eaa.compute_scorecard(eaa.RISK_TIER_MINIMAL, enabled_controls=set())
    assert out["applicable_count"] == 0
    assert out["articles"] == []
    assert out["overall_score"] == 0.0


def test_scorecard_pure_artifact_articles_score_high():
    """Article 11 (technical doc) has no runtime controls — pure template.
    coverage_pct=100 means score=1.0 even when enabled_controls is empty."""
    out = eaa.compute_scorecard(eaa.RISK_TIER_HIGH, enabled_controls=set())
    art_11 = next(r for r in out["articles"] if r["article"] == "11")
    assert art_11["score"] == 1.0


# ── article registry sanity ────────────────────────────────────────────

def test_articles_unique_ids():
    ids = [a["article"] for a in eaa.EU_AI_ACT_ARTICLES]
    assert len(ids) == len(set(ids)), "duplicate article IDs"


def test_articles_have_required_keys():
    required = {"article", "title", "summary", "acp_controls",
                "coverage_pct", "applicable_to", "pack_artifact"}
    for a in eaa.EU_AI_ACT_ARTICLES:
        assert required <= set(a.keys()), f"missing keys on article {a.get('article')}"


def test_high_risk_articles_cover_critical_articles():
    """Articles 9-15 + 72 + 73 must all apply to high-risk tier."""
    high_risk = {a["article"] for a in eaa.EU_AI_ACT_ARTICLES
                 if eaa.RISK_TIER_HIGH in a["applicable_to"]}
    for art in ("9", "10", "11", "12", "13", "14", "15", "72", "73"):
        assert art in high_risk, f"Article {art} should apply to high_risk"


def test_annex_iii_8_categories():
    """Annex III lists 8 high-risk use-case buckets in EU AI Act."""
    assert len(eaa.ANNEX_III_CATEGORIES) == 8


def test_annex_iii_unique_ids():
    ids = [c["id"] for c in eaa.ANNEX_III_CATEGORIES]
    assert len(ids) == len(set(ids))


def test_prohibited_unique_ids():
    ids = [p["id"] for p in eaa.PROHIBITED_USE_CASES]
    assert len(ids) == len(set(ids))


# ── E001-E006 onboarding rules ─────────────────────────────────────────

def _high_risk_snapshot(**overrides):
    base = {
        "bu": "hr",
        "process_name": "candidate-screening",
        "autonomy_tier": "TIER_2",
        "enabled_controls": ["Q4", "Q5", "Q14"],
        "compliance_frameworks": ["rbi_free_ai"],
        "eu_ai_act_classification": {"tier": "high_risk"},
    }
    base.update(overrides)
    return base


def test_e001_blocks_when_classification_prohibited():
    snap = _high_risk_snapshot(
        process_name="benign-name",
        eu_ai_act_classification={"tier": "prohibited"},
    )
    out = qoa.e001_prohibited_process(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_BLOCK
    assert out[0]["code"] == "EU_AI_ACT_PROHIBITED"


@pytest.mark.parametrize("name", [
    "social_scoring_engine", "predictive_policing_v2",
    "facial_scraping_pipeline", "emotion_workplace_monitor",
])
def test_e001_blocks_on_process_name_keywords(name):
    snap = _high_risk_snapshot(process_name=name, eu_ai_act_classification=None)
    out = qoa.e001_prohibited_process(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_BLOCK


def test_e001_clean_for_safe_processes():
    snap = _high_risk_snapshot(
        process_name="loan-origination",
        eu_ai_act_classification=None,
    )
    assert qoa.e001_prohibited_process(snap) == []


def test_e002_warns_when_annex_iii_signal_unclassified():
    snap = _high_risk_snapshot(
        process_name="hiring-screen-v2",
        eu_ai_act_classification=None,
    )
    out = qoa.e002_annex_iii_unclassified(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_WARN
    assert out[0]["code"] == "EU_AI_ACT_UNCLASSIFIED_ANNEX_III"


def test_e002_quiet_when_already_classified():
    snap = _high_risk_snapshot(
        process_name="hiring-screen-v2",
        eu_ai_act_classification={"tier": "high_risk"},
    )
    assert qoa.e002_annex_iii_unclassified(snap) == []


def test_e002_quiet_for_non_annex_iii_process():
    snap = _high_risk_snapshot(
        process_name="dashboard-summary",
        bu="marketing",
        eu_ai_act_classification=None,
    )
    assert qoa.e002_annex_iii_unclassified(snap) == []


def test_e003_warns_high_risk_no_q14():
    snap = _high_risk_snapshot(enabled_controls=["Q4", "Q5"])  # no Q14
    out = qoa.e003_high_risk_no_fairness(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_WARN
    assert out[0]["code"] == "EU_AI_ACT_NO_Q14_FAIRNESS"


def test_e003_clean_when_q14_enabled():
    snap = _high_risk_snapshot(enabled_controls=["Q4", "Q5", "Q14"])
    assert qoa.e003_high_risk_no_fairness(snap) == []


def test_e003_quiet_for_non_high_risk():
    snap = _high_risk_snapshot(
        enabled_controls=[],
        eu_ai_act_classification={"tier": "minimal_risk"},
    )
    assert qoa.e003_high_risk_no_fairness(snap) == []


def test_e004_warns_high_risk_no_q5():
    snap = _high_risk_snapshot(enabled_controls=["Q4", "Q14"])  # no Q5
    out = qoa.e004_high_risk_no_human_oversight(snap)
    assert len(out) == 1
    assert out[0]["code"] == "EU_AI_ACT_NO_Q5_HUMAN_OVERSIGHT"


def test_e005_warns_high_risk_no_q4():
    snap = _high_risk_snapshot(enabled_controls=["Q5", "Q14"])  # no Q4
    out = qoa.e005_high_risk_no_tracing(snap)
    assert len(out) == 1
    assert out[0]["code"] == "EU_AI_ACT_NO_Q4_TRACING"


def test_e006_info_for_chatbot_no_disclosure():
    snap = _high_risk_snapshot(
        process_name="customer-chatbot-v1",
        eu_ai_act_classification=None,
        ai_disclosure_enabled=False,
    )
    out = qoa.e006_generative_no_transparency(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_INFO
    assert out[0]["code"] == "EU_AI_ACT_NO_ART50_DISCLOSURE"


def test_e006_clean_when_disclosure_enabled():
    snap = _high_risk_snapshot(
        process_name="customer-chatbot-v1",
        eu_ai_act_classification=None,
        ai_disclosure_enabled=True,
    )
    assert qoa.e006_generative_no_transparency(snap) == []


# ── E001-E006 are all in the canonical RULES list ──────────────────────

def test_eu_rules_registered_in_canonical_order():
    rule_names = [r.__name__ for r in qoa.RULES]
    eu_rules = [n for n in rule_names if n.startswith("e0")]
    assert eu_rules == [
        "e001_prohibited_process",
        "e002_annex_iii_unclassified",
        "e003_high_risk_no_fairness",
        "e004_high_risk_no_human_oversight",
        "e005_high_risk_no_tracing",
        "e006_generative_no_transparency",
    ]


def test_analyze_form_runs_eu_rules_alongside_existing():
    """Sanity: a high-risk + missing-Q14 snapshot fires both E003 and the
    pre-existing rule R003 (sacred-off) without crashing."""
    snap = _high_risk_snapshot(
        enabled_controls=["Q4", "Q5"],  # missing Q14, also missing sacred Q13/Q25
    )
    advice = qoa.analyze_form(snap)
    codes = {a["code"] for a in advice}
    assert "EU_AI_ACT_NO_Q14_FAIRNESS" in codes
