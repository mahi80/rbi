"""B10 — tests for the audit_log hash-chain.

Covers:
- happy path: chain extends correctly across rows
- tamper detection: a row mutation breaks recompute, verifier flags it
- partitioning: BUs are isolated chains
- legacy rows: pre-chain rows are reported as un-chained-but-intact
- checkpoint rows: signature present at the right cadence (cadence test
  uses a low threshold to avoid 100-row test fixtures)
- multi-row flush: a single flush with multiple new audits chains them
  in order
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Force a tight checkpoint cadence so the tests don't need 100 rows to
# exercise the checkpoint branch. Set BEFORE importing audit_chain so the
# module-level constants pick it up.
os.environ.setdefault("ACP_AUDIT_CHECKPOINT_ROWS", "3")
os.environ.setdefault("ACP_AUDIT_CHECKPOINT_SECONDS", "999999")  # only count-based

from db import AuditModel, Base  # noqa: E402
import audit_chain  # noqa: E402


@pytest.fixture
def session():
    """Fresh in-memory SQLite per test, with the chain listener installed."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    audit_chain.install_listener(Session)
    s = Session()
    yield s
    s.close()


def _row(bu="lending", **kw) -> AuditModel:
    """Convenience constructor with sensible defaults."""
    return AuditModel(
        id=kw.pop("id", None),
        agent_id=kw.pop("agent_id", "agent-1"),
        tool_name=kw.pop("tool_name", "search_tool"),
        bu=bu,
        user_role=kw.pop("user_role", "developer"),
        allowed=kw.pop("allowed", True),
        reason=kw.pop("reason", "ok"),
        query_text=kw.pop("query_text", "hello"),
        response_summary=kw.pop("response_summary", "world"),
        args_json=kw.pop("args_json", "{}"),
        cost_usd=kw.pop("cost_usd", 0.001),
        tokens=kw.pop("tokens", 10),
        span_type=kw.pop("span_type", "tool_call"),
        framework=kw.pop("framework", "langgraph"),
        duration_ms=kw.pop("duration_ms", 100),
        created_at=kw.pop("created_at", datetime.utcnow()),
    )


def test_first_row_anchors_with_genesis(session):
    r = _row()
    session.add(r)
    session.commit()
    assert r.prev_hash == audit_chain.GENESIS
    assert r.row_hash and len(r.row_hash) == 64
    assert r.chain_partition == "bu:lending"


def test_second_row_chains_from_first(session):
    r1 = _row(created_at=datetime.utcnow())
    session.add(r1)
    session.commit()
    r2 = _row(created_at=datetime.utcnow() + timedelta(seconds=1))
    session.add(r2)
    session.commit()
    assert r2.prev_hash == r1.row_hash
    assert r2.row_hash != r1.row_hash


def test_partitions_are_isolated(session):
    """Two BUs maintain separate chains — both start at GENESIS."""
    r_lending = _row(bu="lending")
    r_wealth = _row(bu="wealth")
    session.add_all([r_lending, r_wealth])
    session.commit()
    assert r_lending.chain_partition == "bu:lending"
    assert r_wealth.chain_partition == "bu:wealth"
    assert r_lending.prev_hash == audit_chain.GENESIS
    assert r_wealth.prev_hash == audit_chain.GENESIS
    assert r_lending.row_hash != r_wealth.row_hash  # different content (bu)


def test_global_partition_for_no_bu(session):
    r = _row(bu="")
    session.add(r)
    session.commit()
    assert r.chain_partition == "global"


def test_verifier_reports_intact_chain(session):
    """Happy-path: 5 rows, verifier confirms intact."""
    base = datetime.utcnow()
    for i in range(5):
        session.add(_row(created_at=base + timedelta(seconds=i), reason=f"r{i}"))
    session.commit()
    report = audit_chain.verify_partition(session, "bu:lending")
    assert report["chain_intact"] is True
    assert report["broken_at"] is None
    assert report["rows_verified"] == 5


def test_verifier_detects_mutated_row(session):
    """Tamper detection: mutate a row, verifier flags the FIRST broken one."""
    base = datetime.utcnow()
    rows = [
        _row(created_at=base + timedelta(seconds=i), reason=f"r{i}")
        for i in range(5)
    ]
    session.add_all(rows)
    session.commit()

    # Tamper: change row[2]'s reason in the DB without recomputing the chain.
    # This mimics a SQL UPDATE bypassing the application layer.
    rows[2].reason = "tampered_value"
    session.commit()

    report = audit_chain.verify_partition(session, "bu:lending")
    assert report["chain_intact"] is False
    assert report["broken_at"] == rows[2].id


def test_verifier_detects_deleted_row(session):
    """If a row is removed, the next row's prev_hash != recomputed expected."""
    base = datetime.utcnow()
    rows = [
        _row(created_at=base + timedelta(seconds=i), reason=f"r{i}")
        for i in range(4)
    ]
    session.add_all(rows)
    session.commit()
    # Delete row[1]
    session.delete(rows[1])
    session.commit()
    report = audit_chain.verify_partition(session, "bu:lending")
    # Row 2's stored prev_hash points at the deleted row[1]'s row_hash;
    # after the deletion, the verifier walks 0 → expects 1 → sees 2.
    # Verifier compares row[2].prev_hash against expected (row[0].row_hash
    # in the post-deletion sequence) → mismatch.
    assert report["chain_intact"] is False
    assert report["broken_at"] == rows[2].id


def test_legacy_rows_skipped(session):
    """Rows with prev_hash='LEGACY:PRE_CHAIN' are counted but not verified.

    Simulates the alembic 037 backfill: bypass the listener via raw SQL
    so the legacy values survive into the verifier. Insert via the ORM
    would re-chain the row and erase the legacy markers.
    """
    from sqlalchemy import text
    session.execute(text(
        "INSERT INTO audit_log "
        "(id, agent_id, tool_name, bu, user_role, allowed, reason, "
        " query_text, response_summary, args_json, cost_usd, tokens, "
        " span_type, framework, duration_ms, created_at, "
        " prev_hash, row_hash, chain_partition) "
        "VALUES (:id, :agent_id, :tool_name, :bu, :user_role, :allowed, "
        " :reason, :query_text, :response_summary, :args_json, :cost_usd, "
        " :tokens, :span_type, :framework, :duration_ms, :created_at, "
        " :prev_hash, :row_hash, :chain_partition)"
    ), {
        "id": "legacy-row-1", "agent_id": "ag", "tool_name": "t",
        "bu": "lending", "user_role": "developer", "allowed": True,
        "reason": "pre-chain-era", "query_text": "", "response_summary": "",
        "args_json": "{}", "cost_usd": 0.0, "tokens": 0,
        "span_type": "tool_call", "framework": "", "duration_ms": 0,
        "created_at": datetime.utcnow(),
        "prev_hash": audit_chain.LEGACY_MARKER, "row_hash": "ignored",
        "chain_partition": "legacy:pre-chain-era",
    })
    session.commit()
    report = audit_chain.verify_partition(session, "legacy:pre-chain-era")
    assert report["chain_intact"] is True
    assert report["legacy_rows_skipped"] == 1
    assert report["rows_verified"] == 0


def test_checkpoint_fires_at_cadence(session):
    """With ACP_AUDIT_CHECKPOINT_ROWS=3, the 1st and ~4th rows checkpoint.

    Cadence is "rows since last checkpoint >= N". The first row always
    checkpoints (anchor). After 3 more rows, the next flush checkpoints
    again. Sign infrastructure is missing in tests — signature is empty
    string but checkpoint_signature column is set (vs. None on
    non-checkpoint rows).
    """
    base = datetime.utcnow()
    rows = []
    # Insert 6 rows, one per flush so the listener evaluates cadence each time.
    for i in range(6):
        r = _row(created_at=base + timedelta(seconds=i), reason=f"r{i}")
        session.add(r)
        session.commit()
        rows.append(r)
    # First row is the anchor checkpoint (signature column is set even if
    # the actual sig is empty in test env without the RSA key).
    assert rows[0].checkpoint_signature is not None
    # Rows 1-3 do not re-checkpoint (rows_since last < 3).
    assert rows[1].checkpoint_signature is None
    assert rows[2].checkpoint_signature is None
    # Row 4 fires the next checkpoint (rows_since == 3).
    assert rows[4].checkpoint_signature is not None


def test_canonical_hash_is_deterministic(session):
    """The hash function depends only on canonical row content, not on
    insertion timing or memory address. Two rows with the same content
    (and same prev_hash) hash to the same value."""
    base = datetime(2026, 4, 27, 12, 0, 0)
    r = _row(id="fixed-id", agent_id="ag", tool_name="t", bu="lending",
             user_role="developer", allowed=True, reason="r",
             query_text="q", response_summary="rs", args_json="{}",
             cost_usd=0.5, tokens=42, span_type="tool_call",
             framework="langgraph", duration_ms=100, created_at=base)
    h1 = audit_chain.compute_row_hash("PREV", r)
    h2 = audit_chain.compute_row_hash("PREV", r)
    assert h1 == h2
    # Changing one field changes the hash.
    r.reason = "different"
    h3 = audit_chain.compute_row_hash("PREV", r)
    assert h3 != h1


def test_multi_row_flush_chains_in_order(session):
    """A single commit with multiple AuditModels in the same partition
    chains them deterministically by created_at."""
    base = datetime.utcnow()
    r1 = _row(created_at=base + timedelta(seconds=1), reason="a")
    r2 = _row(created_at=base + timedelta(seconds=2), reason="b")
    r3 = _row(created_at=base + timedelta(seconds=3), reason="c")
    # Add out of order — listener should sort by created_at.
    session.add_all([r3, r1, r2])
    session.commit()
    assert r1.prev_hash == audit_chain.GENESIS
    assert r2.prev_hash == r1.row_hash
    assert r3.prev_hash == r2.row_hash


def test_list_partitions_returns_distinct(session):
    session.add(_row(bu="lending"))
    session.add(_row(bu="wealth"))
    session.add(_row(bu="lending"))
    session.commit()
    parts = audit_chain.list_partitions(session)
    assert "bu:lending" in parts
    assert "bu:wealth" in parts
    assert len(parts) == 2  # de-duplicated
