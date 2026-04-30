"""Sprint 2 tests for the EU AI Act Compliance Pack zip generator.

Covers:
  - Each per-article generator produces a non-empty PDF starting with %PDF
  - Composite generators (executive summary + gap analysis) work
  - CSV export sanitises injection attempts
  - Zip assembly produces a valid ZIP with expected filenames
  - End-to-end generate_pack with a stub session smoke-runs
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

from eu_ai_act_pack import generator  # noqa: E402
from eu_ai_act_pack.articles import (  # noqa: E402
    article_filename,
    generate_article,
    generate_executive_summary,
    generate_gap_analysis,
)
from eu_ai_act_pack.csv_export import audit_log_csv, traces_csv  # noqa: E402
from eu_ai_act_pack.zip_assembly import assemble, render_readme  # noqa: E402


# ── Fixtures ───────────────────────────────────────────────────────────


@pytest.fixture
def fake_agent():
    return {
        "id": "agent_test_1",
        "agent_code": "TEST-001",
        "name": "Test Lending Agent",
        "bu": "lending",
        "framework": "langgraph",
        "criticality": "STANDARD",
    }


@pytest.fixture
def fake_evidence(fake_agent):
    return {
        "agent": fake_agent,
        "governance_config": {
            "process_name": "loan-screen",
            "autonomy_tier": "TIER_2",
            "pii_handling": "redact",
            "memory_retention_days": 90,
            "cross_bu_consent": True,
            "ai_disclosure_enabled": True,
            "is_chatbot": False,
        },
        "enabled_controls": {"Q1", "Q4", "Q5", "Q9", "Q10", "Q14", "Q23", "Q25", "Q29", "Q36"},
        "classification": {
            "tier": "high_risk",
            "rationale": "Annex III essential services (creditworthiness)",
            "answers": {
                "annex_iii_categories": ["essential_services"],
                "claims_exemption": False,
            },
        },
        "latest_assessment": {
            "overall_score": 0.92,
            "fully_satisfied_count": 9,
            "applicable_count": 11,
            "assessed_at": "2026-04-30T10:00:00",
        },
        "audit_log_rows": [
            {"id": "a1", "agent_id": "agent_test_1", "control_name": "Q14",
             "violation_type": "fairness_drift", "severity": "WARN",
             "duration_ms": 12, "created_at": "2026-04-29T10:00:00"},
        ],
        "trace_rows": [
            {"id": "t1", "agent_id": "agent_test_1", "trace_id": "tr1",
             "name": "loan_eval", "model": "claude-3-5-sonnet",
             "prompt_tokens": 800, "completion_tokens": 120,
             "cost_usd": 0.012, "status": "ok",
             "created_at": "2026-04-29T10:00:00"},
        ],
        "incident_rows": [
            {"id": "inc1", "agent_id": "agent_test_1", "severity": "MEDIUM",
             "incident_type": "drift", "title": "Q14 fairness drift detected",
             "status": "RESOLVED", "created_at": "2026-04-15",
             "resolved_at": "2026-04-16"},
        ],
        "cyber_risk_score": 18,
        "cyber_risk_components": [{"name": "Q14 fairness", "score": 5, "notes": "ok"}],
        "since": "2025-04-30T00:00:00",
    }


@pytest.fixture
def fake_scorecard():
    return {
        "tier": "high_risk",
        "tier_label": "High-risk (Annex III)",
        "overall_score": 0.92,
        "fully_satisfied_count": 9,
        "applicable_count": 11,
        "articles": [
            {"article": "9", "title": "Risk management system",
             "score": 1.0, "controls_required": ["Q9", "Q14", "Q23"],
             "controls_present": ["Q9", "Q14", "Q23"], "controls_missing": [],
             "coverage_pct": 80, "weighted_score": 0.8,
             "pack_artifact": "01_risk_management_plan.pdf"},
            {"article": "10", "title": "Data and data governance",
             "score": 1.0, "controls_required": ["Q25", "Q10", "Q14"],
             "controls_present": ["Q25", "Q10", "Q14"], "controls_missing": [],
             "coverage_pct": 90, "weighted_score": 0.9,
             "pack_artifact": "02_data_governance_record.pdf"},
            {"article": "73", "title": "Reporting of serious incidents",
             "score": 1.0, "controls_required": [],
             "controls_present": [], "controls_missing": [],
             "coverage_pct": 85, "weighted_score": 0.85,
             "pack_artifact": "11_incident_register.pdf"},
        ],
    }


# ── Per-article PDF generation ─────────────────────────────────────────


@pytest.mark.parametrize("article_id", ["9", "10", "11", "12", "13", "14", "15", "17", "43", "72", "73"])
def test_generate_article_returns_valid_pdf(article_id, fake_agent, fake_evidence, fake_scorecard):
    scorecard_row = next(
        (r for r in fake_scorecard["articles"] if r["article"] == article_id),
        fake_scorecard["articles"][0],
    )
    pdf = generate_article(article_id, fake_agent, fake_evidence, scorecard_row)
    assert pdf.startswith(b"%PDF"), f"Article {article_id} did not produce a PDF"
    assert len(pdf) > 1000, f"Article {article_id} PDF suspiciously small ({len(pdf)} bytes)"


def test_generate_article_unknown_id_raises(fake_agent, fake_evidence):
    with pytest.raises(ValueError, match="unknown article id"):
        generate_article("999", fake_agent, fake_evidence, {})


def test_article_filenames_are_unique():
    names = [article_filename(a) for a in ["9", "10", "11", "12", "13", "14", "15", "17", "43", "72", "73"]]
    assert len(names) == len(set(names))


def test_generate_executive_summary_works(fake_agent, fake_evidence, fake_scorecard):
    pdf = generate_executive_summary(fake_agent, fake_evidence, fake_scorecard)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_generate_gap_analysis_handles_no_gaps(fake_agent, fake_evidence, fake_scorecard):
    pdf = generate_gap_analysis(fake_agent, fake_evidence, fake_scorecard)
    assert pdf.startswith(b"%PDF")


def test_generate_gap_analysis_renders_with_gaps(fake_agent, fake_evidence):
    sc = {
        "tier": "high_risk",
        "articles": [
            {"article": "10", "title": "Data governance", "score": 0.5,
             "controls_required": ["Q25", "Q10", "Q14"],
             "controls_present": ["Q25"],
             "controls_missing": ["Q10", "Q14"],
             "coverage_pct": 90, "weighted_score": 0.45,
             "pack_artifact": "02_data_governance_record.pdf"},
        ],
    }
    pdf = generate_gap_analysis(fake_agent, fake_evidence, sc)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1500


# ── CSV exports ────────────────────────────────────────────────────────


def test_audit_log_csv_renders_header_and_rows():
    out = audit_log_csv([
        {"id": "a1", "agent_id": "x", "control_name": "Q14",
         "severity": "WARN", "duration_ms": 12,
         "created_at": "2026-04-29"},
    ])
    text = out.decode("utf-8")
    assert text.startswith("id,agent_id,user_id,agent_code,process_name,control_name")
    assert "a1" in text
    assert "Q14" in text


def test_audit_log_csv_handles_empty():
    out = audit_log_csv([])
    text = out.decode("utf-8")
    # Header still present
    assert "id" in text and "control_name" in text


def test_csv_sanitises_injection_in_first_char():
    """Defense against CSV injection — Excel runs cells starting with =/+/-/@."""
    out = audit_log_csv([
        {"id": "=cmd", "control_name": "+evil", "severity": "@oh",
         "violation_type": "-bad"}
    ])
    text = out.decode("utf-8")
    # Each malicious value should be prefixed with a single quote
    assert "'=cmd" in text
    assert "'+evil" in text
    assert "'@oh" in text
    assert "'-bad" in text


def test_traces_csv_includes_required_columns():
    out = traces_csv([{"id": "t1", "agent_id": "x", "trace_id": "tr1",
                      "model": "claude", "prompt_tokens": 100,
                      "completion_tokens": 20, "cost_usd": 0.001,
                      "status": "ok", "created_at": "2026-04-29"}])
    text = out.decode("utf-8")
    assert "prompt_tokens" in text
    assert "claude" in text


# ── Zip assembly ───────────────────────────────────────────────────────


def test_assemble_produces_valid_zip(fake_agent):
    pdfs = [
        ("01_risk_management_plan.pdf", b"%PDF-1.4\nfake A"),
        ("02_data_governance_record.pdf", b"%PDF-1.4\nfake B"),
    ]
    csv_bytes = b"id,foo\n1,2\n"
    readme = "<html>hi</html>"

    zip_bytes, filename = assemble(
        pdfs=pdfs,
        audit_log_csv=csv_bytes,
        traces_csv=csv_bytes,
        readme_html=readme,
        agent_code=fake_agent["agent_code"],
    )
    assert filename.startswith("acp-eu-ai-act-pack-TEST-001")
    assert filename.endswith(".zip")

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = set(zf.namelist())
        assert "README.html" in names
        assert "01_risk_management_plan.pdf" in names
        assert "02_data_governance_record.pdf" in names
        assert "04_record_keeping/audit_log.csv" in names
        assert "04_record_keeping/q4_traces.csv" in names
        assert zf.read("README.html").decode("utf-8") == readme


def test_assemble_skips_empty_pdfs():
    """If a PDF generator returned empty bytes, that entry is silently skipped."""
    pdfs = [("01_risk_management_plan.pdf", b"%PDF-fake"),
            ("02_data_governance_record.pdf", b"")]
    zip_bytes, _ = assemble(pdfs=pdfs, agent_code="TEST")
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = zf.namelist()
        assert "01_risk_management_plan.pdf" in names
        assert "02_data_governance_record.pdf" not in names


def test_render_readme_includes_all_required_sections():
    html = render_readme(
        agent_code="TEST-001",
        agent_name="Lending bot",
        tier="High-risk",
        articles_included=["9", "10", "12"],
        generated_at="2026-04-30T10:00:00",
    )
    assert "TEST-001" in html
    assert "Lending bot" in html
    assert "High-risk" in html
    assert "9" in html and "10" in html and "12" in html
    assert "<table" in html
    assert "Article 12" in html


# ── End-to-end generate_pack via stub session ──────────────────────────


class _StubQuery:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *_, **__):
        return self

    def order_by(self, *_):
        return self

    def limit(self, _):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


class _StubSession:
    def __init__(self, agent_obj, audit=(), traces=(), incidents=(), assessments=()):
        from db import (  # type: ignore
            AgentModel, AuditModel, EuAiActAssessmentModel,
            IncidentModel, TraceSpanModel,
        )
        self._registry = {
            AgentModel: [agent_obj],
            AuditModel: list(audit),
            TraceSpanModel: list(traces),
            IncidentModel: list(incidents),
            EuAiActAssessmentModel: list(assessments),
        }

    def query(self, model):
        return _StubQuery(self._registry.get(model, []))


def test_generate_pack_end_to_end(fake_agent):
    """Smoke-test the orchestrator: stub session + AgentModel-shaped object."""
    # Build an AgentModel-like object with the columns the evidence collector reads
    agent_obj = SimpleNamespace(
        id=fake_agent["id"],
        agent_code=fake_agent["agent_code"],
        name=fake_agent["name"],
        bu=fake_agent["bu"],
        framework=fake_agent["framework"],
        criticality=fake_agent["criticality"],
        governance_config_json='{"enabled_controls": ["Q1","Q4","Q5","Q9","Q10","Q14","Q23","Q25","Q29","Q36"]}',
        eu_ai_act_risk_tier="high_risk",
        eu_ai_act_classification_json=(
            '{"tier": "high_risk", "rationale": "test", '
            '"answers": {"annex_iii_categories": ["essential_services"]}}'
        ),
        cyber_risk_score=18,
        cyber_risk_components_json='[{"name": "ok", "score": 5}]',
        to_dict=lambda self=None: fake_agent,
    )
    # SimpleNamespace doesn't bind methods like a class — patch in to_dict
    agent_obj.to_dict = lambda: fake_agent  # type: ignore

    sess = _StubSession(agent_obj)
    bundle, filename, metadata = generator.generate_pack(
        sess, fake_agent["id"], exported_by="pytest",
    )
    assert bundle.startswith(b"PK"), "zip must start with PK signature"
    assert filename.startswith("acp-eu-ai-act-pack-TEST-001")
    assert metadata["tier"] == "high_risk"
    assert metadata["exported_by"] == "pytest"
    assert metadata["file_size_bytes"] == len(bundle)
    assert "9" in metadata["articles_included"]

    # Open the zip and verify the expected entries are inside
    with zipfile.ZipFile(io.BytesIO(bundle)) as zf:
        names = set(zf.namelist())
        assert "README.html" in names
        assert "00_executive_summary.pdf" in names
        assert "12_gap_analysis.pdf" in names
        assert "01_risk_management_plan.pdf" in names
        assert "11_incident_register.pdf" in names
        assert "04_record_keeping/audit_log.csv" in names
        # All PDFs are valid
        for n in names:
            if n.endswith(".pdf"):
                assert zf.read(n).startswith(b"%PDF")
