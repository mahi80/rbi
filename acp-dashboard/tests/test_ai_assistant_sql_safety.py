"""v58.5 — SQL guardrail hardening tests.

The pre-v58.5 keyword regex matched inside string literals + comments,
producing false-positive rejections on legit `SELECT 'has DROP in it'`
queries AND failing to catch comment-wrapped attack tokens. v58.5 adds
``_strip_comments_and_literals`` so the regex sees only lexed tokens.

Gates:
  1. Plain SELECT passes
  2. SELECT with banned word inside a SINGLE-quoted literal passes
  3. SELECT with banned word inside a DOUBLE-quoted identifier passes
  4. SELECT with banned word inside a /* block */ comment passes
  5. SELECT with banned word inside a -- line comment passes
  6. Real DROP / INSERT / UPDATE / DELETE / ALTER are still rejected
  7. Multi-statement (`SELECT 1; DROP TABLE x`) is still rejected
  8. Non-SELECT first token (`UPDATE …`) is still rejected
  9. Empty / whitespace SQL is rejected
 10. Bare ``;`` inside a string literal does NOT count as
     a multi-statement separator
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import ai_assistant as a  # noqa: E402


# ── Plain happy path ───────────────────────────────────────────────────


def test_plain_select_passes():
    ok, reason = a._sql_is_safe("SELECT id, name FROM agents WHERE bu = 'lending'")
    assert ok is True, reason


def test_plain_with_passes():
    ok, _ = a._sql_is_safe(
        "WITH recent AS (SELECT * FROM mascot_alerts) SELECT * FROM recent",
    )
    assert ok is True


# ── False-positive elimination (v58.5 fix) ────────────────────────────


def test_select_with_banned_word_in_single_quoted_literal_passes():
    """Pre-v58.5 this rejected the legit query because the regex hit
    'DROP' inside a string. Now the literal is stripped before matching."""
    sql = "SELECT id FROM mascot_alerts WHERE message = 'we DROP no tables here'"
    ok, reason = a._sql_is_safe(sql)
    assert ok is True, f"reason={reason}"


def test_select_with_banned_word_in_double_quoted_identifier_passes():
    """`SELECT * FROM "TABLE_WITH_INSERT_IN_NAME"` should pass — the
    quoted name is stripped before the banned-keyword regex runs."""
    sql = 'SELECT * FROM "weird_INSERT_named_table"'
    ok, reason = a._sql_is_safe(sql)
    assert ok is True, f"reason={reason}"


def test_select_with_banned_word_in_block_comment_passes():
    sql = "SELECT * /* TODO: maybe add DROP later */ FROM agents"
    ok, reason = a._sql_is_safe(sql)
    assert ok is True, f"reason={reason}"


def test_select_with_banned_word_in_line_comment_passes():
    sql = "SELECT id FROM agents -- this query won't INSERT anything"
    ok, reason = a._sql_is_safe(sql)
    assert ok is True, f"reason={reason}"


# ── Real attacks still rejected ────────────────────────────────────────


@pytest.mark.parametrize("sql", [
    "DROP TABLE agents",
    "INSERT INTO agents (id) VALUES ('x')",
    "UPDATE agents SET cost_budget = 0",
    "DELETE FROM mascot_alerts",
    "ALTER TABLE agents ADD COLUMN x INT",
    "TRUNCATE TABLE audit_log",
    "CREATE TABLE rogue (id INT)",
    "GRANT SELECT ON agents TO public",
])
def test_real_dml_ddl_rejected(sql):
    ok, reason = a._sql_is_safe(sql)
    assert ok is False, f"expected reject for: {sql!r}"
    assert "not allowed" in reason or "only SELECT" in reason


def test_multi_statement_rejected():
    """The classic injection vector — a chained second statement."""
    ok, reason = a._sql_is_safe("SELECT 1; DROP TABLE agents")
    assert ok is False
    # Either rejected by banned-keyword regex (DROP) OR by single-stmt check.
    # Both are acceptable; just make sure SOMETHING caught it.
    assert "not allowed" in reason or "one statement" in reason


def test_select_then_update_rejected_by_single_stmt():
    """Even if the banned regex misses, the multi-statement check catches it."""
    ok, reason = a._sql_is_safe("SELECT 1; UPDATE x SET y = 1")
    assert ok is False


def test_non_select_first_token_rejected():
    ok, reason = a._sql_is_safe("EXPLAIN SELECT * FROM agents")
    assert ok is False
    assert "SELECT" in reason


# ── Boundary cases ─────────────────────────────────────────────────────


def test_empty_sql_rejected():
    ok, reason = a._sql_is_safe("")
    assert ok is False
    assert "empty" in reason.lower()


def test_whitespace_only_sql_rejected():
    """An all-whitespace string produces no first-token match → rejected
    by the starts-with check."""
    ok, _ = a._sql_is_safe("   \n  \t  ")
    assert ok is False


def test_semicolon_inside_string_literal_does_not_count_as_separator():
    """`SELECT ';' FROM x` — the literal `;` is stripped, leaving
    `SELECT '' FROM x` which has no real semicolons."""
    ok, reason = a._sql_is_safe("SELECT ';' AS sep FROM agents")
    assert ok is True, f"reason={reason}"


# ── Direct strip helper smoke tests ───────────────────────────────────


def test_strip_helper_replaces_block_comments():
    out = a._strip_comments_and_literals("SELECT /* DROP */ a FROM x")
    assert "DROP" not in out


def test_strip_helper_replaces_line_comments():
    out = a._strip_comments_and_literals("SELECT a FROM x -- INSERT here")
    assert "INSERT" not in out


def test_strip_helper_replaces_single_quoted_literals():
    out = a._strip_comments_and_literals("SELECT 'has DROP word' FROM x")
    assert "DROP" not in out
    # Structure preserved (empty quotes left in place)
    assert "''" in out


def test_strip_helper_preserves_outer_keywords():
    """Stripping must NOT eat the SELECT/FROM keywords themselves."""
    out = a._strip_comments_and_literals(
        "SELECT * /* comment */ FROM agents WHERE x = 'y'",
    )
    assert "SELECT" in out
    assert "FROM" in out
