"""Mascot vendor-reputation scoring — v59.7 (Part C3).

Computes a 0-100 health score per upstream AI/SaaS vendor that ACP-governed
agents depend on. When a vendor's score drops sharply, every agent
depending on that vendor sees an `upstream_vendor_incident` alert *before*
a specific CVE is even published. This is the a-priori signal layer for
the Vercel/Context.ai breach class.

Score inputs (all read from `threat_intel_fetched`):

  + 100 (start)
  - 25 per CRITICAL news/advisory mentioning the vendor in the last 7 d
  - 12 per HIGH news/advisory mentioning the vendor in the last 7 d
  - 5 per MEDIUM news/advisory mentioning the vendor in the last 7 d
  - 8 per CRITICAL/HIGH advisory mentioning the vendor in the 7-30 d window
  - 3 per MEDIUM advisory in the 7-30 d window
  (clamped to 0-100)

Vendors tracked are configured via `_TRACKED_VENDORS` below. Operators
can extend via `ACP_TRACKED_VENDORS=vercel,custom_vendor_x` (comma list).

Pure compute module — no DB writes. The detector that surfaces score
drops lives in `ai_rogue_detector.py:detect_vendor_reputation_drop`.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.mascot_vendor_reputation")


# Vendors ACP customers most commonly depend on. Each entry maps an
# operator-friendly name to the substring patterns that match it in news
# titles/summaries (case-insensitive). Patterns are intentionally
# generous — a few false positives are better than missing a real
# vendor compromise.
_TRACKED_VENDORS: dict[str, tuple[str, ...]] = {
    "openai": ("openai", "open ai", "chatgpt"),
    "anthropic": ("anthropic", "claude"),
    "google_ai": ("google ai", "gemini", "vertex ai"),
    "bedrock": ("bedrock", "aws bedrock", "amazon bedrock"),
    "azure_ai": ("azure ai", "azure openai", "ai foundry"),
    "vercel": ("vercel",),
    "context_ai": ("context.ai", "context ai", "context-ai"),
    "langchain": ("langchain", "langgraph"),
    "huggingface": ("huggingface", "hugging face"),
    "replicate": ("replicate.com",),
    "ollama": ("ollama",),
    "groq": ("groq",),
}


# Tier-1 vendors handle auth tokens / customer data. A score drop on a
# tier-1 vendor is more dangerous than on a tier-2 vendor (e.g. an
# inference-only model provider). Used by the detector to scale severity.
_TIER_1_VENDORS: frozenset[str] = frozenset({
    "openai", "anthropic", "google_ai", "bedrock", "azure_ai",
    "vercel", "context_ai",
})


def _extra_vendors_from_env() -> dict[str, tuple[str, ...]]:
    """Operator-supplied additional vendor patterns via env. Format:
    ``ACP_TRACKED_VENDORS=vendor_a:pat1|pat2,vendor_b:pat3``.
    Used sparingly; most customers stick with `_TRACKED_VENDORS`.
    """
    raw = os.environ.get("ACP_TRACKED_VENDORS", "").strip()
    if not raw:
        return {}
    out: dict[str, tuple[str, ...]] = {}
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if ":" in chunk:
            name, pats = chunk.split(":", 1)
            patterns = tuple(p.strip().lower() for p in pats.split("|") if p.strip())
        else:
            name = chunk
            patterns = (chunk.replace("_", " ").lower(),)
        if patterns:
            out[name.strip()] = patterns
    return out


def _all_tracked_vendors() -> dict[str, tuple[str, ...]]:
    return {**_TRACKED_VENDORS, **_extra_vendors_from_env()}


# ── Scoring ──────────────────────────────────────────────────────────


_SEVERITY_PENALTIES_RECENT: dict[str, int] = {
    # 0-7 day window — recent disclosures hit the score hardest
    "critical": 25,
    "high": 12,
    "medium": 5,
    "low": 1,
}

_SEVERITY_PENALTIES_OLDER: dict[str, int] = {
    # 7-30 day window — softer hits; old news matters less
    "critical": 8,
    "high": 5,
    "medium": 3,
    "low": 1,
}


def _vendor_matches_item(vendor_patterns: tuple[str, ...], item: dict) -> bool:
    blob = (
        f"{item.get('title', '')} {item.get('summary', '')} "
        f"{item.get('url', '')}"
    ).lower()
    return any(pat in blob for pat in vendor_patterns)


def compute_score(
    session, vendor_key: str, *,
    now: datetime | None = None,
    patterns: tuple[str, ...] | None = None,
) -> dict:
    """Compute the current 0-100 health score for a single vendor.

    Returns:
        {
          "vendor": str,
          "score": int,                 # 0-100
          "tier": "tier_1" | "tier_2",
          "matched_recent": int,        # count of news in 0-7 d window
          "matched_older": int,         # count of news in 7-30 d window
          "max_severity_recent": "critical" | "high" | "medium" | "low" | None,
          "computed_at": ISO 8601,
        }
    """
    try:
        from db import ThreatIntelFetchedModel
        now = now or datetime.utcnow()
        all_vendors = _all_tracked_vendors()
        pats = patterns or all_vendors.get(vendor_key)
        if pats is None:
            return {
                "vendor": vendor_key,
                "score": 100,
                "tier": "tier_2",
                "matched_recent": 0,
                "matched_older": 0,
                "max_severity_recent": None,
                "computed_at": now.isoformat(),
                "error": "vendor not tracked",
            }
        recent_cutoff = now - timedelta(days=7)
        older_cutoff = now - timedelta(days=30)
        rows = (
            session.query(ThreatIntelFetchedModel)
            .filter(ThreatIntelFetchedModel.fetched_at >= older_cutoff)
            .all()
        )
        score = 100
        matched_recent = 0
        matched_older = 0
        max_recent_sev: str | None = None
        sev_rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
        for row in rows:
            try:
                data = json.loads(row.data_json or "{}")
            except Exception:
                data = {}
            item = {
                "title": data.get("title", ""),
                "summary": data.get("summary", ""),
                "url": data.get("url", ""),
            }
            if not _vendor_matches_item(pats, item):
                continue
            sev = (row.severity or "medium").lower()
            if row.fetched_at and row.fetched_at >= recent_cutoff:
                score -= _SEVERITY_PENALTIES_RECENT.get(sev, 5)
                matched_recent += 1
                if max_recent_sev is None or sev_rank.get(sev, 0) > sev_rank.get(max_recent_sev, 0):
                    max_recent_sev = sev
            else:
                score -= _SEVERITY_PENALTIES_OLDER.get(sev, 3)
                matched_older += 1
        score = max(0, min(100, score))
        return {
            "vendor": vendor_key,
            "score": score,
            "tier": "tier_1" if vendor_key in _TIER_1_VENDORS else "tier_2",
            "matched_recent": matched_recent,
            "matched_older": matched_older,
            "max_severity_recent": max_recent_sev,
            "computed_at": now.isoformat(),
        }
    except Exception as e:  # noqa: BLE001
        logger.warning("compute_score failed for %s: %s", vendor_key, e)
        return {
            "vendor": vendor_key, "score": 100, "tier": "tier_2",
            "matched_recent": 0, "matched_older": 0,
            "max_severity_recent": None,
            "computed_at": (now or datetime.utcnow()).isoformat(),
            "error": str(e)[:200],
        }


def compute_all_scores(session, *, now: datetime | None = None) -> dict[str, dict]:
    """Compute scores for every vendor in `_TRACKED_VENDORS` + env extras.
    Returns a dict keyed by vendor name."""
    out: dict[str, dict] = {}
    for vendor_key, patterns in _all_tracked_vendors().items():
        out[vendor_key] = compute_score(session, vendor_key, now=now, patterns=patterns)
    return out


__all__ = [
    "compute_score",
    "compute_all_scores",
    "_TRACKED_VENDORS",
    "_TIER_1_VENDORS",
]
