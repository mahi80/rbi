"""audit_log tamper-evidence — RSA-signed hash chain.

Revision ID: 037
Revises: 036
Create Date: 2026-04-27

Adds the columns that turn the audit_log into a regulator-defensible
append-only chain:

  * ``prev_hash``            — SHA-256 hex of preceding row's row_hash
                                (or 'GENESIS' / 'LEGACY:PRE_CHAIN').
  * ``row_hash``             — SHA-256 hex of (prev_hash + canonical(row)).
  * ``chain_partition``      — partition key ('bu:lending' / 'global'). Per-BU
                                so concurrent BUs don't serialise on one lock.
  * ``checkpoint_signature`` — base64 RSA-PSS signature over row_hash. Set on
                                every Nth row OR after M seconds. NULL on
                                non-checkpoint rows.
  * ``checkpoint_key_fp``    — sha256 fingerprint of the public key that
                                signed; lets the verifier handle key rotation.

Existing rows are backfilled with ``prev_hash='LEGACY:PRE_CHAIN'`` and a
sentinel ``chain_partition='legacy:pre-chain-era'``. Verifier reports them
as un-chained-but-intact (no tamper claim possible retroactively — fair
disclosure to RBI).

Idempotent: skips column add if already present.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision: str = "037"
down_revision: Union[str, None] = "036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("audit_log")}
    if "prev_hash" not in cols:
        op.add_column("audit_log", sa.Column("prev_hash", sa.String(64), nullable=True))
    if "row_hash" not in cols:
        op.add_column("audit_log", sa.Column("row_hash", sa.String(64), nullable=True))
    if "chain_partition" not in cols:
        op.add_column("audit_log", sa.Column("chain_partition", sa.String(128), nullable=True))
        op.create_index(
            "ix_audit_log_chain_partition", "audit_log",
            ["chain_partition", "created_at"],
        )
    if "checkpoint_signature" not in cols:
        op.add_column("audit_log", sa.Column("checkpoint_signature", sa.Text, nullable=True))
    if "checkpoint_key_fp" not in cols:
        op.add_column("audit_log", sa.Column("checkpoint_key_fp", sa.String(64), nullable=True))

    # Backfill existing rows. Sentinel values flag them as pre-chain-era so
    # the verifier can correctly report "intact-by-default but un-chained"
    # rather than crash on a NULL prev_hash.
    bind.execute(sa.text(
        "UPDATE audit_log "
        "SET prev_hash = 'LEGACY:PRE_CHAIN', "
        "    chain_partition = 'legacy:pre-chain-era' "
        "WHERE prev_hash IS NULL"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("audit_log")}
    if "checkpoint_key_fp" in cols:
        op.drop_column("audit_log", "checkpoint_key_fp")
    if "checkpoint_signature" in cols:
        op.drop_column("audit_log", "checkpoint_signature")
    if "chain_partition" in cols:
        try:
            op.drop_index("ix_audit_log_chain_partition", table_name="audit_log")
        except Exception:
            pass
        op.drop_column("audit_log", "chain_partition")
    if "row_hash" in cols:
        op.drop_column("audit_log", "row_hash")
    if "prev_hash" in cols:
        op.drop_column("audit_log", "prev_hash")
