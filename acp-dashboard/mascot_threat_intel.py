"""Mascot × AI Threat Intel — v57.0.

Turns the 16 advisories in seed/ai_threat_intel.json from static
reference material into actionable mascot signal:

  1. **Correlate** — when a P1/P2 detection from threat_detections
     bridges to the mascot Watch tab, surface the matching advisories
     by ATLAS technique. The operator sees the threat AND the
     mitigation guidance in the same card.

  2. **Pulse** — once a day, per non-test agent, identify advisories
     relevant to the agent's framework + BU + autonomy tier and emit
     ONE INFO-severity "intel pulse" alert (deduplicated by
     `intel_pulse:{agent_id}:{date}`). Operator wakes up to a curated
     "you should be aware of these threats today" card without
     scrolling through 16 advisories.

The bridge between ATLAS techniques (used by threat-detection rules)
and ACP Q-controls (used by the advisory `acp_control` field) is
encoded in `_ATLAS_TO_OWASP_LLM` below — the v55.0 author chose ATLAS
for detections + Q-codes for advisories so the join lives here.

Module-level cache: the JSON loads once on first call and stays
in-process. Refresh by calling `_invalidate()` or restarting the
process. The seed file is small (~16 entries, ~5 KB).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.mascot_threat_intel")


_SEED_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "seed",
    "ai_threat_intel.json",
)

_lock = threading.Lock()
_cache: dict[str, Any] | None = None


# ── ATLAS → relevant advisory lookup ─────────────────────────────────────
#
# The 6 threat-detection rules emit ATLAS technique IDs (AML.Txxxx).
# Each maps to one or more OWASP LLM categories that have direct
# mitigation guidance. When a detection bridges to the mascot, we
# attach the matching advisories so the operator gets actionable
# intel in one card.
#
# Source: OWASP LLM Top 10 (2025) cross-referenced against MITRE ATLAS
# (https://atlas.mitre.org/) — same author who wrote both feeds in
# v55.0 picked these mappings.

_ATLAS_TO_OWASP_LLM: dict[str, list[str]] = {
    "AML.T0044": ["OWASP-LLM-06"],          # data exfil → sensitive info disclosure
    "AML.T0046": ["OWASP-LLM-04"],          # tool-call abuse → model DoS
    "AML.T0048": ["OWASP-LLM-08"],          # after-hours financial → excessive agency
    "AML.T0049": ["OWASP-LLM-04", "OWASP-LLM-08"],  # inter-agent collusion → DoS + agency
    "AML.T0051": ["OWASP-LLM-01"],          # multi-turn jailbreak → prompt injection
    "AML.T0010": ["OWASP-LLM-05"],          # MCP behaviour change → supply chain
    "AML.T0019": ["OWASP-LLM-03"],          # model poisoning → training data poisoning
}


# Framework + BU → relevant advisory category lookup. Used by the
# daily pulse to filter the 16 advisories down to ones that actually
# matter for a given agent profile.

_FRAMEWORK_CATEGORIES: dict[str, list[str]] = {
    "langgraph": ["framework_advisory", "owasp_llm_top10"],
    "langchain": ["framework_advisory", "owasp_llm_top10"],
    "crewai": ["framework_advisory", "owasp_llm_top10"],
    "autogen": ["framework_advisory", "owasp_llm_top10"],
    "openai": ["model_supply_chain", "owasp_llm_top10"],
    "azure": ["model_supply_chain", "owasp_llm_top10"],
    "bedrock": ["model_supply_chain", "owasp_llm_top10"],
    "databricks": ["model_supply_chain", "owasp_llm_top10"],
    "copilot": ["framework_advisory", "owasp_llm_top10"],
    "mcp": ["mcp_supply_chain", "owasp_llm_top10"],
    "n8n": ["framework_advisory", "owasp_llm_top10"],
}

# Financial / regulated BUs care more about data exfil + sensitive
# info disclosure. Surfaces the relevant advisories early in the
# pulse for these agents.
_FINANCIAL_PRIORITY_IDS: tuple[str, ...] = (
    "OWASP-LLM-06",  # sensitive info disclosure (PII leak via LLM)
    "OWASP-LLM-08",  # excessive agency
    "OWASP-LLM-01",  # prompt injection
)

# TIER_3 (full autonomy) agents are highest-blast — prioritize
# excessive-agency + plugin-design advisories.
_HIGH_AUTONOMY_PRIORITY_IDS: tuple[str, ...] = (
    "OWASP-LLM-08",  # excessive agency
    "OWASP-LLM-07",  # insecure plugin design
)


# ── Loading + caching ───────────────────────────────────────────────────

def _load_advisories_uncached() -> list[dict]:
    """Read seed/ai_threat_intel.json and return the advisory list.
    Returns [] when the file is missing or unparseable — the rest of
    the module should treat that as 'no intel available' (skip enrich +
    skip pulse), not a fatal error."""
    try:
        with open(_SEED_PATH, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        advisories = data.get("advisories") or []
        # Defensive — drop entries missing required fields
        return [a for a in advisories if isinstance(a, dict)
                and a.get("id") and a.get("category")]
    except Exception as e:  # noqa: BLE001
        logger.warning("threat_intel load failed (%s); returning []", e)
        return []


def load_advisories() -> list[dict]:
    """Cached read of the advisory list. Call _invalidate() to refresh."""
    global _cache
    with _lock:
        if _cache is None or "advisories" not in _cache:
            _cache = {"advisories": _load_advisories_uncached()}
        return list(_cache["advisories"])


def _invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def _by_id() -> dict[str, dict]:
    """Index advisories by id for O(1) lookup."""
    return {a["id"]: a for a in load_advisories() if a.get("id")}


# ── Public matchers ─────────────────────────────────────────────────────

def match_atlas(atlas_technique: str | None) -> list[dict]:
    """Return advisories relevant to a MITRE ATLAS technique.

    Looks up `_ATLAS_TO_OWASP_LLM` first (curated mapping), then falls
    back to substring search across `summary` + `title` for the ATLAS
    code itself (catches future advisories that mention the technique
    in their text without us having to update the curated map).
    """
    if not atlas_technique:
        return []
    advisories = load_advisories()
    by_id = _by_id()
    out: list[dict] = []
    seen: set[str] = set()
    # Curated mapping first
    for adv_id in _ATLAS_TO_OWASP_LLM.get(atlas_technique, []):
        adv = by_id.get(adv_id)
        if adv and adv["id"] not in seen:
            out.append(adv)
            seen.add(adv["id"])
    # Substring search fallback
    needle = atlas_technique.lower()
    for adv in advisories:
        if adv["id"] in seen:
            continue
        haystack = (adv.get("title", "") + " " + adv.get("summary", "")).lower()
        if needle in haystack:
            out.append(adv)
            seen.add(adv["id"])
    return out


def match_agent(agent) -> list[dict]:
    """Return advisories relevant to an AgentModel's profile.

    Filters by framework category + boosts financial-BU and TIER_3
    priorities. Returns advisories sorted by severity (CRITICAL first)
    then by published date (newest first). The caller decides how
    many to surface.

    Pure read on the agent object — no DB, no network, safe to call
    on every scan tick.
    """
    advisories = load_advisories()
    if not advisories or agent is None:
        return []

    framework = (getattr(agent, "framework", "") or "").lower()
    bu = (getattr(agent, "bu", "") or "").lower()
    tier = (getattr(agent, "autonomy_tier", "") or "").upper()

    relevant_categories = set(
        _FRAMEWORK_CATEGORIES.get(framework, [])
    )
    relevant_categories.add("owasp_llm_top10")  # always relevant

    # The categorical filter
    matched = [
        a for a in advisories
        if a.get("category") in relevant_categories
    ]

    # Priority IDs derived from the agent's profile
    priority_ids: set[str] = set()
    if bu in {"banking", "lending", "wealth", "insurance", "securities", "financial"}:
        priority_ids.update(_FINANCIAL_PRIORITY_IDS)
    if tier == "TIER_3":
        priority_ids.update(_HIGH_AUTONOMY_PRIORITY_IDS)

    severity_rank = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}

    def _sort_key(adv: dict) -> tuple:
        is_priority = 1 if adv.get("id") in priority_ids else 0
        sev = severity_rank.get((adv.get("severity") or "").upper(), 0)
        # published is ISO yyyy-mm-dd → string compare works for ordering
        pub = adv.get("published") or ""
        return (-is_priority, -sev, pub * -1 if False else "")
    # Negate priority + severity for desc order; for date desc, sort
    # twice (Python sorts are stable).
    matched.sort(key=lambda a: (a.get("published") or ""), reverse=True)
    matched.sort(key=lambda a: (
        a.get("id") in priority_ids,
        severity_rank.get((a.get("severity") or "").upper(), 0),
    ), reverse=True)
    return matched


def recent_high_severity(*, days: int = 90,
                         min_severity: str = "HIGH") -> list[dict]:
    """Advisories published in the last `days` at or above
    `min_severity`. Used by the pulse to surface "fresh + dangerous"
    advisories — old MEDIUMs don't pulse."""
    advisories = load_advisories()
    cutoff = datetime.utcnow() - timedelta(days=days)
    rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
    min_rank = rank.get(min_severity.upper(), 3)
    out: list[dict] = []
    for adv in advisories:
        if rank.get((adv.get("severity") or "").upper(), 0) < min_rank:
            continue
        try:
            pub = datetime.fromisoformat(adv.get("published") or "")
        except Exception:
            pub = None
        if pub is None or pub >= cutoff:
            out.append(adv)
    return out


def summarise_for_alert(advisories: list[dict], *, max_items: int = 3) -> dict:
    """Compact form for embedding in a mascot alert's `context`. Keeps
    the alert payload small (`id`, `severity`, `title`, `acp_control`,
    `url`) while letting the operator click through to the full intel
    page."""
    return {
        "count": len(advisories),
        "items": [
            {
                "id": a.get("id"),
                "severity": a.get("severity"),
                "title": a.get("title"),
                "acp_control": a.get("acp_control"),
                "url": a.get("url"),
            }
            for a in advisories[:max_items]
        ],
    }


__all__ = [
    "load_advisories",
    "match_atlas",
    "match_agent",
    "recent_high_severity",
    "summarise_for_alert",
]
