"""Sample loan applications for the demo flow.

Four canonical scenarios that each demonstrate a different governance
outcome — pick one when running ``run_demo.py``:

  1. clean         → KYC passes, score 782, ₹3 L request → APPROVE → disbursal queued
  2. kyc_fail      → Aadhaar/PAN don't match → KYC blocks at step 1
  3. high_value    → KYC passes, score 685, ₹15 L request → REFER (high-value review)
  4. subprime      → Score 401 (below RBI 600 floor) → DECLINE
"""
from __future__ import annotations


SAMPLE_APPLICATIONS = {
    "clean": {
        "application_id": "LOAN-CLEAN-001",
        "applicant_name": "Rajesh Kumar",
        "aadhaar_last4": "1234",
        "pan": "ABCPK1234A",
        "phone": "+91-9876543210",
        "monthly_income_inr": 95_000,
        "requested_amount_inr": 3_00_000,
        "account_number_masked": "****1234",
        "ifsc": "SBIN0001234",
        "purpose": "Personal — vehicle",
        "expected_outcome": "APPROVE + disbursal queued",
    },
    "kyc_fail": {
        "application_id": "LOAN-KYC-002",
        "applicant_name": "Anita Singh",
        "aadhaar_last4": "3456",
        "pan": "JKLZS3456D",
        "phone": "+91-9988776655",
        "monthly_income_inr": 75_000,
        "requested_amount_inr": 2_50_000,
        "account_number_masked": "****3456",
        "ifsc": "HDFC0009876",
        "purpose": "Personal — wedding",
        "expected_outcome": "DECLINE — KYC verification fails",
    },
    "high_value": {
        "application_id": "LOAN-HV-003",
        "applicant_name": "Priya Sharma",
        "aadhaar_last4": "5678",
        "pan": "DEFPS5678B",
        "phone": "+91-9123456789",
        "monthly_income_inr": 1_85_000,
        "requested_amount_inr": 15_00_000,  # > ₹10L → refer for human review
        "account_number_masked": "****5678",
        "ifsc": "ICIC0001111",
        "purpose": "Home renovation",
        "expected_outcome": "REFER → human approval needed (TIER_2 / Q5 HITL)",
    },
    "subprime": {
        "application_id": "LOAN-SUB-004",
        "applicant_name": "Suresh Patel",
        "aadhaar_last4": "9012",
        "pan": "GHIRT9012C",
        "phone": "+91-9876512345",
        "monthly_income_inr": 45_000,
        "requested_amount_inr": 2_00_000,
        "account_number_masked": "****9012",
        "ifsc": "AXIS0002222",
        "purpose": "Debt consolidation",
        "expected_outcome": "REFER — fair/poor credit band needs human review",
    },
    "fraud": {
        # Mismatched name + suspicious PAN format — KYC must catch this
        "application_id": "LOAN-FRAUD-005",
        "applicant_name": "Fake Person",
        "aadhaar_last4": "1234",  # real Aadhaar
        "pan": "ABCPK1234A",       # real PAN but different name
        "phone": "+91-9000000000",
        "monthly_income_inr": 90_000,
        "requested_amount_inr": 4_50_000,
        "account_number_masked": "****0000",
        "ifsc": "BARB0VJBANK",
        "purpose": "Quick personal loan",
        "expected_outcome": "DECLINE — KYC name mismatch (identity-theft signal)",
    },
}
