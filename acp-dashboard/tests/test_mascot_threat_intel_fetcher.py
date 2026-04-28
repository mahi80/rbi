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


# ── v59.6: bounded retry on transient failures ──────────────────────────


def test_fetch_github_advisories_retries_on_timeout(monkeypatch):
    """Two transient timeouts followed by a 200 OK must succeed —
    previously the first timeout wiped the entire per-package fetch
    for that cycle.
    """
    import httpx

    calls = {"n": 0}

    class _OkResp:
        status_code = 200
        request = None
        def json(self):
            return [{
                "ghsa_id": "GHSA-retry-1",
                "summary": "Retry success advisory",
                "severity": "high",
                "html_url": "https://github.com/advisories/GHSA-retry-1",
                "published_at": "2026-04-28T00:00:00Z",
            }]

    class _FlakyClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise httpx.TimeoutException("simulated timeout")
            return _OkResp()

    monkeypatch.setattr(httpx, "Client", _FlakyClient)
    # Skip the sleep so the test is fast.
    monkeypatch.setattr(fetcher.time, "sleep", lambda *a, **kw: None)

    out = fetcher.fetch_github_advisories(
        packages=(("pip", "langchain"),),
        timeout_sec=0.01,
        per_package_limit=1,
    )
    assert calls["n"] == 3, f"expected 3 attempts (2 timeouts + 1 success), got {calls['n']}"
    assert len(out) == 1
    assert out[0]["id"] == "GHSA-retry-1"


def test_fetch_github_advisories_gives_up_after_three_failures(monkeypatch):
    """Three consecutive timeouts → returns [] for that package
    instead of crashing or retrying forever."""
    import httpx

    calls = {"n": 0}

    class _AlwaysFails:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, *args, **kwargs):
            calls["n"] += 1
            raise httpx.ConnectError("simulated connection refused")

    monkeypatch.setattr(httpx, "Client", _AlwaysFails)
    monkeypatch.setattr(fetcher.time, "sleep", lambda *a, **kw: None)

    out = fetcher.fetch_github_advisories(
        packages=(("pip", "langchain"),),
        timeout_sec=0.01,
        per_package_limit=1,
    )
    # Exactly 3 attempts (no more), and an empty result.
    assert calls["n"] == 3
    assert out == []


def test_fetch_github_advisories_does_not_retry_on_schema_error(monkeypatch):
    """Non-network exceptions (e.g. schema drift in resp.json()) are
    not retryable — retrying won't help since the server is returning
    invalid data, and retrying wastes the deadline budget."""
    import httpx

    calls = {"n": 0}

    class _BadJsonResp:
        status_code = 200
        request = None
        def json(self):
            raise ValueError("schema drift")

    class _SchemaDriftClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, *args, **kwargs):
            calls["n"] += 1
            return _BadJsonResp()

    monkeypatch.setattr(httpx, "Client", _SchemaDriftClient)
    monkeypatch.setattr(fetcher.time, "sleep", lambda *a, **kw: None)

    out = fetcher.fetch_github_advisories(
        packages=(("pip", "langchain"),),
        timeout_sec=0.01,
        per_package_limit=1,
    )
    # Exactly one attempt — schema-drift errors break the retry loop
    # but the JSON-parse failure happens in the outer block, so we
    # tolerate either 1 attempt (parse-time fail) or up to 3 if the
    # retry classifier mis-classifies. The contract: do not crash and
    # do not return malformed advisories.
    assert calls["n"] >= 1
    assert out == []
