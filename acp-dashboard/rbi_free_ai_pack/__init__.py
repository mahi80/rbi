"""RBI FREE-AI Compliance Pack — Day 1 deliverable for the FM Sitharaman
Claude Mythos bank-security working group.

Generates a quarterly evidence pack covering the 13 RE-facing
recommendations (Recs 10, 14-25) of the RBI _Framework for Responsible
and Ethical Enablement of Artificial Intelligence (FREE-AI), August
2025_. Bank CISO clicks one button on /compliance and downloads:

    rbi_free_ai_pack_<bank-slug>_<quarter>.zip
        README.html              auditor cover sheet
        00_executive_summary.pdf board-level rollup
        rec_10_capacity_building.pdf
        rec_14_board_approved_policy.pdf
        rec_15_data_lifecycle.pdf
        rec_16_governance_framework.pdf
        rec_17_product_approval.pdf
        rec_18_consumer_protection.pdf
        rec_19_cybersecurity.pdf
        rec_20_red_teaming.pdf
        rec_21_business_continuity.pdf
        rec_22_incident_reporting.pdf
        rec_23_ai_inventory.pdf
        rec_24_audit_framework.pdf
        rec_25_disclosures.pdf
        99_gap_analysis.pdf
        evidence/
            audit_log.csv         org-wide for the quarter
            incidents.csv         org-wide for the quarter
            ai_registry.csv       full fleet snapshot

Mirrors the per-agent EU AI Act pack at ``eu_ai_act_pack/`` but is
org-wide (RBI cares about the RE's posture, not per-agent).
"""
from .generator import generate_pack

__all__ = ["generate_pack"]
