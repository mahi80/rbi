"""Mascot semantic memory — v58.5.

Lets Q answer "have we seen this before?" by retrieving the most-similar
past mascot_alerts to a query (or to a freshly-emitted alert). Two
moving parts:

1. **Embedding** — `embed_text(s)` returns a 384-dim float vector.
   Uses Ollama's `nomic-embed-text` model when `ACP_OLLAMA_URL` is set
   and the model is available; falls back to a deterministic
   token-hashing embedder otherwise so unit tests + cold-start work.

2. **Recall** — `recall(session, query, limit)` embeds the query and
   returns the top-N most-cosine-similar past alerts. Brute-force
   in-Python over the buffer; the current scale (tens of alerts/day)
   makes this sub-millisecond. When volume grows past ~10K rows,
   migrate to pgvector under the same API surface.

The embed-tick worker (called from the rogue scheduler) batches up
to N unembedded alerts per tick so embedding cost is amortized over
time and a slow Ollama doesn't block the scanner.

Mythos vision invariant: PII-redacted text only. The alert.title +
alert.message that go into the embedder have already been through
``ai_rogue_detector.enrich_alert`` → PII redaction by the time they
land in the table.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from datetime import datetime, timedelta
from typing import Iterable, Sequence

logger = logging.getLogger("acp.mascot_memory")


# ── Config ──────────────────────────────────────────────────────────────

DEFAULT_DIM: int = 384  # matches nomic-embed-text default
OLLAMA_EMBED_MODEL: str = os.environ.get(
    "ACP_OLLAMA_EMBED_MODEL", "nomic-embed-text",
)
OLLAMA_TIMEOUT_SEC: float = 5.0
EMBED_BATCH_PER_TICK: int = 10  # how many unembedded rows to do per scheduler tick
RECALL_DEFAULT_DAYS: int = 90   # how far back recall() looks


# Fallback embedding model id — recorded in mascot_alerts.embedding_model
# so re-embedding on upgrade can detect "this row was hashed, swap it".
FALLBACK_MODEL_ID = "fallback-hash:v1"

# v59.6 — log dim-mismatch errors at most once per process (one log per
# distinct (model_id, returned_dim) pair). Spamming the log on every tick
# when the operator changed `ACP_OLLAMA_EMBED_MODEL` to a different-dim
# model would obscure real errors.
_DIM_MISMATCH_LOGGED: set[tuple[str, int]] = set()

# v59.6 — log recall-drift warnings at most once per (skipped-count) per
# process. When the operator changes the embedding model, existing rows
# carry stale vectors; recall() filters them out and logs once.
_RECALL_DRIFT_LOGGED: set[int] = set()


# ── Embedding ───────────────────────────────────────────────────────────


def _ollama_url() -> str:
    return (os.environ.get("ACP_OLLAMA_URL") or "").rstrip("/")


def _embed_via_ollama(text: str) -> tuple[list[float], str] | None:
    """Try Ollama embeddings. Returns ``(vector, model_id)`` on success,
    ``None`` on any failure (network, parse, missing model). The caller
    falls back to the hash embedder."""
    base = _ollama_url()
    if not base:
        return None
    try:
        import httpx  # already in requirements.txt
    except Exception as e:  # noqa: BLE001
        logger.debug("httpx unavailable (%s)", e)
        return None
    try:
        url = f"{base}/api/embeddings"
        with httpx.Client(timeout=OLLAMA_TIMEOUT_SEC) as client:
            resp = client.post(url, json={
                "model": OLLAMA_EMBED_MODEL,
                "prompt": text,
            })
        if resp.status_code != 200:
            logger.debug(
                "ollama embed returned %d for %s",
                resp.status_code, OLLAMA_EMBED_MODEL,
            )
            return None
        data = resp.json()
        embedding = data.get("embedding")
        if not isinstance(embedding, list) or not embedding:
            return None
        # Coerce ints / numpy floats to plain Python floats for json-serialisation.
        vec = [float(x) for x in embedding]
        # v59.6 — guard against operator swapping ACP_OLLAMA_EMBED_MODEL to
        # a model with different output dim (e.g. mxbai-embed-large is
        # 1024). Cosine similarity against existing 384-dim rows would
        # silently truncate; recall results would be junk. Refuse the
        # vector → caller falls back to the hash embedder which always
        # honours DEFAULT_DIM.
        if len(vec) != DEFAULT_DIM:
            key = (OLLAMA_EMBED_MODEL, len(vec))
            if key not in _DIM_MISMATCH_LOGGED:
                _DIM_MISMATCH_LOGGED.add(key)
                logger.error(
                    "ollama embedding dim mismatch: model=%r returned %d-dim "
                    "vector, expected %d (DEFAULT_DIM). Falling back to hash "
                    "embedder. Set ACP_OLLAMA_EMBED_MODEL to a 384-dim model "
                    "(e.g. nomic-embed-text) or re-embed all rows for the "
                    "new dim.",
                    OLLAMA_EMBED_MODEL, len(vec), DEFAULT_DIM,
                )
            return None
        return vec, f"{OLLAMA_EMBED_MODEL}:ollama"
    except Exception as e:  # noqa: BLE001
        logger.debug("ollama embed failed (%s)", e)
        return None


def _embed_via_hash(text: str, *, dim: int = DEFAULT_DIM) -> list[float]:
    """Deterministic token-hash embedder. Bag-of-words: hash each token
    into a bucket, increment, normalise to unit length.

    NOT semantically meaningful — two unrelated sentences with the same
    tokens score high. But: deterministic, dependency-free, identical
    across processes, useful for tests and cold-start. Switches to a
    real model the moment Ollama nomic-embed-text is reachable."""
    text = (text or "").lower()
    if not text:
        return [0.0] * dim
    # Simple tokenisation — split on non-alpha. Cheap and stable.
    tokens = [t for t in _tokenise(text) if t]
    if not tokens:
        return [0.0] * dim
    vec = [0.0] * dim
    for tok in tokens:
        h = hashlib.sha256(tok.encode("utf-8")).digest()
        # Use 4 bytes for the bucket index to spread evenly.
        idx = int.from_bytes(h[:4], byteorder="big") % dim
        vec[idx] += 1.0
    # L2 normalise so cosine ≡ dot product later.
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _tokenise(text: str) -> list[str]:
    """Cheap tokeniser. Strips punctuation, lowercases, drops len ≤ 2."""
    out: list[str] = []
    cur: list[str] = []
    for ch in text:
        if ch.isalnum() or ch == "_":
            cur.append(ch)
        else:
            if cur:
                tok = "".join(cur)
                if len(tok) > 2:
                    out.append(tok)
                cur = []
    if cur:
        tok = "".join(cur)
        if len(tok) > 2:
            out.append(tok)
    return out


def embed_text(text: str) -> tuple[list[float], str]:
    """Public embedding API. Tries Ollama first; falls back to the
    deterministic hash embedder. Returns ``(vector, model_id)``."""
    via_ollama = _embed_via_ollama(text or "")
    if via_ollama is not None:
        return via_ollama
    return (_embed_via_hash(text or ""), FALLBACK_MODEL_ID)


def embed_alert_text(alert) -> str:
    """The text we embed per alert: title + message + issue_type. Keeps
    the input compact (under typical embed input limits) and grounded in
    what the operator actually reads."""
    title = (getattr(alert, "title", None) or "")[:200]
    msg = (getattr(alert, "message", None) or "")[:600]
    issue = getattr(alert, "issue_type", None) or ""
    return f"{title}\n{msg}\n[issue:{issue}]".strip()


# ── Cosine similarity ──────────────────────────────────────────────────


def cosine(v1: Sequence[float], v2: Sequence[float]) -> float:
    """Cosine similarity. 0 when either vector is zero. Symmetric.
    Returns a float in [-1, 1] (assuming non-negative-projected
    embeddings, typically [0, 1])."""
    if not v1 or not v2:
        return 0.0
    n = min(len(v1), len(v2))
    dot = 0.0
    n1 = 0.0
    n2 = 0.0
    for i in range(n):
        a = float(v1[i])
        b = float(v2[i])
        dot += a * b
        n1 += a * a
        n2 += b * b
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (math.sqrt(n1) * math.sqrt(n2))


# ── Embed-tick worker ──────────────────────────────────────────────────


def embed_unembedded_alerts(
    session, *,
    batch: int = EMBED_BATCH_PER_TICK,
    now: datetime | None = None,
) -> int:
    """Find up to ``batch`` mascot_alerts with NULL embedding_json and
    embed them in-process. Returns the number of rows updated.

    Designed to be called from the same scheduler tick that runs the
    rogue scanner — cheap when there's nothing to do (a single COUNT
    query). Fail-quiet on any error; partial progress is fine because
    each row's UPDATE is independent."""
    try:
        from db import MascotAlertModel
        rows = (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.embedding_json.is_(None))
            .order_by(MascotAlertModel.created_at.desc())
            .limit(max(1, int(batch)))
            .all()
        )
        n = 0
        for row in rows:
            try:
                vec, model_id = embed_text(embed_alert_text(row))
                row.embedding_json = json.dumps(vec)
                row.embedding_model = model_id[:64]
                n += 1
            except Exception as e:  # noqa: BLE001
                logger.debug("embed row %s failed: %s", row.id, e)
                continue
        if n:
            session.commit()
        return n
    except Exception as e:  # noqa: BLE001
        logger.warning("embed_unembedded_alerts failed: %s", e)
        try:
            session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return 0


# ── Recall ─────────────────────────────────────────────────────────────


def recall(
    session, *,
    query: str,
    limit: int = 5,
    days: int = RECALL_DEFAULT_DAYS,
    now: datetime | None = None,
    min_score: float = 0.30,
) -> list[dict]:
    """Return up to ``limit`` past mascot_alerts most-similar to ``query``.

    Each entry in the returned list:
        {"alert": {<to_dict()>}, "score": float, "model": str}

    Brute-force cosine over the lookback buffer (last ``days`` of alerts
    that have an embedding_json). Cheap at current scale; swap to
    pgvector when the buffer routinely exceeds ~10K rows.

    When the query embedder produces a zero vector (e.g., empty query
    after tokenisation), returns []. When NO past alert has an
    embedding yet (cold-start), returns [] — caller should handle the
    "no memory yet" state in the UI/chat.

    ``min_score`` default is 0.30 (v59.6). The hash-fallback embedder
    is bag-of-tokens; two unrelated alerts that share a single common
    token can score around 0.05–0.20, so the previous 0.05 threshold
    surfaced many false-positive matches. Real semantic matches via
    nomic-embed-text comfortably reach ≥ 0.30. Callers that want
    looser matching can pass ``min_score=0.1`` explicitly."""
    if not query or not query.strip():
        return []

    try:
        from db import MascotAlertModel
    except Exception:  # noqa: BLE001
        return []

    query_vec, query_model = embed_text(query)
    if not any(query_vec):
        return []

    now = now or datetime.utcnow()
    cutoff = now - timedelta(days=max(1, int(days)))

    try:
        rows = (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.created_at >= cutoff)
            .filter(MascotAlertModel.embedding_json.isnot(None))
            .all()
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("recall query failed: %s", e)
        return []

    # v59.6 — embedding-model-drift guard. When the operator switches
    # `ACP_OLLAMA_EMBED_MODEL` to a different model (or upgrades from
    # the hash-fallback to real Ollama), existing rows carry the OLD
    # model's vectors. Their dimensions may differ; even when they
    # match, comparing across models produces meaningless cosine scores.
    # Skip rows whose embedding_model differs from the current query
    # model. The operator can re-embed via the embed-tick worker (which
    # already uses the current model on every call). Logged once per
    # process to surface the drift without spamming.
    query_dim = len(query_vec)
    skipped_drift = 0
    scored: list[tuple[float, MascotAlertModel, str]] = []
    for row in rows:
        try:
            row_model = (row.embedding_model or "").strip()
            if row_model and row_model != query_model:
                skipped_drift += 1
                continue
            vec = json.loads(row.embedding_json or "[]") or []
            if not isinstance(vec, list):
                continue
            # Defence-in-depth: even when model_id matches, ensure dims
            # line up. Mismatched dims would torrent garbage similarity
            # scores; cosine() truncates to min(len), so a 384-vs-768
            # comparison would silently use only the first 384 floats.
            if len(vec) != query_dim:
                skipped_drift += 1
                continue
            score = cosine(query_vec, vec)
            if score >= min_score:
                scored.append((score, row, row.embedding_model or ""))
        except Exception:  # noqa: BLE001
            continue
    if skipped_drift and skipped_drift not in _RECALL_DRIFT_LOGGED:
        _RECALL_DRIFT_LOGGED.add(skipped_drift)
        logger.warning(
            "recall: skipped %d row(s) with embedding_model != %r — "
            "re-run the embed-tick to refresh stale vectors",
            skipped_drift, query_model,
        )

    scored.sort(key=lambda t: t[0], reverse=True)
    out: list[dict] = []
    for score, row, model in scored[: max(1, int(limit))]:
        out.append({
            "alert": row.to_dict(),
            "score": round(float(score), 4),
            "model": model,
        })
    return out


__all__ = [
    "DEFAULT_DIM",
    "OLLAMA_EMBED_MODEL",
    "FALLBACK_MODEL_ID",
    "EMBED_BATCH_PER_TICK",
    "RECALL_DEFAULT_DAYS",
    "embed_text",
    "embed_alert_text",
    "cosine",
    "embed_unembedded_alerts",
    "recall",
]
