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
