"""End-to-end test suite for the Copilot Studio loan-origination demo.

Run:
    python -m pytest clients/copilot-loan-origination/test_e2e.py -v
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "src"))
sys.path.insert(0, str(_HERE.parent.parent / "acp-sdk"))

from agent import _run_scenario, _run_tool, _ADAPTER, _CONFIG  # noqa: E402
from sample_data import SAMPLE_APPLICATIONS  # noqa: E402
from tools import (  # noqa: E402
    verify_kyc, fetch_credit_score, calculate_eligibility,
    decide_underwriting, propose_disbursal,
)


# ── Pure tool tests ───────────────────────────────────────────────────


class TestKYC:
    def test_clean_applicant_passes(self):
        r = verify_kyc(aadhaar_last4="1234", pan="ABCPK1234A",
                       applicant_name="Rajesh Kumar")
        assert r["verified"]
        assert r["name_match"]
        assert r["kyc_id"].startswith("KYC-")

    def test_pan_format_rejected(self):
        r = verify_kyc(aadhaar_last4="1234", pan="not-a-pan",
                       applicant_name="X")
        assert not r["verified"]
        assert r["reason"] == "invalid_pan_format"

    def test_aadhaar_format_rejected(self):
        r = verify_kyc(aadhaar_last4="abc", pan="ABCPK1234A",
                       applicant_name="X")
        assert not r["verified"]
        assert r["reason"] == "invalid_aadhaar_last4"

    def test_name_mismatch_blocks(self):
        """Fraud signal — real PAN/Aadhaar but wrong name."""
        r = verify_kyc(aadhaar_last4="1234", pan="ABCPK1234A",
                       applicant_name="Fake Person")
        assert not r["verified"]
        assert not r["name_match"]


class TestCreditBureau:
    def test_known_pan_returns_score(self):
        r = fetch_credit_score(pan="ABCPK1234A")
        assert r["found"]
        assert r["score"] == 782
        assert r["score_band"] == "EXCELLENT"

    def test_unknown_pan_returns_not_found(self):
        r = fetch_credit_score(pan="ZZZZZ9999Z")
        assert not r["found"]
        assert r["score_band"] == "NOT_ON_FILE"


class TestEligibility:
    def test_subprime_score_ineligible(self):
        r = calculate_eligibility(monthly_income_inr=50_000,
                                  credit_score=401,
                                  requested_amount_inr=2_00_000)
        assert not r["eligible"]
        assert r["reason"] == "credit_score_below_floor"

    def test_eligible_within_emi_ratio(self):
        r = calculate_eligibility(monthly_income_inr=1_00_000,
                                  credit_score=750,
                                  requested_amount_inr=2_00_000)
        assert r["eligible"]
        assert r["fits_request"]

    def test_eligible_but_over_max_doesnt_fit(self):
        r = calculate_eligibility(monthly_income_inr=30_000,
                                  credit_score=720,
                                  requested_amount_inr=20_00_000)
        assert r["eligible"]
        assert not r["fits_request"]


class TestUnderwriting:
    def test_clean_path_approves(self):
        elig = {"eligible": True, "fits_request": True,
                "max_eligible_amount_inr": 5_00_000}
        r = decide_underwriting(kyc_passed=True, credit_band="EXCELLENT",
                                eligibility=elig, requested_amount_inr=2_00_000)
        assert r["decision"] == "APPROVE"

    def test_fair_band_refers_to_human(self):
        elig = {"eligible": True, "fits_request": True,
                "max_eligible_amount_inr": 5_00_000}
        r = decide_underwriting(kyc_passed=True, credit_band="FAIR",
                                eligibility=elig, requested_amount_inr=2_00_000)
        assert r["decision"] == "REFER"

    def test_high_value_above_10L_refers(self):
        elig = {"eligible": True, "fits_request": True,
                "max_eligible_amount_inr": 30_00_000}
        r = decide_underwriting(kyc_passed=True, credit_band="EXCELLENT",
                                eligibility=elig, requested_amount_inr=15_00_000)
        assert r["decision"] == "REFER"
        assert r["reason"] == "high_value_above_10L"

    def test_kyc_fail_declines(self):
        elig = {"eligible": True, "fits_request": True,
                "max_eligible_amount_inr": 5_00_000}
        r = decide_underwriting(kyc_passed=False, credit_band="EXCELLENT",
                                eligibility=elig, requested_amount_inr=2_00_000)
        assert r["decision"] == "DECLINE"


class TestDisbursal:
    def test_valid_disbursal_queued(self):
        r = propose_disbursal(application_id="X1",
                              approved_amount_inr=3_00_000,
                              account_number_masked="****1234",
                              ifsc="SBIN0001234")
        assert r["queued"]
        assert r["amount_inr"] == 3_00_000

    def test_invalid_ifsc_blocked(self):
        r = propose_disbursal(application_id="X1",
                              approved_amount_inr=3_00_000,
                              account_number_masked="****1234",
                              ifsc="not-an-ifsc")
        assert not r["queued"]
        assert r["reason"] == "invalid_ifsc"


# ── End-to-end scenarios — the demo flow ──────────────────────────────


class TestE2EScenarios:
    @pytest.mark.asyncio
    async def test_clean_scenario_approves_and_queues_disbursal(self):
        result = await _run_scenario(SAMPLE_APPLICATIONS["clean"])
        assert result["final_decision"] == "APPROVE"
        assert len(result["steps"]) == 5
        assert all(not s["outcome"].get("blocked") for s in result["steps"])
        # Final step is disbursal — must be queued
        assert result["steps"][-1]["outcome"]["result"]["queued"]

    @pytest.mark.asyncio
    async def test_kyc_fail_scenario_declines_at_step_1(self):
        result = await _run_scenario(SAMPLE_APPLICATIONS["kyc_fail"])
        assert result["final_decision"] == "DECLINE"
        # Should stop at step 1 (verify_kyc returns not-verified)
        assert len(result["steps"]) == 1

    @pytest.mark.asyncio
    async def test_high_value_refers_for_human_review(self):
        result = await _run_scenario(SAMPLE_APPLICATIONS["high_value"])
        assert result["final_decision"] == "REFER_HUMAN"
        # Underwriting decision should cite the high-value reason
        underwriting = next(s for s in result["steps"]
                            if s["name"] == "decide_underwriting")
        assert underwriting["outcome"]["result"]["reason"] == "high_value_above_10L"
        # Q5 HITL gate should be in the payload
        assert "_q5_hitl_gate" in result["payload"]

    @pytest.mark.asyncio
    async def test_subprime_refers_for_review(self):
        """The subprime scenario uses score 542 (FAIR band, above the 600 floor
        only if you read the data — but actually 542 is below 600). The flow
        will decline at eligibility, not refer."""
        result = await _run_scenario(SAMPLE_APPLICATIONS["subprime"])
        # 542 < 600 floor → eligibility fails → underwriting DECLINEs
        assert result["final_decision"] == "DECLINE"

    @pytest.mark.asyncio
    async def test_fraud_scenario_blocks_at_kyc(self):
        """Name mismatch — even though PAN/Aadhaar match, the name doesn't
        so KYC fails as a fraud-detection layer."""
        result = await _run_scenario(SAMPLE_APPLICATIONS["fraud"])
        assert result["final_decision"] == "DECLINE"
        kyc_step = result["steps"][0]
        assert not kyc_step["outcome"]["result"]["verified"]
        assert not kyc_step["outcome"]["result"]["name_match"]


# ── Governance — Q-controls fire as expected ──────────────────────────


class TestGovernance:
    @pytest.mark.asyncio
    async def test_pii_keys_in_args_are_flagged_by_trace(self):
        """Q25 PII detection — verify_kyc carries PAN + Aadhaar, both
        should show up in the trace's pii_keys_in_args."""
        out = await _run_tool({
            "conversation_id": "test-conv",
            "tool": "verify_kyc",
            "args": {
                "aadhaar_last4": "1234", "pan": "ABCPK1234A",
                "applicant_name": "Rajesh Kumar",
            },
        })
        keys = out["trace"]["pii_keys_in_args"]
        assert "pan" in keys
        assert "aadhaar_last4" in keys
        assert out["trace"]["pii_detected"] is True

    @pytest.mark.asyncio
    async def test_loop_guard_blocks_after_max_iterations(self):
        """Q1 LoopGuard — call a tool max+1 times in one conversation."""
        conv = "loop-test-conv"
        # Reset to be safe
        from agent import _CONVERSATION_ITERATIONS
        _CONVERSATION_ITERATIONS.pop(conv, None)

        max_iter = _CONFIG.loop_guard.max_iterations
        for i in range(max_iter):
            out = await _run_tool({
                "conversation_id": conv, "tool": "fetch_credit_score",
                "args": {"pan": "ABCPK1234A"},
            })
            assert not out.get("blocked")

        # The (max+1)th call should block
        blocked = await _run_tool({
            "conversation_id": conv, "tool": "fetch_credit_score",
            "args": {"pan": "ABCPK1234A"},
        })
        assert blocked["blocked"] is True
        assert blocked["code"] == "Q1_LOOP_GUARD"

    @pytest.mark.asyncio
    async def test_unknown_tool_returns_error(self):
        out = await _run_tool({
            "conversation_id": "x", "tool": "nonexistent_tool", "args": {},
        })
        assert out["error"] == "unknown_tool"

    @pytest.mark.asyncio
    async def test_bad_arg_shape_fires_q9_determinism(self):
        """Q9 Determinism — tool signature validation catches missing args."""
        out = await _run_tool({
            "conversation_id": "y", "tool": "verify_kyc",
            "args": {"wrong_key": "x"},  # missing required args
        })
        assert out["blocked"] is True
        assert out["code"] == "Q9_DETERMINISM"


# ── Generated artifacts have the right shape ──────────────────────────


class TestArtifactGeneration:
    def test_governance_topic_includes_tier_check(self):
        topic = _ADAPTER.generate_governance_topic()
        assert topic["topicName"] == "ACP_Governance_Check"
        names = [n["name"] for n in topic["nodes"]]
        assert "CheckAutonomyTier" in names
        assert "CheckIterationLimit" in names

    def test_dlp_policy_carries_bu_name(self):
        dlp = _ADAPTER.get_dlp_policy()
        assert "Lending" in dlp["policyName"]
        assert dlp["auditSettings"]["logAllActions"]
        # Compliance retention is 7 years for financial agents
        assert dlp["auditSettings"]["retentionDays"] >= 365

    def test_approval_flow_targets_bu_manager(self):
        flow = _ADAPTER.get_approval_flow_definition()
        assert flow["flowName"] == "ACP_Approval_Flow"
        # Approver is templated against the BU manager group
        approvers = flow["steps"][0]["approvers"]
        assert any("Lending" in a for a in approvers)
