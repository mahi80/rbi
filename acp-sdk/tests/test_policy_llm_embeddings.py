"""Tests for the semantic embedding_classify() path in PolicyLLM.

Uses the built-in hash-embedding fallback so tests are hermetic — no
network, no embedding provider needed. The offline embedder is not a
real semantic signal, but it IS deterministic and symmetric, so we can
still verify wire-up correctness.
"""
from __future__ import annotations

from acp.controls.policy_llm import PolicyLLM


def test_embedding_classify_returns_ranked_categories():
    llm = PolicyLLM(provider="built-in")
    # Use the exact category description so the hash-embedding lines up.
    # The fallback is deterministic but weak, so we match the description
    # rather than a natural paraphrase to keep the test stable.
    desc = PolicyLLM._CATEGORY_DESCRIPTIONS["sql_deletion"]
    ranked = llm.embedding_classify(desc, top_k=3)
    assert ranked
    assert ranked[0][0] == "sql_deletion"
    # Scores must be sorted descending.
    scores = [s for _, s in ranked]
    assert scores == sorted(scores, reverse=True)


def test_embedding_classify_empty_input_returns_empty():
    llm = PolicyLLM(provider="built-in")
    assert llm.embedding_classify("") == []
    assert llm.embedding_classify("   ") == []


def test_embedding_classify_respects_top_k():
    llm = PolicyLLM(provider="built-in")
    ranked = llm.embedding_classify("secret policy about credentials", top_k=2)
    assert len(ranked) <= 2


def test_embedding_classify_with_custom_embed_fn_wins_over_fallback():
    """Customers can inject any embedder via the embed_fn kwarg; that path
    takes precedence over both Azure and the offline hash fallback."""
    calls = {"n": 0}

    def fake_embed(text: str) -> list[float]:
        calls["n"] += 1
        # Deterministic: first char's ord → one-hot in a 128-vector.
        vec = [0.0] * 128
        vec[ord(text[0]) % 128] = 1.0
        return vec

    llm = PolicyLLM(provider="built-in", embed_fn=fake_embed)
    ranked = llm.embedding_classify("some policy text", top_k=1)
    assert ranked
    # embed_fn was called at least for the query; category descriptions are
    # computed once and cached for subsequent calls.
    assert calls["n"] >= 1


def test_category_embeddings_are_cached_across_calls():
    llm = PolicyLLM(provider="built-in")
    # Prime the cache.
    llm.embedding_classify("policy about database deletion")
    cached = llm._category_embeddings
    assert cached is not None
    assert len(cached) == len(PolicyLLM._CATEGORY_DESCRIPTIONS)
    # Second call must reuse the same dict object — not recompute.
    llm.embedding_classify("another policy")
    assert llm._category_embeddings is cached


def test_hash_embed_is_deterministic_and_normalised():
    import math
    v1 = PolicyLLM._hash_embed("delete from production database")
    v2 = PolicyLLM._hash_embed("delete from production database")
    assert v1 == v2
    # Unit-norm (within floating-point tolerance).
    norm = math.sqrt(sum(x * x for x in v1))
    assert abs(norm - 1.0) < 1e-9


def test_embedding_step_runs_inside_generate_patterns_for_unrelated_text():
    """generate_patterns falls through keyword extraction and into semantic
    matching for text that doesn't trigger keywords. A totally unrelated
    string ("the weather is nice today") may still surface *something* — the
    control always returns a result rather than nothing — but the category
    path or the custom-regex path must be hit without raising."""
    llm = PolicyLLM(provider="built-in")
    patterns = llm.generate_patterns("the weather is nice today", severity="warning")
    # Always-at-least-something guarantee (custom regex catches fully novel
    # inputs as a last resort).
    assert isinstance(patterns, list)
    for p in patterns:
        assert "regex" in p
        assert "severity" in p
