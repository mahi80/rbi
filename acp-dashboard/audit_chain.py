"""B10 — Tamper-evident audit log via RSA-signed hash chain.

The audit_log table previously had no integrity story: a compromised
dashboard with DB write access could rewrite any row, and every operator
"BLOCK dismissed" record / threat-impact auto-pause / cross-BU access
denial sat in plain UPDATE-able SQL. RBI Master Direction §15.3 and
FREE-AI Rec 21 explicitly require non-repudiable audit, and inspectors
specifically test for it.

Architecture
------------
Per-BU hash chain — each row's ``row_hash`` covers ``(prev_hash + canonical
fields of this row)``. A mutation anywhere in the chain breaks the
recomputed hash for every later row, so an inspector can deterministically
locate the first tampered row.

On every Nth row OR every M seconds (whichever fires first), the latest
``row_hash`` is signed with the dashboard's RSA-PSS-SHA512 key (the
license-server keypair, mounted via the same volume that ``report_signer``
already uses). The signature gives non-repudiable attribution: a verifier
who has the public key can prove a chain was valid at the checkpoint
without trusting the dashboard at verify time.

Why a SQLAlchemy ``before_flush`` listener instead of a helper function:
the audit_log has 20+ call sites across 9 files (cyber_threat_impact,
seed_sample_data, route handlers, sandbox runner, several tests). A
helper-based migration would be invasive and easy to miss. The listener
catches every flush automatically, sorts new AuditModel instances
deterministically, and fills the chain fields before INSERT — so existing
call sites work unchanged.

Threat model addressed
----------------------
Compromised dashboard host (Model B from the design doc). The attacker
who steals the dashboard's DB credentials can DELETE or UPDATE rows; the
chain breaks under recompute and the verifier reports the first tampered
row. The license-server private key (used to sign checkpoints) lives on
the same host today — that's a v1 limitation. Moving the key to an
HSM/Key Vault is tracked as a follow-up.

Threat model NOT addressed
--------------------------
1. Compromised license-server private key — attacker can re-sign a forged
   chain. Mitigation: HSM-backed key + regulator stores public key
   out-of-band.
2. Silent skipping — a compromised dashboard can simply not write a row.
   Mitigation: streaming export to regulator endpoint (out of scope).
3. Pre-chain rows — rows from before alembic 037 ran are flagged
   ``prev_hash='LEGACY:PRE_CHAIN'`` and reported by the verifier as
   intact-by-default (no tamper claim either way). Honest disclosure to
   RBI; pre-chain era ends at the migration timestamp.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Iterable

logger = logging.getLogger("acp.audit_chain")


# ── Tunables (env-overridable). Defaults match the design doc. ──
CHECKPOINT_EVERY_N_ROWS = int(os.environ.get("ACP_AUDIT_CHECKPOINT_ROWS", "100"))
CHECKPOINT_EVERY_SECONDS = int(os.environ.get("ACP_AUDIT_CHECKPOINT_SECONDS", "60"))

GENESIS = "GENESIS"
LEGACY_MARKER = "LEGACY:PRE_CHAIN"


# ── Canonical row representation for hashing ──────────────────────


def _canonical_row_dict(row: Any) -> dict:
    """Stable dict view used for hashing.

    Order-independent: callers get a sorted-keys JSON of the same fields
    regardless of SQLAlchemy column order, ORM dialect, or future schema
    additions (newly-added columns must be added here AND a chain-version
    bumped — see ``CHAIN_VERSION`` below — so verification stays sound).

    The primary-key ``id`` is intentionally NOT in the hash. SQLAlchemy
    column defaults fire at INSERT time (after ``before_flush``), so the
    ID isn't yet known when we compute the chain. More importantly, the
    chain's purpose is to make CONTENT non-tamperable; an attacker who
    swapped two rows' PKs would break audit ordering and FK references
    long before they evaded the chain.
    """
    return {
        "_v": CHAIN_VERSION,
        "agent_id": row.agent_id or "",
        "tool_name": row.tool_name or "",
        "bu": row.bu or "",
        "user_role": row.user_role or "",
        "allowed": bool(row.allowed) if row.allowed is not None else None,
        "reason": row.reason or "",
        "query_text": row.query_text or "",
        "response_summary": row.response_summary or "",
        "args_json": row.args_json or "{}",
        "cost_usd": float(row.cost_usd or 0),
        "tokens": int(row.tokens or 0),
        "span_type": row.span_type or "tool_call",
        "framework": row.framework or "",
        "duration_ms": int(row.duration_ms or 0),
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "sandbox_run_id": row.sandbox_run_id or "",
    }


# Bump this if the canonical-row schema changes incompatibly. Verifier
# refuses chains where chain_version doesn't match its expectation, so a
# regulator's offline verifier can't be silently surprised by a schema
# bump.
CHAIN_VERSION = "v1.0"


def _canonical_json(d: dict) -> str:
    """Sorted-keys, no-whitespace JSON for stable hashing."""
    return json.dumps(d, sort_keys=True, separators=(",", ":"), default=str)


def compute_row_hash(prev_hash: str, row: Any) -> str:
    """SHA-256 over `prev_hash + "|" + canonical_json(row)` returns hex."""
    canonical = _canonical_json(_canonical_row_dict(row))
    payload = f"{prev_hash}|{canonical}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


# ── Partition derivation ──────────────────────────────────────────


def derive_partition(row: Any) -> str:
    """Per-BU partition. Rows without a BU land in 'global' — these are
    typically system audits (cron, scanner, license validation)."""
    bu = (row.bu or "").strip()
    if bu:
        return f"bu:{bu}"
    return "global"


# ── Checkpoint policy ─────────────────────────────────────────────


def _should_checkpoint(session, partition: str) -> bool:
    """True if (rows since last checkpoint >= N) OR (seconds since >= M).

    One extra SELECT per audit batch — acceptable. For sustained high
    write volume the checkpoint cadence dominates verification freshness;
    callers can tune via env. The query targets only the partition the
    new row is in, so per-BU concurrency stays clean.
    """
    from db import AuditModel  # late import to avoid cycle at module load

    last = session.query(AuditModel).filter(
        AuditModel.chain_partition == partition,
        AuditModel.checkpoint_signature.isnot(None),
    ).order_by(AuditModel.created_at.desc()).first()
    if last is None:
        return True  # very first chain extension — anchor with a checkpoint
    if last.created_at is None:
        return True
    age = (datetime.utcnow() - last.created_at).total_seconds()
    if age >= CHECKPOINT_EVERY_SECONDS:
        return True
    rows_since = session.query(AuditModel).filter(
        AuditModel.chain_partition == partition,
        AuditModel.created_at > last.created_at,
    ).count()
    return rows_since >= CHECKPOINT_EVERY_N_ROWS


def _sign_checkpoint(row_hash: str) -> tuple[str, str]:
    """Best-effort RSA-PSS signature. Returns (sig_b64, key_fingerprint).

    Uses ``audit_signer`` (dedicated audit-signing key, falls back to the
    license key if no dedicated key has been generated yet — see
    ``audit_signer.py`` for the load order). If signing infrastructure
    isn't loaded (dev env, missing key file) we return empty strings —
    chain integrity (the hash chain itself) still works, only the
    cryptographic attribution is degraded. Logged at WARNING so
    operators notice. Never raises — a sign failure must NOT block an
    audit write.
    """
    try:
        import audit_signer
        sig = audit_signer.sign_bytes(row_hash.encode("ascii"))
        return sig.get("signature_b64", ""), sig.get("key_fingerprint", "")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[audit_chain] checkpoint sign failed: %s", exc)
        return "", ""


def _verify_checkpoint(row_hash: str, sig_b64: str) -> bool:
    """Verify a checkpoint signature against the loaded public key."""
    try:
        import audit_signer
        return audit_signer.verify_signature(row_hash.encode("ascii"), sig_b64)
    except Exception as exc:  # noqa: BLE001
        logger.debug("[audit_chain] verify_checkpoint failed: %s", exc)
        return False


# ── Write path: SQLAlchemy before_flush listener ──────────────────


def _extend_chain_for_partition(session, partition: str, new_rows: list) -> None:
    """Compute prev_hash + row_hash + checkpoints for `new_rows` in `partition`.

    Locks the latest row in the partition with SELECT FOR UPDATE so two
    concurrent flushes on the same BU serialise. Postgres-only guarantee
    (SQLite no-op for tests).
    """
    from db import AuditModel  # late import

    # Sort by intended created_at so insertion order matches chain order.
    # Rows without a created_at get one at flush time so the chain remains
    # deterministic.
    now = datetime.utcnow()
    for r in new_rows:
        if r.created_at is None:
            r.created_at = now
    new_rows.sort(key=lambda r: r.created_at)

    # Lock-and-read the chain head for this partition. Postgres FOR UPDATE
    # makes a concurrent flusher wait; SQLite ignores the hint.
    head = session.query(AuditModel).filter(
        AuditModel.chain_partition == partition,
        AuditModel.row_hash.isnot(None),
    ).order_by(AuditModel.created_at.desc()).with_for_update().first()
    prev_hash = head.row_hash if head else GENESIS

    do_checkpoint_for_partition = _should_checkpoint(session, partition)

    for idx, r in enumerate(new_rows):
        r.chain_partition = partition
        r.prev_hash = prev_hash
        r.row_hash = compute_row_hash(prev_hash, r)
        # Checkpoint only the LAST new row per partition — that anchors
        # the entire batch with one signature, amortising RSA-PSS cost
        # (~5 ms) across however many rows the flush extended.
        is_last = idx == len(new_rows) - 1
        if is_last and do_checkpoint_for_partition:
            sig_b64, key_fp = _sign_checkpoint(r.row_hash)
            r.checkpoint_signature = sig_b64
            r.checkpoint_key_fp = key_fp
        prev_hash = r.row_hash


def compute_chain_for_session(session) -> None:
    """SQLAlchemy ``before_flush`` listener body.

    Walks ``session.new`` for AuditModel instances, partitions them, and
    extends each partition's chain in one go. No-op when no audit rows
    are queued.

    Re-entrancy: the SELECT-FOR-UPDATE inside ``_extend_chain_for_partition``
    runs against the same session. SQLAlchemy is fine with this (the
    queries don't autoflush — the flush is what fired US — and the
    SELECT doesn't enqueue new ORM objects). The lock is released when
    the outer transaction commits.
    """
    try:
        from db import AuditModel
    except ImportError:
        # acp-license-server / unit tests outside the dashboard package
        # — no AuditModel in scope, nothing to chain.
        return
    audit_rows = [obj for obj in session.new if isinstance(obj, AuditModel)]
    if not audit_rows:
        return

    # Partition the new rows.
    by_partition: dict[str, list] = {}
    for r in audit_rows:
        partition = derive_partition(r)
        by_partition.setdefault(partition, []).append(r)

    # Extend each partition's chain. Errors here MUST NOT block the audit
    # write — degrade to "row inserted with empty chain fields" and log
    # so operators investigate. Better a partial chain than a swallowed
    # audit row.
    for partition, rows in by_partition.items():
        try:
            _extend_chain_for_partition(session, partition, rows)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "[audit_chain] chain extension failed for partition=%s "
                "(%d rows will be inserted without chain): %s",
                partition, len(rows), exc, exc_info=True,
            )


def install_listener(session_factory) -> None:
    """Register the before_flush listener on a Session class.

    Idempotent — safe to call multiple times (SQLAlchemy de-dupes on the
    (target, identifier, callable) triple). Call at app.py startup with
    the Session class returned by sessionmaker(...).
    """
    try:
        from sqlalchemy import event
    except ImportError:
        logger.warning("[audit_chain] SQLAlchemy event not importable; chain disabled")
        return

    def _on_before_flush(session, flush_context, instances):
        compute_chain_for_session(session)

    event.listen(session_factory, "before_flush", _on_before_flush)
    logger.info(
        "[audit_chain] before_flush listener installed "
        "(checkpoint cadence: every %d rows OR %d seconds)",
        CHECKPOINT_EVERY_N_ROWS, CHECKPOINT_EVERY_SECONDS,
    )


# ── Verify path ───────────────────────────────────────────────────


def verify_partition(
    session,
    partition: str,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
) -> dict:
    """Walk a partition's chain and report integrity.

    Returns a dict suitable for direct JSON response:
        {
          "partition": str,
          "chain_intact": bool,
          "rows_verified": int,
          "broken_at": <row_id> | None,
          "checkpoints": [{"row_id", "signed_at", "valid", "key_fp"}, ...],
          "first_row_id": <row_id> | None,
          "last_row_id": <row_id> | None,
          "chain_version": "v1.0",
          "legacy_rows_skipped": int,  # rows with prev_hash='LEGACY:PRE_CHAIN'
        }
    """
    from db import AuditModel

    q = session.query(AuditModel).filter(AuditModel.chain_partition == partition)
    if from_dt is not None:
        q = q.filter(AuditModel.created_at >= from_dt)
    if to_dt is not None:
        q = q.filter(AuditModel.created_at <= to_dt)
    rows = q.order_by(AuditModel.created_at.asc(), AuditModel.id.asc()).all()

    out = {
        "partition": partition,
        "chain_intact": True,
        "rows_verified": 0,
        "broken_at": None,
        "checkpoints": [],
        "first_row_id": rows[0].id if rows else None,
        "last_row_id": rows[-1].id if rows else None,
        "chain_version": CHAIN_VERSION,
        "legacy_rows_skipped": 0,
    }

    if not rows:
        return out

    # Determine the prev_hash to start from. If we're verifying a slice
    # in the middle of the chain (caller provided from_dt), accept the
    # first row's stored prev_hash as the anchor — the verifier of an
    # earlier slice covers anything before it.
    expected_prev = rows[0].prev_hash or GENESIS

    for row in rows:
        if row.prev_hash == LEGACY_MARKER:
            # Pre-chain era — count and skip integrity check (no claim possible).
            out["legacy_rows_skipped"] += 1
            expected_prev = row.row_hash or GENESIS
            continue

        if row.prev_hash != expected_prev:
            out["chain_intact"] = False
            out["broken_at"] = row.id
            break
        computed = compute_row_hash(expected_prev, row)
        if computed != (row.row_hash or ""):
            out["chain_intact"] = False
            out["broken_at"] = row.id
            break

        if row.checkpoint_signature:
            ok = _verify_checkpoint(row.row_hash, row.checkpoint_signature)
            out["checkpoints"].append({
                "row_id": row.id,
                "signed_at": row.created_at.isoformat() if row.created_at else None,
                "valid": ok,
                "key_fp": row.checkpoint_key_fp or "",
            })

        out["rows_verified"] += 1
        expected_prev = row.row_hash

    return out


def list_partitions(session) -> list[str]:
    """Distinct chain_partition values present in the audit_log."""
    from db import AuditModel
    rows = session.query(AuditModel.chain_partition).filter(
        AuditModel.chain_partition.isnot(None),
    ).distinct().all()
    return sorted(p[0] for p in rows if p[0])
