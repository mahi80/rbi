"""Mascot threat-news fetcher — v59.7 (Part C2).

Pulls AI-relevant security news from public RSS / API feeds and lands
each item in `threat_intel_fetched` so Q's existing `threat_intel_pulse`
detector + the new `upstream_vendor_incident` correlator can match.

Why this matters: GitHub Security Advisories (`mascot_threat_intel_fetcher`)
lag vendor disclosures by days. By the time a GHSA lands for the
Vercel/Context.ai breach class, the operator has already read about it
on TheHackerNews. Q should see the news the same time the operator
does — minutes after publication, not next-day.

Sources (initial set, easy to extend):

* TheHackerNews RSS — `https://feeds.feedburner.com/TheHackersNews`
* CISA Known Exploited Vulnerabilities (KEV) JSON catalog
* Anthropic / OpenAI / Vercel / Context AI status-page RSS feeds (when present)

Off by default. ``ACP_THREAT_NEWS_FETCH=1`` opts in. Banking customers
concerned about egress keep this off; news enrichment is for everyone
else who wants Q to be a real SOC analyst rather than a CVE database.

Fail-quiet on every error path: a bad RSS parse, a network blip, a
flaky vendor status page should NEVER crash the scheduler tick.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.mascot_threat_news_fetcher")


# ── Config ──────────────────────────────────────────────────────────────

ENV_FLAG = "ACP_THREAT_NEWS_FETCH"
HTTP_TIMEOUT_SEC = 10.0
PER_FEED_LIMIT = 20  # cap per feed per run; news ages out via TTL anyway
TTL_DAYS = 30  # news ages out after 30 d (advisory data ages slower; this is news churn)


# Hand-curated AI-relevance keyword filter. Only items mentioning at
# least one of these get persisted — keeps the rate down and ensures
# Q only narrates AI-relevant news. Filter runs against title + summary.
_AI_KEYWORDS: tuple[str, ...] = (
    "ai", "llm", "agent", "agentic", "mcp", "openai", "anthropic", "google ai",
    "vercel", "context.ai", "context ai", "langchain", "huggingface", "hugging face",
    "claude", "gpt", "gemini", "gemma", "mistral", "llama", "ollama",
    "prompt injection", "jailbreak", "supply chain", "supply-chain",
    "oauth", "stealer", "infostealer",
)


# Default feed list — the URL patterns that ship with v59.7. Operators
# can extend via `ACP_THREAT_NEWS_EXTRA_FEEDS=url1,url2`.
_DEFAULT_FEEDS: tuple[tuple[str, str, str], ...] = (
    # (source-id, kind, url)
    ("thehackernews", "rss", "https://feeds.feedburner.com/TheHackersNews"),
    ("cisa_kev", "json", "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"),
    # Vendor status pages that publish RSS
    ("openai_status", "rss", "https://status.openai.com/history.rss"),
    ("anthropic_status", "rss", "https://status.anthropic.com/history.rss"),
    ("vercel_status", "rss", "https://www.vercel-status.com/history.rss"),
)


def is_enabled() -> bool:
    """Read the env flag every call (so test fixtures + hot-reload work)."""
    return os.environ.get(ENV_FLAG, "").strip().lower() in ("1", "true", "yes")


def _hash_id(source: str, url: str) -> str:
    """Stable advisory id derived from (source, canonical-url) so re-fetches
    upsert rather than duplicate."""
    h = hashlib.sha256(f"{source}|{url}".encode("utf-8", errors="ignore")).hexdigest()
    return f"news:{source}:{h[:16]}"


def _is_ai_relevant(title: str, summary: str) -> bool:
    """Keyword-filter on title + summary. Case-insensitive substring match.
    Returns True if any AI-relevance keyword appears."""
    blob = f"{title or ''} {summary or ''}".lower()
    return any(kw in blob for kw in _AI_KEYWORDS)


def _severity_for_news(title: str, summary: str) -> str:
    """Heuristic severity from keywords. Real SOC tools rate every news
    item; we approximate based on whether the headline contains breach /
    exploit / RCE / supply-chain language."""
    blob = f"{title or ''} {summary or ''}".lower()
    if any(k in blob for k in ("breach", "exploited", "0day", "zero-day",
                                "rce", "remote code execution", "supply chain",
                                "supply-chain", "infostealer", "stealer")):
        return "critical"
    if any(k in blob for k in ("vulnerability", "cve-", "exposure", "leak",
                                "unauthorized")):
        return "high"
    return "medium"


def _category_for_news(title: str, summary: str) -> str:
    """Crude category for surfacing in the dashboard's threat-intel page."""
    blob = f"{title or ''} {summary or ''}".lower()
    if any(k in blob for k in ("oauth", "supply chain", "supply-chain")):
        return "supply_chain"
    if any(k in blob for k in ("infostealer", "stealer")):
        return "credential_theft"
    if any(k in blob for k in ("prompt injection", "jailbreak")):
        return "ai_attack_technique"
    return "ai_security_news"


# ── RSS parser (lxml-free, regex-based; intentionally minimal) ─────────

_RSS_ITEM_RE = re.compile(
    r"<item>(.*?)</item>", re.DOTALL | re.IGNORECASE,
)
_RSS_FIELD_RES = {
    "title": re.compile(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", re.DOTALL | re.IGNORECASE),
    "link": re.compile(r"<link>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>", re.DOTALL | re.IGNORECASE),
    "description": re.compile(r"<description>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</description>", re.DOTALL | re.IGNORECASE),
    "pubDate": re.compile(r"<pubDate>(.*?)</pubDate>", re.DOTALL | re.IGNORECASE),
}


def _parse_rss_items(xml_text: str) -> list[dict]:
    """Extract <item> blocks from an RSS feed without pulling in lxml.

    Returns a list of dicts with title / link / summary / published_at_str.
    Best-effort — skips malformed items rather than crashing.
    """
    out: list[dict] = []
    for raw_item in _RSS_ITEM_RE.findall(xml_text or "")[:PER_FEED_LIMIT]:
        fields: dict[str, str] = {}
        for key, rx in _RSS_FIELD_RES.items():
            m = rx.search(raw_item)
            fields[key] = m.group(1).strip() if m else ""
        # Strip HTML tags from description for the keyword filter
        summary = re.sub(r"<[^>]+>", "", fields.get("description", ""))
        out.append({
            "title": fields.get("title", ""),
            "link": fields.get("link", ""),
            "summary": summary[:1024],
            "published_at": fields.get("pubDate", ""),
        })
    return out


# ── Per-feed fetchers ──────────────────────────────────────────────────


def _fetch_rss_feed(source: str, url: str, timeout_sec: float) -> list[dict]:
    """RSS feed → list of normalized news dicts. Filters to AI-relevant
    items only. Catches every error class so a single bad feed never
    breaks the others."""
    try:
        import httpx
    except Exception as e:  # noqa: BLE001
        logger.debug("httpx unavailable (%s); skipping RSS fetch", e)
        return []

    deadline = time.monotonic() + timeout_sec
    for attempt in range(3):
        try:
            with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
                resp = client.get(url, headers={
                    "User-Agent": "AEGIS-mascot/1.0 (+https://acpgovernance.com)",
                    "Accept": "application/rss+xml, application/xml, text/xml",
                })
            if resp.status_code in (429, 503):
                if time.monotonic() > deadline:
                    return []
                time.sleep(0.5 * (2 ** attempt))
                continue
            if resp.status_code != 200:
                logger.warning("rss fetch returned %d for %s", resp.status_code, source)
                return []
            items = _parse_rss_items(resp.text)
            return [
                _normalize_news_item(source, it)
                for it in items
                if _is_ai_relevant(it.get("title", ""), it.get("summary", ""))
            ]
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                logger.warning("rss fetch failed for %s: %s", source, e)
                return []
            if time.monotonic() > deadline:
                return []
            time.sleep(0.5 * (2 ** attempt))
    return []


def _fetch_cisa_kev(source: str, url: str, timeout_sec: float) -> list[dict]:
    """CISA Known Exploited Vulnerabilities JSON → list of news dicts.
    Filters to AI-relevant items only (most KEV entries aren't AI-related)."""
    try:
        import httpx
    except Exception:
        return []
    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            return []
        payload = resp.json()
    except Exception as e:  # noqa: BLE001
        logger.warning("cisa_kev fetch failed: %s", e)
        return []
    out: list[dict] = []
    vulns = payload.get("vulnerabilities", []) if isinstance(payload, dict) else []
    for v in vulns[:PER_FEED_LIMIT * 5]:  # KEV is bigger; filter aggressively
        title = v.get("vulnerabilityName", "") or v.get("cveID", "")
        summary = v.get("shortDescription", "") or ""
        if not _is_ai_relevant(title, summary):
            continue
        link = f"https://www.cve.org/CVERecord?id={v.get('cveID', '')}"
        out.append(_normalize_news_item(source, {
            "title": title, "link": link, "summary": summary,
            "published_at": v.get("dateAdded", ""),
        }))
        if len(out) >= PER_FEED_LIMIT:
            break
    return out


def _normalize_news_item(source: str, raw: dict) -> dict:
    """Transform a feed item into the threat_intel_fetched row shape."""
    title = raw.get("title", "")
    link = raw.get("link", "")
    summary = raw.get("summary", "")
    return {
        "id": _hash_id(source, link or title),
        "source": source,
        "severity": _severity_for_news(title, summary),
        "category": _category_for_news(title, summary),
        "data": {
            "title": title[:512],
            "url": link[:512],
            "summary": summary[:2048],
            "published_at": (raw.get("published_at") or "")[:64],
            "source_kind": "news",
        },
    }


# ── Orchestrator ──────────────────────────────────────────────────────


def fetch_news_items(
    *,
    feeds: tuple[tuple[str, str, str], ...] = _DEFAULT_FEEDS,
    timeout_sec: float = HTTP_TIMEOUT_SEC,
) -> list[dict]:
    """Pull every feed in `feeds` and return AI-relevant items in our
    normalized shape. Caller is responsible for upserting into
    `threat_intel_fetched`. Does NOT touch the DB itself.
    """
    out: list[dict] = []
    for source, kind, url in feeds:
        try:
            if kind == "rss":
                out.extend(_fetch_rss_feed(source, url, timeout_sec))
            elif kind == "json":
                if "cisa.gov" in url and "known_exploited" in url:
                    out.extend(_fetch_cisa_kev(source, url, timeout_sec))
                else:
                    logger.debug("unknown json feed kind for %s; skipping", source)
            else:
                logger.debug("unknown feed kind=%s for source=%s; skipping", kind, source)
        except Exception as e:  # noqa: BLE001
            logger.warning("feed %s blew up: %s", source, e)
            continue
    return out


def upsert_news_items(session, items: list[dict], *, now: datetime | None = None) -> int:
    """Upsert news items into ``threat_intel_fetched``. Idempotent on
    `id` so re-running doesn't duplicate. Returns the count of rows
    written or refreshed.
    """
    try:
        from db import ThreatIntelFetchedModel
        now = now or datetime.utcnow()
        expires_at = now + timedelta(days=TTL_DAYS)
        n = 0
        for item in items:
            existing = (
                session.query(ThreatIntelFetchedModel)
                .filter_by(id=item["id"]).first()
            )
            if existing is not None:
                existing.severity = item.get("severity", existing.severity)
                existing.category = item.get("category", existing.category)
                existing.data_json = json.dumps(item.get("data", {}))
                existing.fetched_at = now
                existing.expires_at = expires_at
            else:
                session.add(ThreatIntelFetchedModel(
                    id=item["id"],
                    source=item["source"],
                    severity=item.get("severity", "medium"),
                    category=item.get("category", "ai_security_news"),
                    data_json=json.dumps(item.get("data", {})),
                    fetched_at=now,
                    expires_at=expires_at,
                ))
            n += 1
        session.commit()
        return n
    except Exception as e:  # noqa: BLE001
        logger.warning("upsert_news_items failed: %s", e)
        try:
            session.rollback()
        except Exception:
            pass
        return 0


def fetch_and_persist_once(session, *, now: datetime | None = None) -> dict:
    """One-shot orchestrator (test-friendly + scheduler-friendly). Skips
    when ``ACP_THREAT_NEWS_FETCH`` is unset — guards against accidental
    egress in customers that haven't opted in.
    """
    now = now or datetime.utcnow()
    summary = {
        "enabled": is_enabled(),
        "fetched": 0, "persisted": 0,
        "started_at": now.isoformat(),
    }
    if not summary["enabled"]:
        summary["skipped_reason"] = (
            f"{ENV_FLAG} env flag not set; news fetching disabled"
        )
        return summary
    items = fetch_news_items()
    summary["fetched"] = len(items)
    summary["persisted"] = upsert_news_items(session, items, now=now)
    return summary


__all__ = [
    "is_enabled",
    "fetch_news_items",
    "upsert_news_items",
    "fetch_and_persist_once",
    "_DEFAULT_FEEDS",
]
