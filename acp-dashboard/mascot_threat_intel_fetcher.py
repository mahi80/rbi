"""Mascot threat-intel fetcher — v58.3.

Daily pull from public AI security feeds, off by default. Banking
customers concerned about egress keep the static seed
(``seed/ai_threat_intel.json``); turning ``ACP_THREAT_INTEL_FETCH=1``
opts in to refreshed advisories every 24h.

Sources (initial set, easy to extend):
  * GitHub Security Advisories — public REST API, filtered to AI/agent
    ecosystem packages (langchain, langgraph, crewai, openai, etc.)

Each fetched advisory is upserted to ``threat_intel_fetched`` keyed by
its source-native id (e.g., GHSA-xxxx-yyyy). Re-fetching the same
advisory updates ``fetched_at`` + payload without duplicating rows.

Fail-quiet on every error path: a network blip, a parsing oddity, or a
malformed advisory should NEVER crash the scheduler tick. The static
seed is always available as fallback.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.mascot_threat_intel_fetcher")


# ── Config ──────────────────────────────────────────────────────────────

# How long fetched advisories stay in the active set before falling out.
# 90 days matches the threat_detection retention window so the operator
# UI is consistent across surfaces.
DEFAULT_TTL_DAYS: int = 90

# Soft cap on how many advisories we'll fetch per source per tick. Keeps
# the DB write batch small and avoids hammering the upstream.
PER_SOURCE_LIMIT: int = 25

# HTTP timeout — short. If a source is slow we'd rather skip this tick
# than block the scheduler.
HTTP_TIMEOUT_SEC: float = 10.0

# AI/agent ecosystem packages we care about for GitHub Advisories.
# Extend as the ecosystem evolves.
_AI_ECOSYSTEM_PACKAGES: tuple[tuple[str, str], ...] = (
    ("pip", "langchain"),
    ("pip", "langchain-core"),
    ("pip", "langgraph"),
    ("pip", "crewai"),
    ("pip", "autogen-agentchat"),
    ("pip", "openai"),
    ("pip", "anthropic"),
    ("pip", "transformers"),
    ("pip", "llama-index"),
    ("npm", "langchain"),
    ("npm", "@langchain/core"),
    ("npm", "@anthropic-ai/sdk"),
)


def is_enabled() -> bool:
    """``ACP_THREAT_INTEL_FETCH=1`` opts in. Off by default."""
    return os.environ.get("ACP_THREAT_INTEL_FETCH", "").strip() in ("1", "true", "yes")


# ── GitHub Security Advisories source ───────────────────────────────────

_GHSA_SEVERITY_MAP: dict[str, str] = {
    "critical": "CRITICAL",
    "high": "HIGH",
    "moderate": "MEDIUM",
    "low": "LOW",
    "unknown": "LOW",
}


def _ghsa_to_advisory(ghsa: dict, *, ecosystem: str, package: str) -> dict | None:
    """Translate a single GitHub Advisories REST entry into our advisory shape.

    Drops entries we can't parse cleanly — never raises."""
    try:
        sev_raw = (ghsa.get("severity") or "").lower()
        severity = _GHSA_SEVERITY_MAP.get(sev_raw, "LOW")
        ghsa_id = ghsa.get("ghsa_id") or ghsa.get("id") or ""
        if not ghsa_id:
            return None
        title = (ghsa.get("summary") or "")[:512]
        if not title:
            return None
        url = ghsa.get("html_url") or ghsa.get("url") or ""
        published = (ghsa.get("published_at") or "")[:10]  # ISO date prefix
        # Best-effort ACP-control mapping by keyword. Conservative —
        # unmatched advisories get an empty acp_control so the operator
        # UI just shows them without a deep-link.
        acp_control = _guess_acp_control(title, ghsa.get("description", ""))
        return {
            "id": ghsa_id,
            "category": "framework_advisory",
            "title": title,
            "severity": severity,
            "summary": (ghsa.get("description") or title)[:1024],
            "source": f"github:{ecosystem}:{package}",
            "url": url,
            "acp_control": acp_control,
            "published": published or "",
            "ecosystem": ecosystem,
            "package": package,
        }
    except Exception as e:  # noqa: BLE001 — never break a fetch tick on one bad row
        logger.debug("GHSA parse failed (%s)", e)
        return None


# Best-effort title-keyword → Q-control mapping. Covers the handful of
# vocabulary classes most AI-package CVEs land in. Anything outside
# returns "" so the UI degrades cleanly.
_TITLE_KEYWORD_TO_Q: tuple[tuple[tuple[str, ...], str], ...] = (
    (("prompt injection", "jailbreak", "system prompt"), "Q29_InjectionFirewall"),
    (("ssrf", "request forgery"), "Q29_InjectionFirewall"),
    (("rce", "remote code execution", "code injection"), "Q30_ToolPermissionMatrix"),
    (("path traversal", "directory traversal", "arbitrary file"), "Q34_DataResidency"),
    (("denial of service", "dos", "resource exhaustion"), "Q33_RateLimiter"),
    (("information disclosure", "data leak", "sensitive data"), "Q25_PIIScanner"),
    (("authentication", "auth bypass", "privilege escalation"), "Q20_AgentAuthenticator"),
    (("supply chain", "dependency", "malicious package"), "Q16_DependencyManager"),
    (("xss", "cross-site"), "Q5_ContentScanner"),
    (("hallucination", "fabrication"), "Q28_HallucinationGuard"),
    (("policy", "guardrail bypass"), "Q2_PolicyEngine"),
)


def _guess_acp_control(title: str, description: str) -> str:
    """Return the ACP control id whose keyword-set best matches the
    advisory text. Empty string when nothing matches — the UI handles
    blank acp_control gracefully."""
    haystack = f"{title}\n{description}".lower()
    for keywords, q_control in _TITLE_KEYWORD_TO_Q:
        if any(kw in haystack for kw in keywords):
            return q_control
    return ""


def fetch_github_advisories(
    *, packages: tuple[tuple[str, str], ...] = _AI_ECOSYSTEM_PACKAGES,
    timeout_sec: float = HTTP_TIMEOUT_SEC,
    per_package_limit: int = PER_SOURCE_LIMIT,
) -> list[dict]:
    """Pull AI-ecosystem advisories from the GitHub REST API.

    Returns a list of advisory dicts in our shape. On any error
    (network, parse, schema drift), returns ``[]`` so the caller's
    DB upsert just skips — the static seed is still authoritative.
    """
    try:
        import httpx
    except Exception as e:  # noqa: BLE001
        logger.debug("httpx unavailable (%s); skipping GitHub fetch", e)
        return []

    # v59.6 — bounded retry on transient failures. Without this, a
    # single slow / 503 / connection-reset response wiped the entire
    # per-package fetch for the cycle, leaving the threat-intel table
    # 24 h stale on intermittent GitHub issues.
    deadline = time.monotonic() + 60.0   # cap whole-call wall time
    out: list[dict] = []
    for ecosystem, package in packages:
        if time.monotonic() > deadline:
            logger.warning(
                "github advisories deadline reached; aborting after "
                "%d advisories — remaining packages will be retried "
                "next cycle", len(out),
            )
            break

        url = (
            "https://api.github.com/advisories"
            f"?ecosystem={ecosystem}&affects={package}&per_page={per_package_limit}"
        )
        resp = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
                    resp = client.get(url, headers={
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                    })
                # 429/503 are transient — retry. Anything else (200, 4xx)
                # we keep so the outer status-code branch below handles it.
                if resp.status_code in (429, 503):
                    raise httpx.HTTPStatusError(
                        f"transient {resp.status_code}",
                        request=resp.request, response=resp,
                    )
                break
            except (httpx.TimeoutException, httpx.ConnectError,
                    httpx.HTTPStatusError) as e:
                if attempt == 2:
                    logger.warning(
                        "github fetch retries exhausted for %s/%s: %s",
                        ecosystem, package, e,
                    )
                    resp = None
                    break
                # 0.5s, 1s, 2s exponential backoff with light jitter.
                time.sleep(0.5 * (2 ** attempt))
            except Exception as e:  # noqa: BLE001
                # Schema-drift / parse-level failures aren't retryable.
                logger.warning(
                    "github fetch failed (non-retryable) for %s/%s: %s",
                    ecosystem, package, e,
                )
                resp = None
                break

        if resp is None:
            continue
        if resp.status_code != 200:
            logger.warning(
                "github advisories returned %d for %s/%s (skipping)",
                resp.status_code, ecosystem, package,
            )
            continue
        try:
            payload = resp.json()
        except Exception as e:  # noqa: BLE001
            logger.warning("github advisories JSON parse failed: %s", e)
            continue
        if not isinstance(payload, list):
            continue
        for entry in payload[:per_package_limit]:
            if not isinstance(entry, dict):
                continue
            advisory = _ghsa_to_advisory(
                entry, ecosystem=ecosystem, package=package,
            )
            if advisory:
                out.append(advisory)
    return out


# ── DB upsert + summary ─────────────────────────────────────────────────

def upsert_fetched_advisories(
    session, advisories: list[dict], *,
    source_label: str = "github_advisories",
    ttl_days: int = DEFAULT_TTL_DAYS,
) -> tuple[int, int]:
    """Upsert a list of fetched advisories into ``threat_intel_fetched``.

    Returns ``(inserted, updated)`` so the caller can log a
    one-line summary. Idempotent: each call refreshes ``fetched_at``
    and ``data_json`` for existing rows."""
    from db import ThreatIntelFetchedModel
    if not advisories:
        return (0, 0)

    now = datetime.utcnow()
    expires = now + timedelta(days=ttl_days)
    inserted = 0
    updated = 0

    for adv in advisories:
        adv_id = adv.get("id")
        if not adv_id:
            continue
        try:
            row = session.get(ThreatIntelFetchedModel, adv_id)
            if row is None:
                row = ThreatIntelFetchedModel(
                    id=adv_id,
                    source=source_label,
                    severity=(adv.get("severity") or "LOW"),
                    category=(adv.get("category") or "framework_advisory"),
                    data_json=json.dumps(adv),
                    fetched_at=now,
                    expires_at=expires,
                )
                session.add(row)
                inserted += 1
            else:
                row.severity = adv.get("severity") or row.severity
                row.category = adv.get("category") or row.category
                row.data_json = json.dumps(adv)
                row.fetched_at = now
                row.expires_at = expires
                updated += 1
        except Exception as e:  # noqa: BLE001
            logger.warning("upsert failed for advisory %s: %s", adv_id, e)
            continue

    try:
        session.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning("threat_intel_fetched commit failed: %s", e)
        session.rollback()
        return (0, 0)

    return (inserted, updated)


def prune_expired(session, *, now: datetime | None = None) -> int:
    """Drop rows whose ``expires_at`` is in the past. Returns the
    number of rows removed. Cheap — runs alongside the fetch tick."""
    from db import ThreatIntelFetchedModel
    now = now or datetime.utcnow()
    try:
        n = (
            session.query(ThreatIntelFetchedModel)
            .filter(ThreatIntelFetchedModel.expires_at.isnot(None))
            .filter(ThreatIntelFetchedModel.expires_at < now)
            .delete(synchronize_session=False)
        )
        session.commit()
        return int(n or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning("prune_expired failed: %s", e)
        session.rollback()
        return 0


def fetch_and_persist_once(session) -> dict:
    """Single-shot orchestrator: fetch all sources, upsert, prune,
    return a one-shot summary suitable for HTTP responses or the
    scheduler log line.

    Caller must hold the leader-lock — this writes to the DB."""
    out: dict[str, Any] = {
        "enabled": is_enabled(),
        "fetched": 0,
        "inserted": 0,
        "updated": 0,
        "pruned": 0,
        "by_source": {},
        "started_at": datetime.utcnow().isoformat(),
    }
    if not is_enabled():
        out["skipped_reason"] = "ACP_THREAT_INTEL_FETCH not set"
        return out

    advisories = fetch_github_advisories()
    out["fetched"] = len(advisories)
    out["by_source"]["github_advisories"] = len(advisories)

    inserted, updated = upsert_fetched_advisories(
        session, advisories, source_label="github_advisories",
    )
    out["inserted"] = inserted
    out["updated"] = updated
    out["pruned"] = prune_expired(session)
    out["completed_at"] = datetime.utcnow().isoformat()
    logger.info(
        "[threat_intel_fetcher] fetched=%d inserted=%d updated=%d pruned=%d",
        out["fetched"], out["inserted"], out["updated"], out["pruned"],
    )
    return out


__all__ = [
    "DEFAULT_TTL_DAYS",
    "PER_SOURCE_LIMIT",
    "HTTP_TIMEOUT_SEC",
    "is_enabled",
    "fetch_github_advisories",
    "upsert_fetched_advisories",
    "prune_expired",
    "fetch_and_persist_once",
]
