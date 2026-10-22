"""Shared test hygiene: the pipeline reads and (via ``aegis.edition.apply_edition``) *writes*
``os.environ``, so every test gets the environment it started with back — including keys the
test never touched. (``monkeypatch.delenv`` on an absent key records nothing, which is how an
edition default leaked from one test into the next.)"""

import os

import pytest


@pytest.fixture(autouse=True)
def _restore_environ():
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)


@pytest.fixture(autouse=True)
def _isolated_hitl_state(tmp_path, monkeypatch):
    """Pending-approval state is persisted per transport; keep every test's copy in its own tmp dir
    rather than ``~/.aegis/hitl`` or the repo checkout."""
    if not os.environ.get("AEGIS_HITL_DIR") and not os.environ.get("AEGIS_HITL_STATE"):
        monkeypatch.setenv("AEGIS_HITL_STATE", str(tmp_path / "hitl-pending.json"))
