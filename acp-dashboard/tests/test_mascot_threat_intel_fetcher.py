"""v58.3 — threat-intel fetcher tests.

Cover the gates that matter for a banking deploy:
  1. Fetcher is OFF by default (no surprise egress)
  2. GHSA → advisory translator drops malformed entries
  3. Upsert is idempotent (same id → row refreshed, not duplicated)
  4. Expired rows are pruned cleanly
  5. Seed and fetched merge with seed winning on id collisions
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import mascot_threat_intel as intel  # noqa: E402
import mascot_threat_intel_fetcher as fetcher  # noqa: E402
from db import Base, ThreatIntelFetchedModel  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


# ── Gate 1: OFF by default ──────────────────────────────────────────────

def test_fetcher_is_off_by_default(monkeypatch):
    monkeypatch.delenv("ACP_THREAT_INTEL_FETCH", raising=False)
    assert fetcher.is_enabled() is False


def test_fetcher_on_when_env_set(monkeypatch):
    monkeypatch.setenv("ACP_THREAT_INTEL_FETCH", "1")
    assert fetcher.is_enabled() is True


def test_fetch_and_persist_once_skips_when_disabled(session, monkeypatch):
    """Defence in depth: even if a caller invokes the orchestrator
    directly, when the env flag is unset we MUST NOT make outbound
    HTTP calls. Verified by the summary's skipped_reason."""
    monkeypatch.delenv("ACP_THREAT_INTEL_FETCH", raising=False)
    summary = fetcher.fetch_and_persist_once(session)
    assert summary["enabled"] is False
    assert summary["fetched"] == 0
    assert summary["skipped_reason"]
    # No DB writes either.
    assert session.query(ThreatIntelFetchedModel).count() == 0


# ── Gate 2: GHSA translator drops malformed entries ─────────────────────

def test_ghsa_translator_drops_entries_without_id():
    bad = {"summary": "no id", "severity": "high"}
    out = fetcher._ghsa_to_advisory(bad, ecosystem="pip", package="x")
    assert out is None


def test_ghsa_translator_drops_entries_without_title():
    bad = {"ghsa_id": "GHSA-1", "summary": "", "severity": "high"}
    out = fetcher._ghsa_to_advisory(bad, ecosystem="pip", package="x")
    assert out is None


def test_ghsa_translator_maps_severity_correctly():
    g = {
        "ghsa_id": "GHSA-aaaa-bbbb-cccc",
        "summary": "Prompt injection in langchain",
        "severity": "critical",
        "html_url": "https://github.com/advisories/GHSA-aaaa",
        "published_at": "2026-04-01T12:00:00Z",
        "description": "Detailed description",
    }
    adv = fetcher._ghsa_to_advisory(g, ecosystem="pip", package="langchain")
    assert adv is not None
    assert adv["id"] == "GHSA-aaaa-bbbb-cccc"
    assert adv["severity"] == "CRITICAL"
    assert adv["category"] == "framework_advisory"
    assert adv["published"] == "2026-04-01"
    # Title-keyword mapped Q-control
    assert adv["acp_control"] == "Q29_InjectionFirewall"


def test_ghsa_translator_returns_none_acp_control_for_unrelated_topic():
    """Conservative no-fabrication: if the title has no recognised
    keywords, leave acp_control empty rather than guessing."""
    g = {
        "ghsa_id": "GHSA-x",
        "summary": "Some unrelated bug",
        "severity": "low",
        "description": "no AI keywords here",
    }
    adv = fetcher._ghsa_to_advisory(g, ecosystem="pip", package="other")
    assert adv["acp_control"] == ""


# ── Gate 3: upsert idempotency ─────────────────────────────────────────

def test_upsert_same_id_refreshes_not_duplicates(session):
    a1 = {
        "id": "GHSA-test-1", "title": "v1", "severity": "HIGH",
        "category": "framework_advisory", "summary": "first",
    }
    inserted, updated = fetcher.upsert_fetched_advisories(session, [a1])
    assert (inserted, updated) == (1, 0)

    a2 = {**a1, "title": "v2", "summary": "second"}
    inserted, updated = fetcher.upsert_fetched_advisories(session, [a2])
    assert (inserted, updated) == (0, 1)

    rows = session.query(ThreatIntelFetchedModel).all()
    assert len(rows) == 1
    assert rows[0].data["title"] == "v2"


def test_upsert_skips_advisories_without_id(session):
    bad = [{"title": "no id", "severity": "HIGH"}]
    inserted, updated = fetcher.upsert_fetched_advisories(session, bad)
    assert (inserted, updated) == (0, 0)


# ── Gate 4: prune expired rows ─────────────────────────────────────────

def test_prune_drops_only_past_expires(session):
    now = datetime.utcnow()
    session.add(ThreatIntelFetchedModel(
        id="alive", source="test", severity="HIGH", category="x",
        data_json="{}", fetched_at=now,
        expires_at=now + timedelta(days=10),
    ))
    session.add(ThreatIntelFetchedModel(
        id="expired", source="test", severity="HIGH", category="x",
        data_json="{}", fetched_at=now - timedelta(days=120),
        expires_at=now - timedelta(days=30),
    ))
    session.add(ThreatIntelFetchedModel(
        id="no_expiry", source="test", severity="HIGH", category="x",
        data_json="{}", fetched_at=now, expires_at=None,
    ))
    session.commit()

    n = fetcher.prune_expired(session, now=now)
    assert n == 1

    remaining = {r.id for r in session.query(ThreatIntelFetchedModel).all()}
    assert remaining == {"alive", "no_expiry"}


# ── Gate 5: merge — seed wins on id collisions ─────────────────────────

def test_merge_seed_and_fetched_dedupes_on_id():
    seed = [
        {"id": "OWASP-LLM-01", "category": "owasp_llm_top10", "title": "seed v"},
        {"id": "SEED-ONLY", "category": "owasp_llm_top10", "title": "seed only"},
    ]
    fetched = [
        # Same id as seed — must NOT replace seed entry
        {"id": "OWASP-LLM-01", "category": "framework_advisory", "title": "fetched v"},
        {"id": "GHSA-NEW", "category": "framework_advisory", "title": "new"},
    ]
    merged = intel._merge_seed_and_fetched(seed, fetched)
    by_id = {a["id"]: a for a in merged}

    assert "OWASP-LLM-01" in by_id
    assert by_id["OWASP-LLM-01"]["title"] == "seed v", (
        "Seed must win on id collision — curated entries are authoritative"
    )
    assert by_id["GHSA-NEW"]["title"] == "new"
    assert by_id["SEED-ONLY"]["title"] == "seed only"
    assert len(merged) == 3


def test_merge_drops_entries_without_id():
    seed = [{"id": "SEED-1", "category": "x", "title": "ok"}]
    fetched = [
        {"category": "x", "title": "no id"},  # dropped
        {"id": "GHSA-1", "category": "x", "title": "ok"},
    ]
    merged = intel._merge_seed_and_fetched(seed, fetched)
    assert {a["id"] for a in merged} == {"SEED-1", "GHSA-1"}
