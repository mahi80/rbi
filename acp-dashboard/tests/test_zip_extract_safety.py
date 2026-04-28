"""Tests for onboarding_pipeline.extract_zip_safe — the ONLY entry point
that turns customer-uploaded bytes into files on the dashboard host.

These guards are load-bearing for the v60.1 zip-upload path. A path
traversal escape would let an attacker write outside dest_dir, and a
zipbomb could OOM the dashboard. The tests below build pathological
zips in-memory and assert each is rejected — failing tests here mean
a real attacker payload gets through.
"""
from __future__ import annotations

import io
import os
import zipfile

import pytest


def _make_zip(entries: list[tuple[str, bytes]]) -> bytes:
    """Build a zip from (path, bytes) entries. No compression so size
    accounting is predictable in tests."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


# ─── happy path ───────────────────────────────────────────────────────────


def test_extract_safe_extracts_normal_files(tmp_path):
    import onboarding_pipeline
    zip_bytes = _make_zip([
        ("agent.py", b"print('hi')\n"),
        ("requirements.txt", b"langgraph==0.1\n"),
        ("subdir/util.py", b"x = 1\n"),
    ])
    total = onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert total == len(b"print('hi')\n") + len(b"langgraph==0.1\n") + len(b"x = 1\n")
    assert (tmp_path / "agent.py").read_bytes() == b"print('hi')\n"
    assert (tmp_path / "subdir" / "util.py").read_bytes() == b"x = 1\n"


def test_extract_safe_creates_dest_if_missing(tmp_path):
    import onboarding_pipeline
    zip_bytes = _make_zip([("a.txt", b"hi")])
    target = tmp_path / "newly-created"
    onboarding_pipeline.extract_zip_safe(zip_bytes, str(target))
    assert (target / "a.txt").read_bytes() == b"hi"


# ─── path traversal — these MUST be rejected ──────────────────────────────


def test_extract_rejects_dotdot_traversal(tmp_path):
    import onboarding_pipeline
    zip_bytes = _make_zip([("../escape.txt", b"PWNED")])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert "traversal" in str(exc_info.value).lower()
    # Verify nothing landed outside dest
    assert not (tmp_path.parent / "escape.txt").exists()


def test_extract_rejects_absolute_unix_path(tmp_path):
    import onboarding_pipeline
    zip_bytes = _make_zip([("/etc/passwd", b"PWNED")])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert "absolute" in str(exc_info.value).lower()


def test_extract_rejects_nested_dotdot(tmp_path):
    import onboarding_pipeline
    zip_bytes = _make_zip([("legit/../../escape.txt", b"PWNED")])
    with pytest.raises(onboarding_pipeline.ZipExtractError):
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))


# ─── zipbomb caps — these MUST be rejected ────────────────────────────────


def test_extract_rejects_too_many_files(tmp_path, monkeypatch):
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "ZIP_MAX_FILES", 5)
    zip_bytes = _make_zip([(f"f{i}.txt", b"x") for i in range(10)])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert "exceeds cap" in str(exc_info.value)


def test_extract_rejects_per_file_size_overflow(tmp_path, monkeypatch):
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "ZIP_MAX_FILE_BYTES", 100)
    monkeypatch.setattr(onboarding_pipeline, "ZIP_MAX_TOTAL_BYTES", 1000)
    zip_bytes = _make_zip([("big.bin", b"X" * 200)])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert "per-file cap" in str(exc_info.value)


def test_extract_rejects_total_size_overflow(tmp_path, monkeypatch):
    import onboarding_pipeline
    monkeypatch.setattr(onboarding_pipeline, "ZIP_MAX_FILE_BYTES", 1000)
    monkeypatch.setattr(onboarding_pipeline, "ZIP_MAX_TOTAL_BYTES", 250)
    # Each file is under per-file cap, but total exceeds total cap
    zip_bytes = _make_zip([(f"f{i}.bin", b"X" * 100) for i in range(5)])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(zip_bytes, str(tmp_path))
    assert "total uncompressed size" in str(exc_info.value).lower()


# ─── malformed input ──────────────────────────────────────────────────────


def test_extract_rejects_non_zip_bytes(tmp_path):
    import onboarding_pipeline
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(b"this is not a zip file", str(tmp_path))
    assert "not a valid zip" in str(exc_info.value).lower()


def test_extract_rejects_empty_zip(tmp_path):
    import onboarding_pipeline
    empty_zip = _make_zip([])
    with pytest.raises(onboarding_pipeline.ZipExtractError) as exc_info:
        onboarding_pipeline.extract_zip_safe(empty_zip, str(tmp_path))
    assert "no files" in str(exc_info.value).lower()


# ─── PAT scrubbing on retained failed dirs (H1 fix) ───────────────────────


def test_scrub_git_remote_token_removes_https_basic_auth(tmp_path):
    """A retained failed-dir would otherwise leak the customer's PAT via
    .git/config for 24h. _scrub_git_remote_token must replace any embedded
    `<creds>@host` segment in https URLs with a placeholder."""
    import onboarding_pipeline
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    config_path = git_dir / "config"
    config_path.write_text(
        '[remote "origin"]\n'
        '    url = https://ghp_PLAINTEXTTOKEN12345@github.com/acme/widget.git\n'
        '    fetch = +refs/heads/*:refs/remotes/origin/*\n'
    )
    onboarding_pipeline._scrub_git_remote_token(str(tmp_path))
    after = config_path.read_text()
    assert "ghp_PLAINTEXTTOKEN12345" not in after
    assert "[ACP_TOKEN_SCRUBBED]" in after
    assert "github.com/acme/widget.git" in after  # URL still parseable


def test_scrub_git_remote_token_handles_oauth2_form(tmp_path):
    """GitLab/Azure DevOps embed creds as oauth2:<token>@ or pat:<token>@.
    Both must be scrubbed."""
    import onboarding_pipeline
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    config_path = git_dir / "config"
    config_path.write_text(
        '[remote "origin"]\n'
        '    url = https://oauth2:glpat_SECRET99@gitlab.com/acme/widget.git\n'
    )
    onboarding_pipeline._scrub_git_remote_token(str(tmp_path))
    after = config_path.read_text()
    assert "glpat_SECRET99" not in after
    assert "oauth2" not in after  # the entire creds segment was replaced


def test_scrub_git_remote_token_no_op_on_clean_url(tmp_path):
    """If .git/config has no embedded auth (e.g. zip-source path), scrub
    must be a clean no-op — content unchanged."""
    import onboarding_pipeline
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    config_path = git_dir / "config"
    original = '[core]\n    repositoryformatversion = 0\n'
    config_path.write_text(original)
    onboarding_pipeline._scrub_git_remote_token(str(tmp_path))
    assert config_path.read_text() == original


def test_scrub_git_remote_token_safe_when_no_git_dir(tmp_path):
    """Zip-source path may not have .git/ if git_init_for_diff failed.
    Scrub must handle this without raising."""
    import onboarding_pipeline
    onboarding_pipeline._scrub_git_remote_token(str(tmp_path))  # no .git/ — no-op


def test_extract_skips_directory_entries(tmp_path):
    """Bare directory entries (path ending in /) should be silently skipped
    — they're metadata; the actual files inside trigger the dir creation
    via os.makedirs in the file write."""
    import onboarding_pipeline
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        # Directory entry first
        zi = zipfile.ZipInfo("subdir/")
        zf.writestr(zi, b"")
        # Then the real file inside
        zf.writestr("subdir/file.txt", b"hello")
    onboarding_pipeline.extract_zip_safe(buf.getvalue(), str(tmp_path))
    assert (tmp_path / "subdir" / "file.txt").read_bytes() == b"hello"
