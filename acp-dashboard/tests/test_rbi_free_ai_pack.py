"""Tests for the RBI FREE-AI Compliance Pack module.

Uses the in-memory SQLite pattern from test_ai_rogue_detector.py so
the real ORM models mount. Each test seeds synthetic rows and
asserts the generator emits a non-empty zip with the expected
file structure.
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import rbi_free_ai_pack as rbi  # noqa: E402
from rbi_free_ai_pack.composites import conformance_score  # noqa: E402
from rbi_free_ai_pack.evidence import gather_evidence, quarter_window  # noqa: E402
from rbi_free_ai_pack.rec_data import RBI_RECS  # noqa: E402


@pytest.fixture()
def session():
    from db import Base
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


def _seed_org(s):
    from db import NotificationConfigModel
    s.add(NotificationConfigModel(
        id="enterprise_config",
        slack_webhook_url=json.dumps({
            "organization_name": "Acme Bank Ltd",
            "industry": "banking",
            "business_units": [{"name": "Lending"}],
            "compliance_frameworks": ["rbi_free_ai", "dpdpa"],
        }),
    ))
    s.commit()


def _seed_one_agent(s):
    from db import AgentModel
    s.add(AgentModel(
        id="a1",
        name="Loan agent",
        status="running",
        bu="Lending",
        framework="langgraph",
        risk_tier="HIGH",
        autonomy_tier="TIER_2",
        cyber_risk_score=45,
        governance_config_json=json.dumps({
            "enabled_controls": ["Q4", "Q5", "Q14", "Q23", "Q25", "Q29", "Q36"],
            "memory_pii_mode": "redact",
        }),
    ))
    s.commit()


def _seed_board_approved_policy(s):
    from db import AIPolicyModel
    s.add(AIPolicyModel(
        id="p1",
        title="Acme AI Policy v1",
        status="board_approved",
    ))
    s.commit()


# ── Recommendation data ────────────────────────────────────────────────


def test_rbi_recs_covers_13_re_facing_recs():
    """Plan inventory: 13 RE-facing recs (10, 14-25)."""
    nums = [r["num"] for r in RBI_RECS]
    assert nums == [10, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]


def test_each_rec_has_required_keys():
    required = {"num", "title", "rbi_summary", "acp_coverage", "acp_modules",
                "evidence_keys", "status", "pdf_filename"}
    for rec in RBI_RECS:
        missing = required - set(rec.keys())
        assert not missing, f"Rec {rec['num']} missing: {missing}"


def test_status_values_are_valid():
    valid = {"COVERED", "PARTIAL", "NOT_APPLICABLE"}
    for rec in RBI_RECS:
        assert rec["status"] in valid


# ── Quarter window helper ──────────────────────────────────────────────


def test_quarter_window_q1():
    start, end, label = quarter_window("2026Q1")
    assert label == "2026Q1"
    assert start == datetime(2026, 1, 1)
    assert end == datetime(2026, 4, 1)


def test_quarter_window_q4_rolls_year():
    start, end, label = quarter_window("2026Q4")
    assert end == datetime(2027, 1, 1)


def test_quarter_window_invalid_falls_back_to_current():
    start, end, label = quarter_window("not-a-quarter")
    # Should not crash; returns SOME valid quarter
    assert label.endswith(("Q1", "Q2", "Q3", "Q4"))


# ── Evidence gathering ─────────────────────────────────────────────────


def test_evidence_handles_empty_org(session):
    e = gather_evidence(session)
    assert e["total_agents"] == 0
    assert e["organization_name"] == "[Organisation]"
    assert e["audit_rows_quarter"] == 0


def test_evidence_picks_up_org_config(session):
    _seed_org(session)
    e = gather_evidence(session, quarter="2026Q2")
    assert e["organization_name"] == "Acme Bank Ltd"
    assert e["industry"] == "banking"
    assert "rbi_free_ai" in e["compliance_frameworks"]


def test_evidence_counts_agents_and_controls(session):
    _seed_org(session)
    _seed_one_agent(session)
    e = gather_evidence(session)
    assert e["total_agents"] == 1
    assert e["agents_with_q14"] == 1
    assert e["agents_with_q25"] == 1
    assert e["agents_with_q29"] == 1
    assert e["agents_with_q36"] == 1
    assert e["redact_mode_agents"] == 1
    assert e["agents_by_provider"]["langgraph"] == 1


def test_evidence_counts_board_approved_policy(session):
    _seed_board_approved_policy(session)
    e = gather_evidence(session)
    assert e["board_approved_policy_count"] == 1


# ── Conformance score ──────────────────────────────────────────────────


def test_conformance_score_all_covered_yields_high():
    e = {}  # not actually used by the pure function
    score = conformance_score(e)
    # 12 of 13 are COVERED, 1 PARTIAL → (12*1 + 1*0.5) / 13 = 0.962
    assert 0.9 <= score <= 1.0


# ── End-to-end pack generation ─────────────────────────────────────────


def test_generate_pack_returns_valid_zip(session):
    _seed_org(session)
    _seed_one_agent(session)
    _seed_board_approved_policy(session)

    bundle, filename, metadata = rbi.generate_pack(
        session, quarter="2026Q2", exported_by="test@acme.com",
    )

    assert isinstance(bundle, bytes)
    assert len(bundle) > 1000  # PDF zip is at least 1KB
    assert filename.startswith("acp-rbi-free-ai-pack-acme-bank-ltd-2026Q2-")
    assert filename.endswith(".zip")

    # Metadata shape
    assert metadata["quarter"] == "2026Q2"
    assert metadata["agents_included"] == 1
    assert metadata["recs_included"] == [10, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]
    assert 0 < metadata["conformance_score"] <= 1.0
    assert metadata["exported_by"] == "test@acme.com"


def test_generate_pack_zip_contains_all_recs_plus_composites(session):
    _seed_org(session)
    _seed_one_agent(session)

    bundle, _, _ = rbi.generate_pack(session, quarter="2026Q2")
    zf = zipfile.ZipFile(io.BytesIO(bundle))
    names = set(zf.namelist())

    # README cover
    assert "README.html" in names
    # Composites
    assert "00_executive_summary.pdf" in names
    assert "99_gap_analysis.pdf" in names
    # All 13 rec PDFs
    for rec in RBI_RECS:
        assert rec["pdf_filename"] in names, f"Missing {rec['pdf_filename']}"
    # Evidence CSVs
    assert "evidence/audit_log.csv" in names
    assert "evidence/incidents.csv" in names
    assert "evidence/ai_registry.csv" in names


def test_generate_pack_readme_carries_org_name(session):
    _seed_org(session)
    bundle, _, _ = rbi.generate_pack(session, quarter="2026Q2")
    zf = zipfile.ZipFile(io.BytesIO(bundle))
    readme = zf.read("README.html").decode("utf-8")
    assert "Acme Bank Ltd" in readme
    assert "2026Q2" in readme


def test_generate_pack_ai_registry_csv_lists_agents(session):
    _seed_org(session)
    _seed_one_agent(session)
    bundle, _, _ = rbi.generate_pack(session, quarter="2026Q2")
    zf = zipfile.ZipFile(io.BytesIO(bundle))
    csv_text = zf.read("evidence/ai_registry.csv").decode("utf-8")
    assert "Loan agent" in csv_text
    assert "langgraph" in csv_text


def test_generate_pack_executive_summary_is_a_pdf(session):
    """Smoke check: the executive summary is a real PDF (starts with %PDF-)."""
    _seed_org(session)
    bundle, _, _ = rbi.generate_pack(session, quarter="2026Q2")
    zf = zipfile.ZipFile(io.BytesIO(bundle))
    pdf_bytes = zf.read("00_executive_summary.pdf")
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500


def test_generate_pack_no_org_config_still_works(session):
    """Fresh org with no config shouldn't crash the generator."""
    bundle, filename, metadata = rbi.generate_pack(session)
    assert isinstance(bundle, bytes)
    assert filename.endswith(".zip")
    # metadata keys should still all be present
    assert "conformance_score" in metadata


def test_generate_pack_empty_quarter_defaults_to_current(session):
    _seed_org(session)
    _, _, metadata = rbi.generate_pack(session)
    assert metadata["quarter"].endswith(("Q1", "Q2", "Q3", "Q4"))
