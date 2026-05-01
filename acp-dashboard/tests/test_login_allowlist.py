"""Schema tests for the login_allowlist table (alembic 047).

The behaviour-level test for `_email_allowed()` (DB ∪ env-var matcher,
open-SSO fallback when both are empty) lives in the post-deploy smoke
chain because importing ``app`` requires a live PostgreSQL — see the
top-of-file comment in ``test_user_roles.py`` for the same pattern.
These tests cover the parts that ARE testable in-process: model schema,
defaults, to_dict, and a round-trip insert/get/update against in-memory
SQLite.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

from db import Base, LoginAllowlistModel  # noqa: E402


@pytest.fixture
def session():
    """Fresh in-memory SQLite session per test."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[LoginAllowlistModel.__table__])
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()


# ── Schema ────────────────────────────────────────────────────────────────

def test_table_name():
    assert LoginAllowlistModel.__tablename__ == "login_allowlist"


def test_columns_present():
    cols = {c.name for c in LoginAllowlistModel.__table__.columns}
    assert cols == {
        "entry", "description", "enabled",
        "created_at", "created_by", "updated_at",
    }


def test_entry_is_primary_key():
    pk_cols = [c.name for c in LoginAllowlistModel.__table__.primary_key.columns]
    assert pk_cols == ["entry"]


def test_enabled_indexed_and_not_nullable():
    en = LoginAllowlistModel.__table__.c.enabled
    assert en.nullable is False
    assert en.index is True


def test_description_nullable():
    """Description is optional — operator may add free-text notes or skip."""
    assert LoginAllowlistModel.__table__.c.description.nullable is True


# ── Round-trip ────────────────────────────────────────────────────────────

def test_insert_exact_email(session):
    row = LoginAllowlistModel(
        entry="alice@bank.com",
        description="Treasury team lead",
        created_by="admin@bank.com",
    )
    session.add(row)
    session.commit()
    found = session.get(LoginAllowlistModel, "alice@bank.com")
    assert found is not None
    assert found.description == "Treasury team lead"
    assert found.enabled is True


def test_insert_domain_suffix(session):
    """Suffix entries are stored as-is (with the leading @)."""
    row = LoginAllowlistModel(
        entry="@bank.com",
        description="Whole bank.com domain",
    )
    session.add(row)
    session.commit()
    found = session.get(LoginAllowlistModel, "@bank.com")
    assert found is not None
    assert found.entry.startswith("@")


def test_disable_round_trip(session):
    """Operator can disable an entry without losing it; to_dict surfaces it."""
    row = LoginAllowlistModel(entry="@partner.com", enabled=False)
    session.add(row)
    session.commit()
    session.refresh(row)
    assert row.enabled is False
    d = row.to_dict()
    assert d["enabled"] is False
    assert d["entry"] == "@partner.com"

    # Re-enable
    row.enabled = True
    session.commit()
    session.refresh(row)
    assert row.enabled is True


def test_to_dict_shape(session):
    row = LoginAllowlistModel(
        entry="root@acp.dev", description="Bootstrap admin",
        created_by="root@acp.dev",
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    d = row.to_dict()
    assert set(d.keys()) == {
        "entry", "description", "enabled",
        "created_at", "created_by", "updated_at",
    }
    assert d["entry"] == "root@acp.dev"
    assert d["description"] == "Bootstrap admin"


def test_unique_entry(session):
    """Re-inserting the same entry raises IntegrityError (PK)."""
    from sqlalchemy.exc import IntegrityError
    session.add(LoginAllowlistModel(entry="dup@bank.com"))
    session.commit()
    session.add(LoginAllowlistModel(entry="dup@bank.com", description="dup"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_update_changes_description(session):
    row = LoginAllowlistModel(entry="upd@bank.com", description="initial")
    session.add(row)
    session.commit()
    session.refresh(row)

    time.sleep(0.01)
    row.description = "updated"
    session.commit()
    session.refresh(row)
    assert row.description == "updated"
