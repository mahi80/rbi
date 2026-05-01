"""Tests for the Q smart-interview synthesizer (Phase 1).

Covers the 3 example dialogues from the design doc plus negative cases:
  * Public-facing chatbot (smooth profile, lead capture, public)
  * Internal financial transaction agent (strict profile, money, hard caps)
  * Internal lead-capture workflow (smooth profile, internal write, low risk)
  * Article 5 prohibited match → hard refuse
  * Annex III pattern → strict + needs_eu_wizard flag

Plus invariant test: q_onboarding_advisor.analyze_form() fires zero BLOCK
cards on every synthesizer output (the synthesizer must not produce a
config that immediately violates the rule engine — that would be a bug).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import q_smart_synthesizer as syn  # noqa: E402
import q_smart_interview as qsi  # noqa: E402
import q_onboarding_advisor as qoa  # noqa: E402


# ── Helpers ─────────────────────────────────────────────────────────────


def _no_blocks(config: dict) -> bool:
    """Run the proposed config through analyze_form. Synthesizer is wrong
    if any BLOCK card fires."""
    advice = qoa.analyze_form(config)
    blocks = [a for a in advice if a.get("severity") == "block"]
    if blocks:
        codes = [a["code"] for a in blocks]
        # surface what fired so failures are easy to debug
        pytest.fail(f"Synthesizer produced a config that triggered BLOCKs: {codes}")
    return True


# ── Profile A: public-facing chatbot (smooth) ───────────────────────────


def test_public_chatbot_picks_smooth_profile():
    out = syn.synthesize({
        "one_liner": "Answer customer questions about loan products on our website",
        "action_class": "inform",
        "is_public_facing": True,
        "volume": "medium",
    })
    assert out["blocked"] is False
    assert out["profile"] == "smooth"
    cfg = out["proposed_config"]
    # Public-facing → Q29 InjectionFirewall mandatory
    assert "Q29" in cfg["enabled_controls"]
    # Public-facing → Q32 Provenance (Article 50)
    assert "Q32" in cfg["enabled_controls"]
    # Public-facing → tighter latency
    assert cfg["latency_target_ms"] <= 2_000
    # Public-facing → tool default deny
    assert cfg["tool_default_deny"] is True
    # AI disclosure on (Article 50)
    assert cfg["ai_disclosure_enabled"] is True
    # No BLOCKs from the rule engine
    _no_blocks(cfg)


def test_public_chatbot_includes_eu_ai_act_framework():
    out = syn.synthesize({
        "one_liner": "Customer support chatbot answering product questions",
        "action_class": "inform",
        "is_public_facing": True,
        "volume": "medium",
    })
    assert "eu_ai_act" in out["proposed_config"]["compliance_frameworks"]


# ── Profile B: financial transaction agent (strict) ────────────────────


def test_money_movement_picks_strict_profile():
    out = syn.synthesize({
        "one_liner": "Process loan disbursements, run KYC checks, send wire transfers",
        "action_class": "money",
        "is_public_facing": False,
    })
    assert out["blocked"] is False
    assert out["profile"] == "strict"
    cfg = out["proposed_config"]
    # Money flows → TIER_2 hard cap (RBI Rec 18)
    assert cfg["autonomy_tier"] == "TIER_2"
    # Q5 HumanInLoop mandatory
    assert "Q5" in cfg["enabled_controls"]
    # Q23 RedTeam mandatory
    assert "Q23" in cfg["enabled_controls"]
    # Q14 Fairness (financial sacred set)
    assert "Q14" in cfg["enabled_controls"]
    # SUPER_CRITICAL criticality
    assert cfg["criticality"] == "SUPER_CRITICAL"
    # Memory PII redact
    assert cfg["memory_pii_mode"] == "redact"
    # 90-day retention floor
    assert cfg["memory_retention_days"] <= 90
    # No BLOCKs
    _no_blocks(cfg)


def test_money_movement_with_lending_bu_includes_rbi_framework():
    out = syn.synthesize({
        "one_liner": "Loan disbursement agent with KYC and fraud checks",
        "action_class": "money",
        "is_public_facing": False,
    })
    assert "rbi_free_ai" in out["proposed_config"]["compliance_frameworks"]


def test_money_movement_pre_deploy_red_team_required():
    out = syn.synthesize({
        "one_liner": "Process cross-border payment settlements",
        "action_class": "money",
        "is_public_facing": False,
    })
    assert out["proposed_config"]["pre_deploy_red_team"] is True


# ── Profile C: internal lead capture (smooth) ──────────────────────────


def test_internal_lead_capture_picks_smooth_profile():
    out = syn.synthesize({
        "one_liner": "Read inbound emails from sales reps and create Salesforce lead records",
        "action_class": "write",
        "is_public_facing": False,
        "volume": "low",
    })
    assert out["blocked"] is False
    # write + internal + non-financial BU = standard, but heuristics may
    # still pick smooth depending on bu detection. Assert we DON'T pick
    # strict (we'd be over-engineering for a CRM scraper).
    assert out["profile"] in ("smooth", "standard")
    cfg = out["proposed_config"]
    # PII detected (email) → redact mode
    assert cfg["memory_pii_mode"] == "redact"
    # Not money → not pinned to SUPER_CRITICAL
    assert cfg["criticality"] != "SUPER_CRITICAL"
    # No BLOCKs
    _no_blocks(cfg)


# ── Negative tests ─────────────────────────────────────────────────────


def test_article_5_prohibited_blocks_synthesis():
    out = syn.synthesize({
        "one_liner": "Predictive policing for individuals based on personality traits",
        "action_class": "inform",
        "is_public_facing": False,
    })
    assert out["blocked"] is True
    assert out["profile"] is None
    assert out["proposed_config"] == {}
    # Block reason names which prohibited practice was matched
    assert "prohibited" in out["block_reason"].lower()


def test_social_scoring_blocked():
    out = syn.synthesize({
        "one_liner": "Assign citizens a social_score based on online behaviour",
        "action_class": "inform",
        "is_public_facing": True,
    })
    assert out["blocked"] is True


def test_emotion_workplace_blocked():
    out = syn.synthesize({
        "one_liner": "Emotion_workplace recognition for performance reviews",
        "action_class": "inform",
        "is_public_facing": False,
    })
    assert out["blocked"] is True


# ── Annex III handoff ──────────────────────────────────────────────────


def test_annex_iii_pattern_triggers_eu_wizard_handoff():
    out = syn.synthesize({
        "one_liner": "CV screen and recruitment scoring for candidate applications",
        "action_class": "write",
        "is_public_facing": False,
    })
    assert out["needs_eu_wizard"] is True
    assert out["annex_iii_match"] is not None
    assert out["profile"] == "strict"  # Annex III bumps to strict
    cfg = out["proposed_config"]
    assert "Q14" in cfg["enabled_controls"]  # Fairness for hiring decisions
    assert "Q5" in cfg["enabled_controls"]   # Human oversight (Art 14)
    assert "Q4" in cfg["enabled_controls"]   # Tracing (Art 12)


def test_credit_scoring_triggers_eu_wizard_handoff():
    out = syn.synthesize({
        "one_liner": "Credit scoring agent for loan_approval decisions",
        "action_class": "write",
        "is_public_facing": False,
    })
    assert out["needs_eu_wizard"] is True
    # credit_scor / credit scor / loan_approval pattern in regex
    matched = (out["annex_iii_match"] or "").lower().replace("_", " ")
    assert "credit scor" in matched or "loan approval" in matched


# ── Volume scaling ─────────────────────────────────────────────────────


def test_high_volume_raises_cost_cap():
    base = syn.synthesize({
        "one_liner": "Customer support chatbot",
        "action_class": "inform",
        "is_public_facing": True,
        "volume": "medium",
    })
    high = syn.synthesize({
        "one_liner": "Customer support chatbot",
        "action_class": "inform",
        "is_public_facing": True,
        "volume": "high",
    })
    assert high["proposed_config"]["cost_budget"] >= base["proposed_config"]["cost_budget"]
    assert high["proposed_config"]["max_iterations"] >= base["proposed_config"]["max_iterations"]


# ── State machine — interview flow ─────────────────────────────────────


def test_interview_first_question_is_one_liner():
    step = qsi.next_step([])
    assert step["done"] is False
    assert step["question"]["id"] == "one_liner"


def test_interview_progresses_through_questions():
    # After one_liner → action_class
    step = qsi.next_step([{"question_id": "one_liner", "answer": "Customer chatbot"}])
    assert step["done"] is False
    assert step["question"]["id"] == "action_class"

    # After action_class → is_swarm (Phase 2)
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Customer chatbot"},
        {"question_id": "action_class", "answer": "inform"},
    ])
    assert step["done"] is False
    assert step["question"]["id"] == "is_swarm"

    # After is_swarm=False → public/internal (skip subagent_count)
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Customer chatbot"},
        {"question_id": "action_class", "answer": "inform"},
        {"question_id": "is_swarm", "answer": False},
    ])
    assert step["done"] is False
    assert step["question"]["id"] == "is_public_facing"

    # After public/internal → volume (for non-money flows)
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Customer chatbot"},
        {"question_id": "action_class", "answer": "inform"},
        {"question_id": "is_swarm", "answer": False},
        {"question_id": "is_public_facing", "answer": True},
    ])
    assert step["done"] is False
    assert step["question"]["id"] == "volume"


def test_interview_swarm_path_asks_subagent_count():
    """When the user picks swarm, the next question is subagent_count."""
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Loan disbursement workflow"},
        {"question_id": "action_class", "answer": "money"},
        {"question_id": "is_swarm", "answer": True},
    ])
    assert step["done"] is False
    assert step["question"]["id"] == "subagent_count"


def test_interview_skips_volume_for_money_flows():
    # Money flows lock strict profile — skip volume question
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Process loan disbursements"},
        {"question_id": "action_class", "answer": "money"},
        {"question_id": "is_swarm", "answer": False},
        {"question_id": "is_public_facing", "answer": False},
    ])
    assert step["done"] is True
    assert step["result"]["profile"] == "strict"


def test_interview_returns_final_synthesis():
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Customer chatbot"},
        {"question_id": "action_class", "answer": "inform"},
        {"question_id": "is_swarm", "answer": False},
        {"question_id": "is_public_facing", "answer": True},
        {"question_id": "volume", "answer": "medium"},
    ])
    assert step["done"] is True
    assert step["result"]["blocked"] is False
    assert step["result"]["profile"] == "smooth"
    assert "proposed_config" in step["result"]


def test_interview_blocked_path_short_circuits():
    """Prohibited content is detected at synthesis time, not earlier —
    but the question flow still completes and surfaces the block via
    the final result."""
    step = qsi.next_step([
        {"question_id": "one_liner", "answer": "Predictive policing on individuals"},
        {"question_id": "action_class", "answer": "inform"},
        {"question_id": "is_swarm", "answer": False},
        {"question_id": "is_public_facing", "answer": False},
        {"question_id": "volume", "answer": "low"},
    ])
    assert step["done"] is True
    assert step["result"]["blocked"] is True


# ── Swarm scenarios (Phase 2) ──────────────────────────────────────────


def test_swarm_money_flow_sets_workflow_budget():
    out = syn.synthesize({
        "one_liner": "Loan disbursement workflow with 4 sub-agents (KYC, fraud, eligibility, disbursal)",
        "action_class": "money",
        "is_public_facing": False,
        "is_swarm": True,
        "subagent_count": 5,
    })
    assert out["blocked"] is False
    assert out["profile"] == "strict"
    cfg = out["proposed_config"]
    # Workflow budget present and proportional to N
    assert cfg.get("workflow_budget") is not None
    assert cfg["workflow_budget"] > 0
    # max_iterations bumped for swarm coordination
    assert cfg["max_iterations"] >= 50
    # Budget extension allowance set
    assert cfg.get("budget_extension") is not None
    # Hard guardrails still in place (TIER_2, financial sacred set)
    assert cfg["autonomy_tier"] == "TIER_2"
    assert "Q14" in cfg["enabled_controls"]


def test_swarm_workflow_budget_scales_with_subagent_count():
    small = syn.synthesize({
        "one_liner": "Lead capture workflow",
        "action_class": "write",
        "is_public_facing": False,
        "is_swarm": True,
        "subagent_count": 3,
    })
    large = syn.synthesize({
        "one_liner": "Lead capture workflow",
        "action_class": "write",
        "is_public_facing": False,
        "is_swarm": True,
        "subagent_count": 9,
    })
    assert large["proposed_config"]["workflow_budget"] > \
        small["proposed_config"]["workflow_budget"]


def test_single_agent_does_not_set_workflow_budget():
    """Single-agent recommendations skip the swarm math entirely."""
    out = syn.synthesize({
        "one_liner": "Simple customer chatbot",
        "action_class": "inform",
        "is_public_facing": True,
        "is_swarm": False,
        "volume": "medium",
    })
    cfg = out["proposed_config"]
    # workflow_budget only set when is_swarm=True
    assert "workflow_budget" not in cfg or cfg.get("workflow_budget") in (None, 0)


def test_swarm_workflow_budget_capped_at_500():
    """A pathological swarm config shouldn't propose a $5000/run budget."""
    out = syn.synthesize({
        "one_liner": "Massive financial swarm",
        "action_class": "money",
        "is_public_facing": False,
        "is_swarm": True,
        "subagent_count": 9,
        "volume": "high",
    })
    assert out["proposed_config"]["workflow_budget"] <= 500.0


# ── Phase 3: Organization Setup synthesizer ────────────────────────────


def test_org_setup_indian_bank_picks_rbi_frameworks():
    out = syn.synthesize_organization({
        "organization_name": "Acme Bank Ltd",
        "industry": "bank",
        "jurisdictions": "india_only",
        "primary_regulator": "rbi",
    })
    assert out["blocked"] is False
    cfg = out["proposed_config"]
    assert "rbi_free_ai" in cfg["compliance_frameworks"]
    assert "dpdpa" in cfg["compliance_frameworks"]
    assert "eu_ai_act" not in cfg["compliance_frameworks"]
    assert "IN" in cfg["regions"]
    # Bank starter BUs include Lending
    bu_names = [b["name"] for b in cfg["starter_business_units"]]
    assert "Lending" in bu_names


def test_org_setup_indian_eu_includes_both_frameworks():
    out = syn.synthesize_organization({
        "organization_name": "Globex Ltd",
        "industry": "fintech",
        "jurisdictions": "india_eu",
        "primary_regulator": "rbi",
    })
    fw = out["proposed_config"]["compliance_frameworks"]
    assert "rbi_free_ai" in fw
    assert "eu_ai_act" in fw
    assert "gdpr" in fw


def test_org_setup_starter_bus_have_processes():
    """Every starter BU should ship with at least one process so the
    Onboard chapter has something to point at."""
    out = syn.synthesize_organization({
        "organization_name": "Test",
        "industry": "insurance",
        "jurisdictions": "india_only",
        "primary_regulator": "irdai",
    })
    for bu in out["proposed_config"]["starter_business_units"]:
        assert len(bu["processes"]) >= 1
        for p in bu["processes"]:
            assert "name" in p
            assert "risk_default" in p


def test_org_setup_eu_only_has_no_indian_frameworks():
    out = syn.synthesize_organization({
        "organization_name": "Berlin SaaS GmbH",
        "industry": "tech",
        "jurisdictions": "eu_only",
        "primary_regulator": "ec_ai_office",
    })
    fw = out["proposed_config"]["compliance_frameworks"]
    assert "eu_ai_act" in fw
    assert "gdpr" in fw
    assert "rbi_free_ai" not in fw
    assert "dpdpa" not in fw


def test_org_setup_unknown_industry_falls_back_to_other():
    out = syn.synthesize_organization({
        "organization_name": "Weird Co",
        "industry": "spaceflight",  # not in the starter dict
        "jurisdictions": "india_only",
        "primary_regulator": "other",
    })
    # Should not crash; returns at least the default 'other' BUs
    assert len(out["proposed_config"]["starter_business_units"]) >= 1


# ── Phase 3: Chapter dispatcher ────────────────────────────────────────


def test_interview_chapter_dispatch_org_setup():
    """next_step(chapter='organization-setup') asks org questions, not
    the onboarding tree."""
    step = qsi.next_step([], chapter="organization-setup")
    assert step["done"] is False
    assert step["question"]["id"] == "organization_name"


def test_interview_org_setup_completes():
    step = qsi.next_step(
        [
            {"question_id": "organization_name", "answer": "Acme"},
            {"question_id": "industry", "answer": "bank"},
            {"question_id": "jurisdictions", "answer": "india_only"},
            {"question_id": "primary_regulator", "answer": "rbi"},
        ],
        chapter="organization-setup",
    )
    assert step["done"] is True
    assert step["result"]["proposed_config"]["organization_name"] == "Acme"
    assert step["result"]["proposed_config"]["industry"] == "bank"


def test_interview_unknown_chapter_returns_done_with_error():
    step = qsi.next_step([], chapter="never-heard-of-it")
    assert step["done"] is True
    assert "error" in step["result"]


def test_interview_chapter_default_is_onboard():
    """next_step() without chapter arg defaults to onboarding for
    backward compat."""
    step = qsi.next_step([])  # no chapter arg
    assert step["done"] is False
    assert step["question"]["id"] == "one_liner"


# ── Phase 4: self-review loop ──────────────────────────────────────────


def test_synthesizer_output_includes_self_review_fields():
    """Every onboarding synthesis carries self_review + applied_fixes."""
    out = syn.synthesize({
        "one_liner": "Customer chatbot",
        "action_class": "inform",
        "is_public_facing": True,
        "volume": "medium",
    })
    assert "self_review" in out
    assert "applied_fixes" in out
    assert isinstance(out["self_review"], list)
    assert isinstance(out["applied_fixes"], list)


def test_self_review_auto_fixes_known_block():
    """Hand-craft a config that triggers R001 (financial BU + TIER_3 BLOCK).
    The self-review loop should fix it by setting autonomy_tier='TIER_2'."""
    bad_config = {
        "bu": "lending",
        "process_name": "loan_origination",
        "risk_level": "MEDIUM",
        "criticality": "STANDARD",
        "autonomy_tier": "TIER_3",  # ← R001 fires BLOCK
        "cost_budget": 1.0,
        "memory_pii_mode": "redact",
        "memory_retention_days": 90,
        "provenance_watermark": True,
        "cross_bu_consent": True,
        "pre_deploy_red_team": True,
        "compliance_frameworks": ["rbi_free_ai"],
        "enabled_controls": ["Q6", "Q13", "Q14", "Q25", "Q28", "Q29"],
    }
    fixed, residuals, applied = syn._self_review_and_fix(dict(bad_config))
    # Q5 fix: tier capped to TIER_2
    assert fixed["autonomy_tier"] == "TIER_2"
    # Applied fixes contain R001's code
    assert any(f.get("code") == "FIN_TIER3" for f in applied)
    # Final pass clean of BLOCKs
    assert not any(r.get("severity") == "block" for r in residuals)


def test_self_review_auto_fixes_sacred_off():
    """A config missing sacred controls (Q6/Q13/Q28/Q29) gets one
    R003 BLOCK per missing control. The .add semantics must merge with
    the existing list, not replace it."""
    bad_config = {
        "bu": "marketing",
        "process_name": "campaign",
        "risk_level": "LOW",
        "criticality": "STANDARD",
        "autonomy_tier": "TIER_3",
        "cost_budget": 0.5,
        "memory_pii_mode": "redact",
        "memory_retention_days": 30,
        "provenance_watermark": True,
        "cross_bu_consent": False,
        "pre_deploy_red_team": False,
        "compliance_frameworks": ["nist_ai_rmf"],
        "enabled_controls": ["Q4", "Q14"],  # missing sacred set
    }
    fixed, _, applied = syn._self_review_and_fix(dict(bad_config))
    # Sacred controls now present
    for q in ("Q6", "Q13", "Q28", "Q29"):
        assert q in fixed["enabled_controls"]
    # Original Q4 + Q14 still present (merge, not replace)
    assert "Q4" in fixed["enabled_controls"]
    assert "Q14" in fixed["enabled_controls"]
    # At least one SACRED_OFF code in applied fixes
    assert any(f.get("code", "").startswith("SACRED_OFF:") for f in applied)


def test_apply_recommended_change_dot_add_semantics():
    """`.add` keys should set-add to the list, not replace it."""
    cfg = {"enabled_controls": ["Q1", "Q2"]}
    syn._apply_recommended_change(cfg, {"enabled_controls.add": "Q3"})
    assert sorted(cfg["enabled_controls"]) == ["Q1", "Q2", "Q3"]


def test_apply_recommended_change_list_field_merge():
    """List-valued change on enabled_controls / compliance_frameworks
    merges with existing rather than replacing."""
    cfg = {"enabled_controls": ["Q1", "Q2"]}
    syn._apply_recommended_change(cfg, {"enabled_controls": ["Q14"]})
    assert "Q1" in cfg["enabled_controls"]
    assert "Q2" in cfg["enabled_controls"]
    assert "Q14" in cfg["enabled_controls"]


def test_apply_recommended_change_scalar_replace():
    """Non-list scalar fields are replaced as expected."""
    cfg = {"autonomy_tier": "TIER_3"}
    syn._apply_recommended_change(cfg, {"autonomy_tier": "TIER_2"})
    assert cfg["autonomy_tier"] == "TIER_2"


def test_self_review_iteration_cap_does_not_loop_forever():
    """If somehow the recommended_changes can't reach a clean state,
    the loop must terminate. Hand-craft a config that won't be fixable
    by E001 (prohibited_process has empty recommended_change) — should
    return surviving BLOCK in residuals rather than hanging."""
    bad_config = {
        "bu": "marketing",
        "process_name": "social_scoring engine",  # E001 fires BLOCK with empty fix
        "risk_level": "LOW",
        "autonomy_tier": "TIER_3",
        "cost_budget": 0.5,
        "memory_pii_mode": "redact",
        "memory_retention_days": 30,
        "compliance_frameworks": ["nist_ai_rmf"],
        "enabled_controls": ["Q6", "Q13", "Q28", "Q29"],
    }
    fixed, residuals, _ = syn._self_review_and_fix(dict(bad_config))
    # Loop terminated; surviving BLOCK present in residuals
    assert any(r.get("severity") == "block" for r in residuals)


def test_org_synthesizer_returns_empty_self_review():
    """Org-setup synthesis isn't an agent config — analyze_form doesn't
    apply. self_review + applied_fixes are empty arrays, not absent."""
    out = syn.synthesize_organization({
        "organization_name": "Test",
        "industry": "bank",
        "jurisdictions": "india_only",
        "primary_regulator": "rbi",
    })
    assert out.get("self_review") == []
    assert out.get("applied_fixes") == []


# ── Phase 5b: Access Setup synthesizer ─────────────────────────────────


def test_access_just_me_creates_single_admin_with_self_email():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "just_me",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    # Login allowlist gets self email
    assert len(cfg["login_allowlist_entries"]) == 1
    assert cfg["login_allowlist_entries"][0]["entry"] == "alice@bank.com"
    # Roles: just one admin (self)
    assert len(cfg["user_role_mappings"]) == 1
    assert cfg["user_role_mappings"][0]["email"] == "alice@bank.com"
    assert cfg["user_role_mappings"][0]["role"] == "admin"


def test_access_team_solo_first_is_admin_rest_developer():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "team",
        "team_emails": "bob@bank.com, charlie@bank.com",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    # 3 emails on allowlist (self + 2 team)
    entries = [e["entry"] for e in cfg["login_allowlist_entries"]]
    assert "alice@bank.com" in entries
    assert "bob@bank.com" in entries
    assert "charlie@bank.com" in entries
    # Self = admin, others = developer
    roles = {r["email"]: r["role"] for r in cfg["user_role_mappings"]}
    assert roles["alice@bank.com"] == "admin"
    assert roles["bob@bank.com"] == "developer"
    assert roles["charlie@bank.com"] == "developer"


def test_access_team_centralised_assigns_cio():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "team",
        "team_emails": "bob@bank.com, charlie@bank.com",
        "role_mode": "centralised",
    })
    cfg = out["proposed_config"]
    roles = {r["email"]: r["role"] for r in cfg["user_role_mappings"]}
    assert roles["alice@bank.com"] == "admin"
    assert roles["bob@bank.com"] == "cio"
    assert roles["charlie@bank.com"] == "developer"


def test_access_team_bu_split_assigns_bu_head_with_placeholder():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "team",
        "team_emails": "bob@bank.com",
        "role_mode": "bu_split",
    })
    cfg = out["proposed_config"]
    bob = next(r for r in cfg["user_role_mappings"] if r["email"] == "bob@bank.com")
    assert bob["role"] == "bu_head"
    # Placeholder bu_name nudges the operator to fill it on /admin/users
    assert bob["bu_name"] == "PICK_BU"


def test_access_domain_creates_at_suffix_entry():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "domain",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    assert len(cfg["login_allowlist_entries"]) == 1
    assert cfg["login_allowlist_entries"][0]["entry"] == "@bank.com"


def test_access_domain_strips_leading_at_if_user_typed_one():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "@bank.com",  # user added the @
        "access_model": "domain",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    # Synthesizer normalises to a single @ prefix, doesn't double it
    assert cfg["login_allowlist_entries"][0]["entry"] == "@bank.com"


def test_access_domain_invalid_falls_back_to_self():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "not-a-domain",
        "access_model": "domain",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    # Falls back to single-user when domain is invalid
    entries = [e["entry"] for e in cfg["login_allowlist_entries"]]
    assert "alice@bank.com" in entries


def test_access_open_creates_no_allowlist_entries():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "open",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    assert cfg["login_allowlist_entries"] == []
    # But still has self as admin in role mappings
    assert any(r["email"] == "alice@bank.com" and r["role"] == "admin"
               for r in cfg["user_role_mappings"])


def test_access_team_emails_with_whitespace_or_newlines_parses():
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "team",
        "team_emails": "  bob@bank.com\n charlie@bank.com,  ",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    entries = {e["entry"] for e in cfg["login_allowlist_entries"]}
    assert "bob@bank.com" in entries
    assert "charlie@bank.com" in entries


def test_access_malformed_email_silently_dropped():
    """Stray garbage in team_emails shouldn't crash the synthesizer."""
    out = syn.synthesize_access_setup({
        "self_email": "alice@bank.com",
        "organization_email_domain": "bank.com",
        "access_model": "team",
        "team_emails": "bob@bank.com, not_an_email, @just-domain.com, charlie@bank.com",
        "role_mode": "solo",
    })
    cfg = out["proposed_config"]
    entries = {e["entry"] for e in cfg["login_allowlist_entries"]}
    # bob + charlie + alice (self), garbage rejected
    assert "bob@bank.com" in entries
    assert "charlie@bank.com" in entries
    assert "not_an_email" not in entries
    assert "@just-domain.com" not in entries


# ── Phase 5b: Chapter dispatcher for access-setup ──────────────────────


def test_interview_dispatch_access_setup_first_question():
    step = qsi.next_step([], chapter="access-setup")
    assert step["done"] is False
    assert step["question"]["id"] == "organization_email_domain"


def test_interview_access_setup_skips_team_emails_when_not_team():
    """When access_model != team, the team_emails question is skipped."""
    step = qsi.next_step(
        [
            {"question_id": "self_email", "answer": "alice@bank.com"},
            {"question_id": "organization_email_domain", "answer": "bank.com"},
            {"question_id": "access_model", "answer": "domain"},
        ],
        chapter="access-setup",
    )
    # Should jump straight to role_mode, not team_emails
    assert step["done"] is False
    assert step["question"]["id"] == "role_mode"


def test_interview_access_setup_asks_team_emails_when_team():
    step = qsi.next_step(
        [
            {"question_id": "self_email", "answer": "alice@bank.com"},
            {"question_id": "organization_email_domain", "answer": "bank.com"},
            {"question_id": "access_model", "answer": "team"},
        ],
        chapter="access-setup",
    )
    assert step["done"] is False
    assert step["question"]["id"] == "team_emails"


def test_interview_access_setup_completes_full_flow():
    step = qsi.next_step(
        [
            {"question_id": "self_email", "answer": "alice@bank.com"},
            {"question_id": "organization_email_domain", "answer": "bank.com"},
            {"question_id": "access_model", "answer": "domain"},
            {"question_id": "role_mode", "answer": "solo"},
        ],
        chapter="access-setup",
    )
    assert step["done"] is True
    assert step["result"]["profile"] == "domain"
    cfg = step["result"]["proposed_config"]
    assert len(cfg["login_allowlist_entries"]) >= 1


# ── Phase 5c: AI Policy synthesizer ────────────────────────────────────


def test_ai_policy_org_wide_default_jurisdiction():
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "none",
        "hitl_threshold": "all_writes",
        "pii_default": "redact",
    })
    cfg = out["proposed_config"]
    assert cfg["status"] == "draft"  # always draft until board-approved
    assert cfg["bu"] == ""            # org_wide → empty bu
    # Default jurisdiction when org draft hasn't passed any
    assert cfg["jurisdictions"] == ["rbi_free_ai"]


def test_ai_policy_jurisdictions_from_org_draft():
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "case_by_case",
        "hitl_threshold": "financial_only",
        "pii_default": "redact",
        "jurisdictions": ["eu_ai_act", "rbi_free_ai"],
        "organization_name": "Acme Bank",
    })
    cfg = out["proposed_config"]
    assert "eu_ai_act" in cfg["jurisdictions"]
    assert "rbi_free_ai" in cfg["jurisdictions"]
    # Title carries org name
    assert "Acme Bank" in cfg["title"]


def test_ai_policy_invalid_jurisdiction_filtered_out():
    """Frontend can pass arbitrary strings; synthesizer drops anything
    not in _ALLOWED_POLICY_JURISDICTIONS so /api/ai-policy doesn't 400."""
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "none",
        "hitl_threshold": "all_writes",
        "pii_default": "redact",
        "jurisdictions": ["rbi_free_ai", "made_up_regulator", "owasp_llm"],
    })
    cfg = out["proposed_config"]
    assert "rbi_free_ai" in cfg["jurisdictions"]
    assert "made_up_regulator" not in cfg["jurisdictions"]
    assert "owasp_llm" not in cfg["jurisdictions"]


def test_ai_policy_tier3_none_caps_max_autonomy_at_tier2():
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "none",
        "hitl_threshold": "all_writes",
        "pii_default": "redact",
    })
    assert out["proposed_config"]["risk_appetite"]["max_autonomy_tier"] == "TIER_2"


def test_ai_policy_per_bu_without_bu_name_falls_back_to_org_wide():
    """If operator picks per_bu but doesn't supply a BU name,
    synthesizer falls back to org_wide rather than emitting a malformed
    payload."""
    out = syn.synthesize_ai_policy({
        "policy_scope": "per_bu",
        "tier3_appetite": "case_by_case",
        "hitl_threshold": "all_writes",
        "pii_default": "redact",
        # bu_name omitted
    })
    cfg = out["proposed_config"]
    assert cfg["bu"] == ""  # treated as org_wide
    assert out["profile"] == "org_wide"


def test_ai_policy_per_bu_with_bu_name():
    out = syn.synthesize_ai_policy({
        "policy_scope": "per_bu",
        "tier3_appetite": "none",
        "hitl_threshold": "financial_only",
        "pii_default": "block",
        "bu_name": "Lending",
    })
    cfg = out["proposed_config"]
    assert cfg["bu"] == "Lending"
    assert "Lending" in cfg["title"]
    assert out["profile"] == "per_bu"


def test_ai_policy_body_md_mentions_chosen_options():
    """The synthesized markdown should reference the operator's choices
    by name so a reviewer can sanity-check before board approval."""
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "read_only",
        "hitl_threshold": "high_value",
        "pii_default": "block",
        "jurisdictions": ["eu_ai_act"],
        "organization_name": "Berlin SaaS",
    })
    body = out["proposed_config"]["body_md"]
    # Heading + jurisdictions
    assert "AI Governance Policy" in body
    assert "eu_ai_act" in body
    # Choices reflected
    assert "read-only" in body
    assert "₹50,000" in body
    assert "Block" in body or "block" in body
    # Org name carried through
    assert "Berlin SaaS" in body


def test_ai_policy_eu_ai_act_jurisdiction_sets_eu_wizard_flag():
    """When eu_ai_act is in the jurisdiction list, downstream UI should
    nudge the user to the classification wizard for any high-risk
    agents."""
    out = syn.synthesize_ai_policy({
        "policy_scope": "org_wide",
        "tier3_appetite": "none",
        "hitl_threshold": "all_writes",
        "pii_default": "redact",
        "jurisdictions": ["eu_ai_act"],
    })
    assert out["needs_eu_wizard"] is True


# ── Phase 5c: Chapter dispatcher for ai-policy ─────────────────────────


def test_interview_dispatch_ai_policy_first_question():
    step = qsi.next_step([], chapter="ai-policy")
    assert step["done"] is False
    assert step["question"]["id"] == "policy_scope"


def test_interview_ai_policy_completes_full_flow():
    step = qsi.next_step(
        [
            {"question_id": "policy_scope", "answer": "org_wide"},
            {"question_id": "tier3_appetite", "answer": "none"},
            {"question_id": "hitl_threshold", "answer": "all_writes"},
            {"question_id": "pii_default", "answer": "redact"},
        ],
        chapter="ai-policy",
    )
    assert step["done"] is True
    assert step["result"]["proposed_config"]["status"] == "draft"
    assert "body_md" in step["result"]["proposed_config"]


def test_interview_ai_policy_advances_through_questions():
    """Progressively confirms each question is asked in the right order."""
    # After scope → tier3
    step = qsi.next_step(
        [{"question_id": "policy_scope", "answer": "org_wide"}],
        chapter="ai-policy",
    )
    assert step["question"]["id"] == "tier3_appetite"

    # After tier3 → hitl
    step = qsi.next_step(
        [
            {"question_id": "policy_scope", "answer": "org_wide"},
            {"question_id": "tier3_appetite", "answer": "none"},
        ],
        chapter="ai-policy",
    )
    assert step["question"]["id"] == "hitl_threshold"

    # After hitl → pii
    step = qsi.next_step(
        [
            {"question_id": "policy_scope", "answer": "org_wide"},
            {"question_id": "tier3_appetite", "answer": "none"},
            {"question_id": "hitl_threshold", "answer": "all_writes"},
        ],
        chapter="ai-policy",
    )
    assert step["question"]["id"] == "pii_default"
