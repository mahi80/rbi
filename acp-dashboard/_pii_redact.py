"""Shared Q25 PII redaction — used by ai_rogue_detector + threat_detection.

Single source of truth for the regex patterns + the masking function.
Conservative — masks emails, phone-ish digit runs, credit-card-ish digit
runs, Indian PAN/Aadhaar. Leaves normal numerics ("$5.20", "ratio 4.5x")
alone.

Order in PII_PATTERNS matters: more specific patterns run first so the
catch-all phone pattern doesn't gobble a 16-digit credit card.

Originally lived in `ai_rogue_detector.py` (v54.1). Hoisted to a shared
module in v55.2 so `threat_detection.py` could reuse it before writing
detection rows.
"""
from __future__ import annotations

import re

PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[email]"),
    # Card: 13-19 digits with optional spaces or hyphens between groups.
    (re.compile(r"\b(?:\d[ -]?){12,18}\d\b"), "[card]"),
    # PAN (Indian alphanumeric) before generic number runs.
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[pan]"),
    # Aadhaar = exactly 12 digits, no separators.
    (re.compile(r"\b\d{12}\b"), "[aadhaar]"),
    # Phone last — catches 9-15-digit runs with optional separators.
    (re.compile(r"\+?\d[\d\s\-().]{7,13}\d"), "[phone]"),
]


def redact_message(text: str) -> str:
    """Apply PII patterns to a message string. Idempotent."""
    if not text:
        return text
    out = text
    for pattern, repl in PII_PATTERNS:
        out = pattern.sub(repl, out)
    return out
