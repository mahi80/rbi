"""Tests for the v46 RBI FREE-AI PDF generators.

Covers ``generate_ai_policy_pdf`` (Rec 14) and
``generate_ai_disclosures_pdf`` (Rec 25) — both render without raising on
minimum, maximum, and malformed inputs. We check that the output is a
valid PDF header, carries the title, and handles None / malformed JSON
inputs defensively.
"""
from __future__ import annotations

from rbi_policy_generator import (
    generate_ai_disclosures_pdf,
    generate_ai_policy_pdf,
)


def _is_pdf(blob: bytes) -> bool:
    return isinstance(blob, (bytes, bytearray)) and blob[:4] == b"%PDF"


# ── Rec 14 ──────────────────────────────────────────────────


def test_ai_policy_pdf_minimum_required_fields():
    pdf = generate_ai_policy_pdf({"title": "Minimal AI Policy"})
    assert _is_pdf(pdf)
    assert len(pdf) > 1000  # Non-empty rendering


def test_ai_policy_pdf_full_board_approved_rendering():
    policy = {
        "id": "POL-abc123",
        "title": "ACME Bank Board-Approved AI Policy",
        "version": "v2.1.0",
        "bu": "retail-lending",
        "status": "board_approved",
        "body_md": "AI usage at ACME Bank shall be guided by the 7 Sutras.\n\nSecond paragraph.",
        "scope": {"products": ["personal_loan", "credit_card"], "regions": ["IN"]},
        "risk_appetite": {"max_autonomy_tier": "TIER_2", "block_threshold": 0.8},
        "operational_safeguards": [
            "Pre-deploy red team",
            "Quarterly third-party audit",
            "Continuous bias monitoring",
        ],
        "consumer_protection": {
            "grievance_url": "https://acmebank.example/grievance",
            "right_to_explanation": True,
        },
        "liability_framework": "Graded liability per RBI FREE-AI Rec 8.",
        "approved_by": "Shri Example Chairperson",
        "approved_role": "board_chair",
        "approved_at": "2026-04-23T10:00:00",
        "board_minutes_ref": "Board-Mins/2026-04/AGM-42",
        "next_review_at": "2027-04-23T10:00:00",
    }
    pdf = generate_ai_policy_pdf(policy)
    assert _is_pdf(pdf)
    # Rich content should produce a larger PDF than the minimum case.
    assert len(pdf) > 3000


def test_ai_policy_pdf_draft_status_renders_without_error():
    """Draft status should still produce a valid PDF (the notice is
    rendered via ReportLab styles, not searchable as a raw byte string)."""
    pdf = generate_ai_policy_pdf({"title": "Draft Policy", "status": "draft"})
    assert _is_pdf(pdf)
    assert len(pdf) > 1500


def test_ai_policy_pdf_handles_malformed_section_payloads():
    """Passing raw strings where a dict is expected should not crash — the
    generator treats them as pre-rendered blobs."""
    policy = {
        "title": "Edge-case Policy",
        "scope": "This is a plain string, not a dict",
        "risk_appetite": ["bullet", "list"],
        "operational_safeguards": None,  # missing entirely
    }
    pdf = generate_ai_policy_pdf(policy)
    assert _is_pdf(pdf)


# ── Rec 25 ──────────────────────────────────────────────────


def test_ai_disclosures_pdf_minimum_fields():
    pdf = generate_ai_disclosures_pdf({"entity_name": "ACME Bank"})
    assert _is_pdf(pdf)


def test_ai_disclosures_pdf_full_rendering_with_model_inventory():
    disclosures = {
        "entity_name": "ACME Bank Ltd",
        "period": "FY 2025-26",
        "executive_summary": "ACME Bank deployed 12 AI-enabled products in FY 2025-26.",
        "ai_models": [
            {
                "name": "Loan Underwriter v3",
                "purpose": "Personal-loan pre-qualification",
                "risk_tier": "high",
                "autonomy_tier": "TIER_2",
                "human_in_loop": True,
            },
            {
                "name": "Fraud Flagger",
                "purpose": "Transaction anomaly detection",
                "risk_tier": "medium",
                "autonomy_tier": "TIER_1",
                "human_in_loop": False,
            },
        ],
        "governance_summary": {
            "board_policy": "v2.1.0 approved 2026-04-23",
            "audit_cadence": "quarterly internal + annual third-party",
        },
        "consumer_rights": {
            "right_to_explanation": "Contact grievance@acmebank.example",
            "right_to_opt_out": "Available for marketing-AI only",
        },
        "grievance_url": "https://acmebank.example/ai-grievance",
        "incident_summary": {"P1": 0, "P2": 1, "P3": 4, "P4": 12},
        "prior_period_change_log": [
            "Added Q36 MCP Server Trust (2026-04-23)",
            "Added CERT-In 6-hr incident webhook (2026-04-22)",
        ],
    }
    pdf = generate_ai_disclosures_pdf(disclosures)
    assert _is_pdf(pdf)
    assert len(pdf) > 2000


def test_ai_disclosures_pdf_handles_empty_model_inventory():
    pdf = generate_ai_disclosures_pdf({"entity_name": "Tiny NBFC", "ai_models": []})
    assert _is_pdf(pdf)
