"""v58.5 — semantic-memory tests.

Cover the gates that matter for the "have we seen this before?" path:
  1. Embed-tick: NULL embeddings get filled, batch limit is respected
  2. Embedding determinism: same text → same hash-fallback vector
  3. Cosine: identical vectors score 1.0; orthogonal score 0
  4. Recall: returns top-N most-similar past alerts, ordered desc
  5. Recall: empty corpus returns []
  6. Recall: query that tokenises to nothing returns []
  7. Embedding-model field tracks which embedder produced the vector
  8. Recall ignores rows whose embedding is malformed (defensive)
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

import mascot_memory as mem  # noqa: E402
from db import Base, MascotAlertModel  # noqa: E402


@pytest.fixture()
def session(monkeypatch):
    # Ensure no stray Ollama URL is set so tests use the deterministic
    # hash fallback embedder. Otherwise a flaky Ollama affects results.
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


def _seed_alert(
    session, *, alert_id: str, title: str, message: str = "",
    issue_type: str = "control_spike", severity: str = "HIGH",
    created_at: datetime | None = None,
    embedding: list[float] | None = None,
    embedding_model: str | None = None,
) -> MascotAlertModel:
    row = MascotAlertModel(
        id=alert_id,
        severity=severity,
        issue_type=issue_type,
        agent_id="ag-test",
        title=title,
        message=message,
        action_cta_json="[]",
        context_json="{}",
        signature=f"sig:{alert_id}",
        created_at=created_at or datetime.utcnow() - timedelta(days=1),
        embedding_json=(json.dumps(embedding) if embedding is not None else None),
        embedding_model=embedding_model,
    )
    session.add(row)
    return row


# ── Gate 1: embed-tick fills NULL embeddings, respects batch ─────────────


def test_embed_unembedded_alerts_fills_null_rows(session):
    _seed_alert(session, alert_id="a1", title="Q14 fired on LoanBot")
    _seed_alert(session, alert_id="a2", title="Q11 budget runaway")
    session.commit()

    n = mem.embed_unembedded_alerts(session, batch=10)
    assert n == 2

    rows = session.query(MascotAlertModel).all()
    assert all(r.embedding_json is not None for r in rows)
    # Each one stores a non-empty list
    for r in rows:
        vec = json.loads(r.embedding_json)
        assert isinstance(vec, list)
        assert len(vec) == mem.DEFAULT_DIM


def test_embed_unembedded_alerts_respects_batch_limit(session):
    for i in range(5):
        _seed_alert(session, alert_id=f"x{i}", title=f"alert {i}")
    session.commit()

    n = mem.embed_unembedded_alerts(session, batch=2)
    assert n == 2
    embedded = (
        session.query(MascotAlertModel)
        .filter(MascotAlertModel.embedding_json.isnot(None))
        .count()
    )
    assert embedded == 2


def test_embed_unembedded_alerts_skips_already_embedded(session):
    """A row that already has embedding_json must NOT be re-embedded."""
    pre_vec = [0.5] * mem.DEFAULT_DIM
    _seed_alert(
        session, alert_id="prev", title="already done",
        embedding=pre_vec, embedding_model="manual:v1",
    )
    session.commit()
    n = mem.embed_unembedded_alerts(session, batch=10)
    assert n == 0
    row = session.get(MascotAlertModel, "prev")
    assert row.embedding_model == "manual:v1"
    assert json.loads(row.embedding_json) == pre_vec


# ── Gate 2 + 7: deterministic hash embedder + model id ──────────────────


def test_hash_embedder_is_deterministic(monkeypatch):
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    v1, m1 = mem.embed_text("PII leak on LoanBot at 03:14")
    v2, m2 = mem.embed_text("PII leak on LoanBot at 03:14")
    assert v1 == v2
    assert m1 == m2 == mem.FALLBACK_MODEL_ID


def test_hash_embedder_different_text_differs(monkeypatch):
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    v1, _ = mem.embed_text("Q14 Fairness fired")
    v2, _ = mem.embed_text("Q11 Cost burning fast")
    assert v1 != v2


def test_hash_embedder_handles_empty_text(monkeypatch):
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    v, _ = mem.embed_text("")
    assert v == [0.0] * mem.DEFAULT_DIM


# ── Gate 3: cosine ──────────────────────────────────────────────────────


def test_cosine_identical_vectors_is_one():
    v = [1.0, 2.0, 3.0]
    assert abs(mem.cosine(v, v) - 1.0) < 1e-9


def test_cosine_orthogonal_vectors_is_zero():
    v1 = [1.0, 0.0, 0.0]
    v2 = [0.0, 1.0, 0.0]
    assert mem.cosine(v1, v2) == 0.0


def test_cosine_zero_vector_returns_zero():
    assert mem.cosine([0.0, 0.0], [1.0, 1.0]) == 0.0
    assert mem.cosine([1.0], []) == 0.0


# ── Gate 4 + 8: recall ─────────────────────────────────────────────────


def test_recall_returns_most_similar_first(session, monkeypatch):
    """Identical-text alert should sort above a different-text alert
    when we query for the matching keywords."""
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    target_text = "PII leak on LoanBot caught by Q25"
    other_text = "Cost budget exceeded by Q11"
    _seed_alert(session, alert_id="match", title=target_text,
                created_at=datetime.utcnow() - timedelta(days=2))
    _seed_alert(session, alert_id="other", title=other_text,
                created_at=datetime.utcnow() - timedelta(days=2))
    session.commit()
    mem.embed_unembedded_alerts(session, batch=10)

    results = mem.recall(session, query="PII leak LoanBot Q25", limit=5)
    assert len(results) >= 1
    # The exact-match-text row scores highest
    assert results[0]["alert"]["id"] == "match"


def test_recall_empty_corpus_returns_empty(session):
    out = mem.recall(session, query="anything")
    assert out == []


def test_recall_only_blank_query_returns_empty(session):
    _seed_alert(session, alert_id="x", title="t",
                embedding=[0.5] * mem.DEFAULT_DIM)
    session.commit()
    assert mem.recall(session, query="") == []
    assert mem.recall(session, query="   ") == []


def test_recall_skips_malformed_embeddings(session, monkeypatch):
    """A row whose embedding_json failed to deserialise (legacy bug,
    truncated string, garbage) must NOT crash recall — just be skipped."""
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    # Good row
    _seed_alert(session, alert_id="good", title="real PII alert text",
                created_at=datetime.utcnow() - timedelta(days=1))
    # Garbage embedding
    _seed_alert(
        session, alert_id="bad", title="should be skipped",
        created_at=datetime.utcnow() - timedelta(days=1),
        embedding_model=mem.FALLBACK_MODEL_ID,
    )
    session.commit()
    # Manually corrupt the bad row's embedding_json
    bad = session.get(MascotAlertModel, "bad")
    bad.embedding_json = "not-valid-json"
    session.commit()

    mem.embed_unembedded_alerts(session, batch=10)  # embeds "good"

    results = mem.recall(session, query="PII alert text")
    assert all(r["alert"]["id"] != "bad" for r in results)


def test_recall_respects_days_window(session, monkeypatch):
    """An alert older than the days window must NOT be returned."""
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    _seed_alert(session, alert_id="recent", title="fresh PII alert",
                created_at=datetime.utcnow() - timedelta(days=5))
    _seed_alert(session, alert_id="ancient", title="ancient PII alert",
                created_at=datetime.utcnow() - timedelta(days=200))
    session.commit()
    mem.embed_unembedded_alerts(session, batch=10)

    results = mem.recall(session, query="PII alert", days=30)
    ids = {r["alert"]["id"] for r in results}
    assert "recent" in ids
    assert "ancient" not in ids


def test_recall_caps_at_limit(session, monkeypatch):
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    for i in range(10):
        _seed_alert(session, alert_id=f"a{i}", title="similar pii alert text",
                    created_at=datetime.utcnow() - timedelta(days=2))
    session.commit()
    mem.embed_unembedded_alerts(session, batch=20)

    results = mem.recall(session, query="similar pii alert text", limit=3)
    assert len(results) <= 3


# ── v59.6 — embedding-dim validation + tighter recall threshold ─────────


def test_ollama_dim_mismatch_falls_back_to_hash(monkeypatch):
    """If `ACP_OLLAMA_EMBED_MODEL` is set to a model whose output dim
    differs from DEFAULT_DIM (e.g. mxbai-embed-large is 1024), the
    Ollama path must refuse the vector and the public `embed_text` must
    fall back to the hash embedder. Otherwise cosine against existing
    384-dim rows would silently truncate and recall results would be junk.
    """
    monkeypatch.setenv("ACP_OLLAMA_URL", "http://test-ollama:11434")
    # Reset the "log once" cache so the test can re-trigger the path.
    mem._DIM_MISMATCH_LOGGED.clear()

    class _FakeResp:
        status_code = 200
        def json(self):
            # 768-dim instead of 384.
            return {"embedding": [0.01] * 768}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def post(self, *args, **kwargs): return _FakeResp()

    import httpx
    monkeypatch.setattr(httpx, "Client", _FakeClient)

    vec, model_id = mem.embed_text("hello world")
    # Vector length is DEFAULT_DIM (came from the hash fallback).
    assert len(vec) == mem.DEFAULT_DIM
    # Model id reflects the fallback, NOT the Ollama branch.
    assert model_id == mem.FALLBACK_MODEL_ID
    # The dim-mismatch was logged exactly once.
    assert (mem.OLLAMA_EMBED_MODEL, 768) in mem._DIM_MISMATCH_LOGGED


def test_recall_min_score_default_is_30pct(session, monkeypatch):
    """v59.6 — bumped from 0.05 to 0.30. Verify a near-orthogonal pair
    (one shared token between long alert and short query) is now
    correctly *excluded* from recall by default but still surfaces
    when the caller passes a looser threshold.
    """
    monkeypatch.delenv("ACP_OLLAMA_URL", raising=False)
    # Long alert text where only one token overlaps with the query.
    _seed_alert(
        session, alert_id="weak",
        title="alpha beta gamma delta epsilon zeta eta theta iota kappa "
              "lambda omicron rho sigma tau upsilon phi chi psi omega",
        created_at=datetime.utcnow() - timedelta(days=1),
    )
    session.commit()
    mem.embed_unembedded_alerts(session, batch=10)

    # Single-token overlap with a 20-token alert → cosine ≈ 1/sqrt(20) ≈ 0.224
    out_default = mem.recall(session, query="alpha")
    assert out_default == [], (
        "weak overlap (single shared token, ≈0.22 cosine) must be "
        "excluded at the new 0.30 default"
    )

    # Loose threshold reveals the same row.
    out_loose = mem.recall(session, query="alpha", min_score=0.05)
    assert any(r["alert"]["id"] == "weak" for r in out_loose), \
        "explicit min_score=0.05 should still surface the weak match"
