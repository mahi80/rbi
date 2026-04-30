"""v59.0 — Q onboarding advisor test gates.

Pure-function tests over the 10 rules in ``q_onboarding_advisor`` plus the
public ``analyze_form`` orchestration. The endpoint wrapper in ``app.py``
is exercised by a live smoke test on deploy — its only logic beyond
``analyze_form`` is one ``AuditModel`` insert, deliberately kept thin.

Coverage map (one or more tests per rule):
  R001 FIN_TIER3            → test_r001_*
  R002 TXN_LOW              → test_r002_*
  R003 SACRED_OFF           → test_r003_*
  R004 NO_FRAMEWORK         → test_r004_*
  R005 LOW_BUDGET_FIN       → test_r005_*
  R006 PII_ALLOW_FIN        → test_r006_*
  R007 EU_NO_WATERMARK      → test_r007_*
  R008 NO_CROSSBU_CONSENT   → test_r008_*
  R009 CRIT_NO_REDTEAM      → test_r009_*
  R010 LONG_RETENTION_PII   → test_r010_*
  + analyze_form composition / ack / sort / empty-snapshot
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import q_onboarding_advisor as qoa  # noqa: E402
import mascot_control_advisor as advisor  # noqa: E402


# ── Helpers ─────────────────────────────────────────────────────────────

def _financial_snapshot(**overrides):
    """Default = a sane financial-BU TIER_2 onboarding snapshot. Each test
    overrides only what it's testing."""
    base = {
        "bu": "lending",
        "process_name": "loan-origination",
        "risk_level": "MEDIUM",
        "criticality": "STANDARD",
        "autonomy_tier": "TIER_2",
        "cost_budget": 1.0,
        "memory_pii_mode": "redact",
        "memory_retention_days": 90,
        "provenance_watermark": True,
        "cross_bu_consent": True,
        "pre_deploy_red_team": True,
        "compliance_frameworks": ["rbi_free_ai"],
        "enabled_controls": ["Q6", "Q13", "Q14", "Q25", "Q28", "Q29"],
    }
    base.update(overrides)
    return base


def _codes(advice_list):
    return [a["code"] for a in advice_list]


# ── R001: FIN_TIER3 ─────────────────────────────────────────────────────

def test_r001_financial_tier3_blocks():
    snap = _financial_snapshot(autonomy_tier="TIER_3")
    out = qoa.r001_financial_tier3(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_BLOCK
    assert out[0]["code"] == "FIN_TIER3"
    assert out[0]["recommended_change"] == {"autonomy_tier": "TIER_2"}
    assert out[0]["evidence"]["bu"] == "lending"


def test_r001_non_financial_tier3_allowed():
    snap = _financial_snapshot(bu="marketing", autonomy_tier="TIER_3")
    assert qoa.r001_financial_tier3(snap) == []


def test_r001_financial_tier2_allowed():
    snap = _financial_snapshot(autonomy_tier="TIER_2")
    assert qoa.r001_financial_tier3(snap) == []


# ── R002: TXN_LOW ───────────────────────────────────────────────────────

@pytest.mark.parametrize("process", [
    "transaction-monitoring", "PAYMENT-Reconciliation",
    "loan-disbursement-engine", "wire-transfer", "trade-settlement",
])
def test_r002_low_risk_transaction_class_warns(process):
    snap = _financial_snapshot(risk_level="LOW", process_name=process)
    out = qoa.r002_transaction_low_risk(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_WARN
    assert out[0]["code"] == "TXN_LOW"


def test_r002_medium_risk_transaction_clean():
    snap = _financial_snapshot(risk_level="MEDIUM", process_name="payment-rec")
    assert qoa.r002_transaction_low_risk(snap) == []


def test_r002_low_risk_non_transaction_clean():
    snap = _financial_snapshot(risk_level="LOW", process_name="dashboard-summary")
    assert qoa.r002_transaction_low_risk(snap) == []


def test_r002_does_not_match_substring_transmission():
    """Word-boundary regex — 'transmission' must NOT trigger 'transaction'."""
    snap = _financial_snapshot(risk_level="LOW", process_name="data-transmission")
    assert qoa.r002_transaction_low_risk(snap) == []


# ── R003: SACRED_OFF ────────────────────────────────────────────────────

def test_r003_q25_no_longer_sacred():
    """2026-04-27 fix: Q25 PIIScanner was removed from _SACRED_CONTROLS
    because it's a reserved slot in the frontend (no checkbox to toggle).
    Sending the legacy enabled_controls list (no Q25) should NOT fire a
    SACRED_OFF:Q25 BLOCK any more."""
    snap = _financial_snapshot(enabled_controls=["Q6", "Q13", "Q14", "Q28", "Q29"])
    out = qoa.r003_sacred_unchecked(snap)
    codes = _codes(out)
    assert "SACRED_OFF:Q25" not in codes
    # And the non-Q25 sacred set is fully covered → zero blocks.
    assert out == [], f"expected no blocks, got {codes}"


def test_r003_missing_q14_blocks_only_on_financial():
    """Q14 is sacred on financial BU but relaxable elsewhere."""
    fin = _financial_snapshot(enabled_controls=["Q6", "Q13", "Q28", "Q29"])
    fin_codes = _codes(qoa.r003_sacred_unchecked(fin))
    assert "SACRED_OFF:Q14" in fin_codes

    nonfin = _financial_snapshot(bu="marketing",
                                 enabled_controls=["Q6", "Q13", "Q28", "Q29"])
    nonfin_codes = _codes(qoa.r003_sacred_unchecked(nonfin))
    assert "SACRED_OFF:Q14" not in nonfin_codes


def test_r003_one_card_per_missing_sacred():
    snap = _financial_snapshot(enabled_controls=["Q1"])  # only Q1; everything sacred missing
    codes = _codes(qoa.r003_sacred_unchecked(snap))
    # Q25 removed from sacred 2026-04-27 (see test_r003_q25_no_longer_sacred).
    expected = {f"SACRED_OFF:{c}" for c in {"Q6", "Q13", "Q14", "Q28", "Q29"}}
    assert set(codes) == expected


def test_r003_form_default_enabled_controls_passes_sacred_check():
    """The form sends ALL_CONTROL_IDS + ALWAYS_ON_CONTROLS in
    enabled_controls. With Q6 always-on now included, the financial-BU
    sacred check should pass with zero BLOCKs at form load."""
    # Mirror what OnboardAgent.tsx ENABLED_CONTROLS_INITIAL_VALUE sends.
    # The 30 toggleables + the 2 always-on (Q6, Q15).
    toggleables = [
        "Q1", "Q2", "Q3", "Q4", "Q5", "Q7", "Q8", "Q9", "Q10", "Q11",
        "Q12", "Q13", "Q14", "Q15", "Q16", "Q17", "Q18", "Q19", "Q21",
        "Q22", "Q23", "Q24", "Q28", "Q29", "Q30", "Q31", "Q32", "Q33",
        "Q34", "Q35",
    ]
    always_on = ["Q6", "Q15"]
    # NB: Q15 is in CONTROL_GROUPS' Compliance & Audit AND in ALWAYS_ON
    # — duplicates are fine for the sacred-set diff.
    snap = _financial_snapshot(enabled_controls=toggleables + always_on)
    out = qoa.r003_sacred_unchecked(snap)
    assert out == [], (
        f"form's default enabled_controls should yield zero sacred-off "
        f"BLOCKs, got {_codes(out)}"
    )


def test_r003_empty_enabled_controls_skipped():
    """Empty list = form not yet filled; don't fire sacred-off across the board."""
    snap = _financial_snapshot(enabled_controls=[])
    assert qoa.r003_sacred_unchecked(snap) == []


# ── R004: NO_FRAMEWORK ──────────────────────────────────────────────────

def test_r004_no_framework_warns_with_rbi_for_financial():
    snap = _financial_snapshot(compliance_frameworks=[])
    out = qoa.r004_no_compliance_framework(snap)
    assert len(out) == 1
    assert out[0]["recommended_change"]["compliance_frameworks"] == ["rbi_free_ai"]


def test_r004_no_framework_warns_with_nist_for_non_financial():
    snap = _financial_snapshot(bu="marketing", compliance_frameworks=[])
    out = qoa.r004_no_compliance_framework(snap)
    assert out[0]["recommended_change"]["compliance_frameworks"] == ["nist_ai_rmf"]


def test_r004_with_framework_clean():
    snap = _financial_snapshot(compliance_frameworks=["rbi_free_ai"])
    assert qoa.r004_no_compliance_framework(snap) == []


# ── R005: LOW_BUDGET_FIN ────────────────────────────────────────────────

def test_r005_low_budget_financial_tier2_warns():
    snap = _financial_snapshot(cost_budget=0.05)
    out = qoa.r005_low_budget_financial(snap)
    assert len(out) == 1
    assert out[0]["recommended_change"] == {"cost_budget": 0.50}


def test_r005_low_budget_tier1_skipped():
    snap = _financial_snapshot(autonomy_tier="TIER_1", cost_budget=0.05)
    assert qoa.r005_low_budget_financial(snap) == []


def test_r005_adequate_budget_clean():
    snap = _financial_snapshot(cost_budget=0.50)
    assert qoa.r005_low_budget_financial(snap) == []


def test_r005_non_financial_skipped():
    snap = _financial_snapshot(bu="marketing", cost_budget=0.05)
    assert qoa.r005_low_budget_financial(snap) == []


# ── R006: PII_ALLOW_FIN ─────────────────────────────────────────────────

def test_r006_pii_allow_financial_blocks():
    snap = _financial_snapshot(memory_pii_mode="allow")
    out = qoa.r006_pii_allow_financial(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_BLOCK


def test_r006_pii_redact_clean():
    snap = _financial_snapshot(memory_pii_mode="redact")
    assert qoa.r006_pii_allow_financial(snap) == []


def test_r006_pii_allow_marketing_clean():
    """memory_pii_mode='allow' is a WARN concern outside financial BUs but
    not blocked at this layer (no rule covers it currently — would be a
    future R011)."""
    snap = _financial_snapshot(bu="marketing", memory_pii_mode="allow")
    assert qoa.r006_pii_allow_financial(snap) == []


# ── R007: EU_NO_WATERMARK ───────────────────────────────────────────────

def test_r007_eu_act_without_watermark_warns():
    snap = _financial_snapshot(
        compliance_frameworks=["eu_ai_act"], provenance_watermark=False)
    out = qoa.r007_eu_no_watermark(snap)
    assert len(out) == 1
    assert out[0]["recommended_change"] == {"provenance_watermark": True}


def test_r007_eu_act_with_watermark_clean():
    snap = _financial_snapshot(
        compliance_frameworks=["eu_ai_act"], provenance_watermark=True)
    assert qoa.r007_eu_no_watermark(snap) == []


def test_r007_no_eu_act_no_warning():
    snap = _financial_snapshot(
        compliance_frameworks=["rbi_free_ai"], provenance_watermark=False)
    assert qoa.r007_eu_no_watermark(snap) == []


# ── R008: NO_CROSSBU_CONSENT ────────────────────────────────────────────

def test_r008_financial_no_consent_warns():
    snap = _financial_snapshot(cross_bu_consent=False)
    out = qoa.r008_no_crossbu_consent(snap)
    assert len(out) == 1
    assert out[0]["recommended_change"] == {"cross_bu_consent": True}


def test_r008_financial_with_consent_clean():
    snap = _financial_snapshot(cross_bu_consent=True)
    assert qoa.r008_no_crossbu_consent(snap) == []


def test_r008_marketing_no_consent_skipped():
    snap = _financial_snapshot(bu="marketing", cross_bu_consent=False)
    assert qoa.r008_no_crossbu_consent(snap) == []


# ── R009: CRIT_NO_REDTEAM ───────────────────────────────────────────────

@pytest.mark.parametrize("crit", ["CRITICAL", "SUPER_CRITICAL"])
def test_r009_critical_no_redteam_warns(crit):
    snap = _financial_snapshot(criticality=crit, pre_deploy_red_team=False)
    out = qoa.r009_critical_no_redteam(snap)
    assert len(out) == 1
    assert out[0]["recommended_change"] == {"pre_deploy_red_team": True}


def test_r009_standard_no_redteam_clean():
    snap = _financial_snapshot(criticality="STANDARD", pre_deploy_red_team=False)
    assert qoa.r009_critical_no_redteam(snap) == []


def test_r009_critical_with_redteam_clean():
    snap = _financial_snapshot(criticality="CRITICAL", pre_deploy_red_team=True)
    assert qoa.r009_critical_no_redteam(snap) == []


# ── R010: LONG_RETENTION_PII ────────────────────────────────────────────

def test_r010_financial_long_retention_info():
    snap = _financial_snapshot(memory_retention_days=180)
    out = qoa.r010_long_retention_pii(snap)
    assert len(out) == 1
    assert out[0]["severity"] == qoa.SEVERITY_INFO


def test_r010_financial_at_floor_clean():
    snap = _financial_snapshot(memory_retention_days=90)
    assert qoa.r010_long_retention_pii(snap) == []


def test_r010_marketing_long_retention_skipped():
    snap = _financial_snapshot(bu="marketing", memory_retention_days=365)
    assert qoa.r010_long_retention_pii(snap) == []


# ── analyze_form composition ────────────────────────────────────────────

def test_analyze_form_clean_snapshot_zero_advice():
    """A well-formed financial-TIER_2 snapshot with all guards on returns []."""
    advice = qoa.analyze_form(_financial_snapshot())
    assert advice == [], f"clean snapshot fired: {_codes(advice)}"


def test_analyze_form_severity_sort_blocks_first():
    """Mixed snapshot → blocks come before warns come before infos."""
    snap = _financial_snapshot(
        autonomy_tier="TIER_3",                  # block (R001)
        cost_budget=0.05,                        # warn (R005)
        memory_retention_days=180,               # info (R010)
    )
    advice = qoa.analyze_form(snap)
    severities = [a["severity"] for a in advice]
    assert severities == sorted(severities, key={"block": 0, "warn": 1, "info": 2}.get)


def test_analyze_form_ack_codes_filter():
    """Ack'd codes don't reappear on next call."""
    snap = _financial_snapshot(autonomy_tier="TIER_3")
    full = qoa.analyze_form(snap)
    assert any(a["code"] == "FIN_TIER3" for a in full)
    filtered = qoa.analyze_form(snap, ack_codes={"FIN_TIER3"})
    assert all(a["code"] != "FIN_TIER3" for a in filtered)


def test_analyze_form_empty_snapshot_no_crash():
    """An empty snapshot (form just opened) returns [] without crashing."""
    advice = qoa.analyze_form({})
    # Empty enabled_controls skips R003; everything else needs fields not present.
    # Only R004 (no compliance_frameworks) might fire — but BU is empty so
    # _is_financial_bu returns False and it recommends nist_ai_rmf.
    assert all(a.get("severity") in (qoa.SEVERITY_WARN, qoa.SEVERITY_INFO) for a in advice)
    # No blocks on a blank snapshot — operator hasn't asserted anything wrong yet.
    assert not qoa.has_blocking_advice(advice)


def test_has_blocking_advice_helper():
    block_card = qoa.Advice(severity=qoa.SEVERITY_BLOCK, code="X")
    warn_card = qoa.Advice(severity=qoa.SEVERITY_WARN, code="Y")
    assert qoa.has_blocking_advice([block_card, warn_card]) is True
    assert qoa.has_blocking_advice([warn_card]) is False
    assert qoa.has_blocking_advice([]) is False


def test_rules_registry_matches_module_functions():
    """RULES list must contain exactly the r001-r010 + e001-e006 callables in order.

    e001-e006 are the EU AI Act Compliance Pack onboarding rules (Sprint 1).
    Tests for those rules live in test_eu_ai_act.py.
    """
    expected = [
        qoa.r001_financial_tier3, qoa.r002_transaction_low_risk,
        qoa.r003_sacred_unchecked, qoa.r004_no_compliance_framework,
        qoa.r005_low_budget_financial, qoa.r006_pii_allow_financial,
        qoa.r007_eu_no_watermark, qoa.r008_no_crossbu_consent,
        qoa.r009_critical_no_redteam, qoa.r010_long_retention_pii,
        qoa.e001_prohibited_process, qoa.e002_annex_iii_unclassified,
        qoa.e003_high_risk_no_fairness, qoa.e004_high_risk_no_human_oversight,
        qoa.e005_high_risk_no_tracing, qoa.e006_generative_no_transparency,
    ]
    assert qoa.RULES == expected


def test_advisor_uses_canonical_sacred_set():
    """Defense-in-depth: q_onboarding_advisor must read sacred set from
    mascot_control_advisor — never re-define it. Catches drift."""
    snap = _financial_snapshot(enabled_controls=[])
    # Force form-filled signal so R003 actually runs
    snap["enabled_controls"] = ["Q1"]
    cards = qoa.r003_sacred_unchecked(snap)
    fired = {c["evidence"]["missing_control"] for c in cards}
    expected = set(advisor._SACRED_CONTROLS) | set(advisor._FINANCIAL_SACRED_CONTROLS)
    assert fired == expected
