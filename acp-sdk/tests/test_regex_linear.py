"""Patterns that run on text an attacker can choose must stay linear.

Found while building the ACP gateway (Nov 2026): the PII scanner's e-mail pattern took ~5 s on 32 KB of
"a.a.a.", and PolicyLLM's "Bulk email export" pattern was quadratic the same way.
"""
from __future__ import annotations

import re
import time

import pytest

from acp.controls.pii_scanner import PII_PATTERNS, PIIScanner
from acp.controls.policy_llm import PATTERN_LIBRARY

UNITS = ["a.", " ", "1-", "a@", "x@y.", "1 ", "A1", "9 9", "-", ".", "@", "a-b.c@", "aA1 ", "\t"]
SIZE = 64_000


def _budget(fn, text) -> float:
    t = time.perf_counter()
    fn(text)
    return time.perf_counter() - t


@pytest.mark.parametrize("unit", UNITS)
def test_pii_scan_is_linear_on_repeated_text(unit):
    scanner = PIIScanner(mode="log", regions=["IN", "US", "EU", "GLOBAL"])
    assert _budget(scanner.scan, unit * (SIZE // len(unit))) < 2.0, repr(unit)


@pytest.mark.parametrize("unit", UNITS)
def test_every_pii_and_policy_pattern_is_linear(unit):
    text = unit * (SIZE // len(unit))
    pats = [(p["name"], p["pattern"]) for p in PII_PATTERNS]
    pats += [(r["name"], r["regex"]) for rules in PATTERN_LIBRARY.values() for r in rules]
    for name, pattern in pats:
        rx = re.compile(pattern, re.IGNORECASE)
        assert _budget(lambda s: list(rx.finditer(s)), text) < 1.0, (name, unit)


@pytest.mark.parametrize("text,found", [
    ("write to asha.k+loans@bank.co.in today", ["asha.k+loans@bank.co.in"]),
    ("a@b.io, RAVI_P@Example.COM; x-y@sub.domain.example.org.", ["a@b.io", "RAVI_P@Example.COM", "x-y@sub.domain.example.org"]),
    ("no address here: a@b, @c.com, user@.com, plain.text", []),
    ("<mailto:first.last@corp.example>", ["first.last@corp.example"]),
])
def test_email_detection_is_unchanged(text, found):
    r = PIIScanner(mode="log").scan(text)
    emails = [f for f in r.findings if f.pii_type == "EMAIL"]
    assert len(emails) == len(found)
    for addr in found:
        assert addr not in r.redacted_text


def test_bulk_email_policy_pattern_still_means_three_addresses():
    rx = next(re.compile(r["regex"]) for rules in PATTERN_LIBRARY.values() for r in rules if r["name"] == "Bulk email export")
    assert rx.search("a@x.com, b@y.org and later c@z.in")
    assert rx.search("a@x.com\nb@y.org\nc@z.in\nd@w.io")
    assert not rx.search("only a@x.com and b@y.org here")
    assert not rx.search("no addresses at all")
