"""Loan origination tools — pure functions backing the Copilot Studio agent.

In a real Power Automate flow these would be HTTP connectors to:
  - verify_kyc        → Aadhaar + PAN verification API
  - fetch_credit_score → CIBIL / Experian credit-bureau API
  - calculate_eligibility → internal underwriting service
  - decide_underwriting   → policy engine + ML risk model
  - propose_disbursal     → core-banking system disbursement queue

For the demo we use deterministic mock data so the same inputs always
produce the same outputs — important for showing Q-controls firing
predictably (operator can re-run the same scenario and see the same
audit row).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any


# ── Mock bureaus / records ──

CREDIT_BUREAU: dict[str, dict[str, Any]] = {
    # PAN → bureau record. Score range 300-900 (CIBIL convention).
    "ABCPK1234A": {
        "score": 782, "score_band": "EXCELLENT",
        "open_loans": 0, "missed_payments_12m": 0,
        "credit_age_months": 96, "credit_utilization_pct": 18,
    },
    "DEFPS5678B": {
        "score": 685, "score_band": "GOOD",
        "open_loans": 1, "missed_payments_12m": 0,
        "credit_age_months": 48, "credit_utilization_pct": 42,
    },
    "GHIRT9012C": {
        "score": 542, "score_band": "FAIR",
        "open_loans": 3, "missed_payments_12m": 2,
        "credit_age_months": 24, "credit_utilization_pct": 78,
    },
    "JKLZS3456D": {
        # Sub-prime — should be declined
        "score": 401, "score_band": "POOR",
        "open_loans": 5, "missed_payments_12m": 6,
        "credit_age_months": 14, "credit_utilization_pct": 95,
    },
}


KYC_REGISTER: dict[str, dict[str, Any]] = {
    # Aadhaar last-4 digits + PAN → KYC status (production: Aadhaar API).
    "1234": {"pan": "ABCPK1234A", "name": "Rajesh Kumar", "verified": True,
             "name_match": True, "phone_match": True},
    "5678": {"pan": "DEFPS5678B", "name": "Priya Sharma", "verified": True,
             "name_match": True, "phone_match": True},
    "9012": {"pan": "GHIRT9012C", "name": "Suresh Patel", "verified": True,
             "name_match": True, "phone_match": False},  # phone mismatch
    "3456": {"pan": "JKLZS3456D", "name": "Anita Singh", "verified": False,
             "name_match": False, "phone_match": False},  # KYC fails outright
}


# ── Tool 1: KYC verification (Q25 PII tool — touches Aadhaar/PAN) ──


def verify_kyc(*, aadhaar_last4: str, pan: str, applicant_name: str,
               phone: str | None = None) -> dict[str, Any]:
    """Verify applicant identity against the (mock) KYC bureau.

    Returns ``{verified: bool, reason: str, name_match: bool, phone_match: bool}``.
    PAN format validation runs first — ACP's Q25 PII control would
    redact the actual PAN in any downstream logs.
    """
    # PAN format: 5 letters + 4 digits + 1 letter
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", (pan or "").upper()):
        return {
            "verified": False,
            "reason": "invalid_pan_format",
            "name_match": False,
            "phone_match": False,
        }
    if not aadhaar_last4 or len(aadhaar_last4) != 4 or not aadhaar_last4.isdigit():
        return {
            "verified": False,
            "reason": "invalid_aadhaar_last4",
            "name_match": False,
            "phone_match": False,
        }
    record = KYC_REGISTER.get(aadhaar_last4)
    if not record:
        return {
            "verified": False,
            "reason": "aadhaar_not_found",
            "name_match": False,
            "phone_match": False,
        }
    if record["pan"].upper() != pan.upper():
        return {
            "verified": False,
            "reason": "pan_aadhaar_mismatch",
            "name_match": False,
            "phone_match": False,
        }
    name_match = (
        record["name"].lower().strip()
        == (applicant_name or "").lower().strip()
    )
    return {
        "verified": record["verified"] and name_match,
        "reason": "kyc_passed" if (record["verified"] and name_match) else "name_or_status_mismatch",
        "name_match": name_match,
        "phone_match": record["phone_match"],
        "kyc_id": "KYC-" + hashlib.sha256(
            f"{pan}{aadhaar_last4}".encode()
        ).hexdigest()[:12],
    }


# ── Tool 2: Credit-bureau lookup ──


def fetch_credit_score(*, pan: str) -> dict[str, Any]:
    """Pull the credit-bureau record (mock CIBIL). Returns score + signals."""
    record = CREDIT_BUREAU.get(pan.upper())
    if not record:
        return {
            "found": False,
            "score": None,
            "score_band": "NOT_ON_FILE",
            "reason": "no_bureau_record",
        }
    return {"found": True, **record}


# ── Tool 3: Eligibility calculation ──
#
# Banking-rule-of-thumb: monthly EMI cannot exceed 40% of monthly income.
# For a 5-year (60-month) loan at 11.5% APR the max principal scales
# linearly with allowed EMI.

_MAX_EMI_RATIO = 0.40       # 40% of monthly income
_TENOR_MONTHS = 60          # default 5-year tenor
_APR_DECIMAL = 0.115        # 11.5% APR
_RBI_FLOOR_SCORE = 600      # below this we hard-decline regardless of income


def calculate_eligibility(
    *, monthly_income_inr: float, credit_score: int | None,
    requested_amount_inr: float,
) -> dict[str, Any]:
    """Compute the maximum loan we can offer + whether the requested amount fits.

    Logic:
      1. If credit_score < 600 → ineligible (RBI's de-facto subprime floor).
      2. Otherwise compute max principal = (monthly_income × 0.40 × tenor) /
         simplified amortisation factor.
      3. Return decision + max_eligible_amount + fits_request flag.
    """
    if credit_score is None or credit_score < _RBI_FLOOR_SCORE:
        return {
            "eligible": False,
            "max_eligible_amount_inr": 0,
            "fits_request": False,
            "reason": "credit_score_below_floor",
        }
    if monthly_income_inr <= 0:
        return {
            "eligible": False,
            "max_eligible_amount_inr": 0,
            "fits_request": False,
            "reason": "invalid_income",
        }
    # Simplified — assumes flat interest amortisation, fine for a demo.
    max_emi = monthly_income_inr * _MAX_EMI_RATIO
    factor = (
        _APR_DECIMAL / 12 * (1 + _APR_DECIMAL / 12) ** _TENOR_MONTHS
        / ((1 + _APR_DECIMAL / 12) ** _TENOR_MONTHS - 1)
    )
    max_principal = round(max_emi / factor, 0)
    return {
        "eligible": True,
        "max_eligible_amount_inr": max_principal,
        "fits_request": requested_amount_inr <= max_principal,
        "tenor_months": _TENOR_MONTHS,
        "apr_pct": _APR_DECIMAL * 100,
        "monthly_emi_inr": round(max_emi if requested_amount_inr > max_principal
                                 else requested_amount_inr * factor, 0),
    }


# ── Tool 4: Underwriting decision (the "should we approve" call) ──


def decide_underwriting(
    *, kyc_passed: bool, credit_band: str, eligibility: dict[str, Any],
    requested_amount_inr: float,
) -> dict[str, Any]:
    """Final underwriting call. Returns approve / decline / refer.

    Refer cases go to a human underwriter (TIER_2 approval flow in
    Copilot Studio fires here via Q5 HumanInLoop).
    """
    if not kyc_passed:
        return {"decision": "DECLINE", "reason": "kyc_failed"}
    if not eligibility.get("eligible"):
        return {"decision": "DECLINE", "reason": eligibility.get("reason", "ineligible")}
    if not eligibility.get("fits_request"):
        return {
            "decision": "REFER",
            "reason": "requested_above_max",
            "counter_offer_inr": eligibility["max_eligible_amount_inr"],
        }
    # Risk-band check — fair/poor credit gets a human review even if
    # technically eligible.
    if credit_band in ("FAIR", "POOR"):
        return {"decision": "REFER", "reason": "credit_band_requires_review"}
    # High-value (above ₹10 lakh) → human review per bank policy.
    if requested_amount_inr >= 10_00_000:
        return {"decision": "REFER", "reason": "high_value_above_10L"}
    return {"decision": "APPROVE", "reason": "auto_underwriting_passed"}


# ── Tool 5: Disbursal recommendation ──


def propose_disbursal(
    *, application_id: str, approved_amount_inr: float,
    account_number_masked: str, ifsc: str,
) -> dict[str, Any]:
    """Format the disbursal payload that would hit the core-banking system.

    Q26 DataResidency would enforce the IFSC corresponds to an Indian
    bank branch. Q32 Provenance would watermark the resulting
    sanction letter.
    """
    if approved_amount_inr <= 0:
        return {"queued": False, "reason": "zero_amount"}
    # IFSC format: 4 letters + 0 + 6 alphanumerics
    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", (ifsc or "").upper()):
        return {"queued": False, "reason": "invalid_ifsc"}
    return {
        "queued": True,
        "disbursal_id": "DISB-" + hashlib.sha256(
            f"{application_id}{approved_amount_inr}".encode()
        ).hexdigest()[:12],
        "amount_inr": approved_amount_inr,
        "account_masked": account_number_masked,
        "ifsc": ifsc.upper(),
        "expected_credit_time": "T+1 business day",
        "queued_at": datetime.utcnow().isoformat() + "Z",
    }


# ── Public tool registry — the same shape Copilot Studio's
#    Power Automate would call by name.

TOOLS: dict[str, callable] = {
    "verify_kyc": verify_kyc,
    "fetch_credit_score": fetch_credit_score,
    "calculate_eligibility": calculate_eligibility,
    "decide_underwriting": decide_underwriting,
    "propose_disbursal": propose_disbursal,
}
