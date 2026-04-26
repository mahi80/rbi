"""Drift sentinel — guards against the vendored copy of acp_evolve
inside acp-dashboard/ falling out of sync with the canonical copy at
acp-evolve/acp_evolve/.

v56.2 vendored acp_evolve into the dashboard directory so that
`from acp_evolve.genetic import GeneticEvolver` resolves inside the
production Docker container (which only ships acp-dashboard/, per the
v55.x build context). This test fails CI if anyone edits one copy
without the other — forcing them to either (a) refresh the vendored
copy with `cp -r acp-evolve/acp_evolve acp-dashboard/acp_evolve` or
(b) delete the vendor and update the deploy pipeline to bundle
acp-evolve via pip install.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest


_DASHBOARD_VENDOR = (
    Path(__file__).resolve().parent.parent / "acp_evolve"
)
_CANONICAL = (
    Path(__file__).resolve().parent.parent.parent / "acp-evolve" / "acp_evolve"
)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _compare_dirs(left: Path, right: Path) -> tuple[set[Path], set[Path], dict[str, tuple[str, str]]]:
    """Return (only-in-left, only-in-right, content-mismatches)."""
    def _files(d: Path) -> dict[Path, str]:
        out: dict[Path, str] = {}
        for f in sorted(d.rglob("*")):
            if not f.is_file():
                continue
            if "__pycache__" in f.parts:
                continue
            if f.suffix in (".pyc",):
                continue
            out[f.relative_to(d)] = _file_sha256(f)
        return out

    L = _files(left)
    R = _files(right)
    only_left = set(L.keys()) - set(R.keys())
    only_right = set(R.keys()) - set(L.keys())
    mismatches: dict[str, tuple[str, str]] = {}
    for rel in set(L.keys()) & set(R.keys()):
        if L[rel] != R[rel]:
            mismatches[str(rel)] = (L[rel][:12], R[rel][:12])
    return only_left, only_right, mismatches


@pytest.mark.skipif(
    not _CANONICAL.is_dir(),
    reason="canonical acp-evolve/ not present (e.g. dashboard tested standalone)",
)
def test_vendored_acp_evolve_matches_canonical():
    assert _DASHBOARD_VENDOR.is_dir(), (
        f"Vendored copy missing: {_DASHBOARD_VENDOR}. "
        f"Run: cp -r {_CANONICAL} {_DASHBOARD_VENDOR}"
    )
    only_left, only_right, mismatches = _compare_dirs(
        _DASHBOARD_VENDOR, _CANONICAL,
    )
    assert not only_left, (
        f"Files only in vendored copy (delete or upstream them): {sorted(only_left)}"
    )
    assert not only_right, (
        f"Files only in canonical copy (refresh vendor): {sorted(only_right)}.\n"
        f"Run: cp -r {_CANONICAL} {_DASHBOARD_VENDOR}"
    )
    assert not mismatches, (
        f"Content drift between vendored + canonical:\n"
        + "\n".join(f"  {k}: vendor={a} canonical={b}" for k, (a, b) in mismatches.items())
        + f"\n\nRun: cp -r {_CANONICAL} {_DASHBOARD_VENDOR}"
    )
