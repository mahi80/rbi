"""Threat-Impact Detector — v59.4 (detection only; v59.5 will add auto-pause).

For each curated advisory in seed/ai_threat_intel.json + any live-fetched
intel, scan every non-test agent and decide whether the agent is *impacted*:

    framework match  : advisory.affects_frameworks contains agent.framework.lower()
    MCP server match : advisory.affects_mcp_servers matches a hostname / slug
                       in any MCPServerTrustModel.mcp_url for this agent

On a positive match we write ONE HIGH MascotAlert per (advisory_id, agent_id)
pair within a 24 h idempotency window — without the dedup the scheduled job
would re-fire the same alert every hour. The advisory's ACP control mapping
goes into the alert message so the operator immediately sees the mitigation.

v59.4 surface (kept narrow on purpose):
  - ``scan_all_agents(session) -> dict`` runs the full scan
  - ``match_agent(agent, advisory, mcp_urls) -> tuple[bool, str]`` is pure +
    deterministic for unit tests
  - NO auto-pause. The next ship (v59.5) adds AgentModel.paused_at + the
    ``ACP_THREAT_AUTO_PAUSE`` env flag + the corresponding SDK enforcement.
    Auto-pausing a financial agent on a false positive is a customer
    incident — detection alone first, then enforcement after operator-led
    canary verification.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger("acp.cyber_threat_impact")

# Idempotency window — same (advisory, agent) pair can re-alert after this gap.
# 24 h matches the daily threat-intel fetcher cadence; new severity bumps from
# the upstream feed will surface as a fresh alert the next day.
ALERT_DEDUP_WINDOW_HOURS = 24

# Severity ladder for advisories → alert severity. Fix #9 (2026-04-27):
# previously MEDIUM advisories were elevated to HIGH alerts on the theory
# that "any agent exposed to a known threat is operator-actionable". In
# practice this drowned the operator's HIGH bucket in OWASP-LLM-03/04/09/10
# noise (10 of 16 seed advisories are MEDIUM with empty affects_* arrays
# anyway, so they don't fire — but the few that do match overwhelmed real
# CRITICALs). Now MEDIUM stays MEDIUM; CRITICAL keeps the auto-pause path.
_SEVERITY_TO_ALERT = {
    "CRITICAL": "CRITICAL",
    "HIGH": "HIGH",
    "MEDIUM": "MEDIUM",
    "LOW": "LOW",
    "INFO": "INFO",
}


def _load_advisories(session: Optional[Session] = None) -> list[dict[str, Any]]:
    """Curated seed file + (when a session is given) the live-fetched and AEGIS-published advisories
    in ``threat_intel_fetched`` that have not expired; seed wins on id collisions. The unit tests
    call it without a session for the pure path."""
    seed = Path(__file__).parent / "seed" / "ai_threat_intel.json"
    curated: list[dict[str, Any]] = []
    if seed.exists():
        try:
            curated = json.loads(seed.read_text(encoding="utf-8")).get("advisories", []) or []
        except Exception as e:  # noqa: BLE001
            logger.warning("[threat_impact] seed load failed: %s", e)
    if session is None:
        return curated
    try:
        from datetime import datetime as _dt
        from db import ThreatIntelFetchedModel
        now = _dt.utcnow()
        rows = (session.query(ThreatIntelFetchedModel)
                .filter((ThreatIntelFetchedModel.expires_at.is_(None)) | (ThreatIntelFetchedModel.expires_at > now)).all())
        fetched = [r.data for r in rows if isinstance(r.data, dict) and r.data.get("id") and r.data.get("category")]
    except Exception as e:  # noqa: BLE001 — fetched intel is a bonus; the curated seed still scans
        logger.warning("[threat_impact] fetched advisories unavailable (%s); scanning the curated seed only", e)
        return curated
    seen = {a.get("id") for a in curated}
    return curated + [a for a in fetched if a.get("id") not in seen]


def _normalise_mcp_url(url: str) -> str:
    """Lowercase + strip scheme so 'GPT-Researcher' matches 'gpt-researcher'
    and 'https://litellm.example.com' matches the 'litellm' marker."""
    if not url:
        return ""
    u = url.strip().lower()
    for prefix in ("https://", "http://", "stdio://", "ws://", "wss://"):
        if u.startswith(prefix):
            u = u[len(prefix):]
            break
    return u


def match_agent(
    agent_framework: str | None,
    agent_mcp_urls: list[str],
    advisory: dict[str, Any],
) -> tuple[bool, str]:
    """Pure matcher — given the things we know about an agent + an advisory,
    return (True, reason) on impact, (False, "") otherwise.

    Conservative on purpose: only fires when the advisory carries an explicit
    ``affects_frameworks`` or ``affects_mcp_servers`` array AND a value in
    that array maps to the agent. No fuzzy substring matching. False
    positives at this layer turn into operator-visible alerts the operator
    must acknowledge — keep them rare."""
    aff_fw = [str(x).lower() for x in (advisory.get("affects_frameworks") or [])]
    aff_mcp = [str(x).lower() for x in (advisory.get("affects_mcp_servers") or [])]

    if aff_fw and agent_framework:
        fw = agent_framework.strip().lower()
        if fw in aff_fw:
            return True, f"framework={fw} listed in advisory.affects_frameworks"

    if aff_mcp and agent_mcp_urls:
        normalised = [_normalise_mcp_url(u) for u in agent_mcp_urls]
        for marker in aff_mcp:
            for nu in normalised:
                if marker and marker in nu:
                    return True, (
                        f"MCP server '{nu}' matched advisory.affects_mcp_servers "
                        f"marker '{marker}'"
                    )
    return False, ""


def alert_signature(advisory_id: str, agent_id: str) -> str:
    """Idempotency key for the MascotAlert.signature column. Stable across
    scheduler ticks so the dedup window can suppress repeat alerts."""
    return f"threat_impact:{advisory_id}:{agent_id}"


def _recent_alert_exists(session: Session, signature: str) -> bool:
    from db import MascotAlertModel
    cutoff = datetime.utcnow() - timedelta(hours=ALERT_DEDUP_WINDOW_HOURS)
    return session.query(MascotAlertModel).filter(
        MascotAlertModel.signature == signature,
        MascotAlertModel.created_at >= cutoff,
    ).first() is not None


def _build_alert_row(
    advisory: dict[str, Any],
    agent_id: str,
    bu: str,
    match_reason: str,
) -> dict[str, Any]:
    sev = _SEVERITY_TO_ALERT.get(advisory.get("severity", "LOW"), "MEDIUM")
    title = f"Threat impact: {advisory.get('id', '?')} — {(advisory.get('title') or '')[:120]}"
    message = (
        f"Q correlated this agent against the threat intel library.\n\n"
        f"**Advisory**: {advisory.get('id', '?')} ({advisory.get('severity', '?')}, "
        f"published {advisory.get('published', '?')})\n"
        f"**Title**: {advisory.get('title', '?')}\n"
        f"**Why this agent is impacted**: {match_reason}\n"
        f"**Mitigation control**: {advisory.get('acp_control', 'not mapped')} — "
        f"check this control's status in /governance-map.\n"
        f"**Source**: {advisory.get('source', '?')} ({advisory.get('url', '')})\n\n"
        f"Acknowledge this alert once you've verified the agent is patched / "
        f"the affected MCP server is replaced. v59.5 will add an opt-in "
        f"auto-pause behind ACP_THREAT_AUTO_PAUSE=1."
    )
    return {
        "severity": sev,
        "issue_type": "threat_impact",
        "agent_id": agent_id,
        "title": title[:512],
        "message": message,
        "signature": alert_signature(advisory.get("id", "?"), agent_id),
        # bu lives in context_json (MascotAlertModel has no bu column);
        # the Watch UI filters via the agent join.
        "context_json": json.dumps({
            "bu": bu,
            "advisory_id": advisory.get("id"),
            "advisory_category": advisory.get("category"),
            "match_reason": match_reason,
            "acp_control": advisory.get("acp_control"),
            "scanner_version": "v59.4",
        }, default=str),
    }


def scan_all_agents(session: Session) -> dict[str, int]:
    """Iterate every non-test agent against every advisory; write deduped
    HIGH MascotAlerts on impact. Returns counters for the scheduler log.

    v59.5.2 additions: wall-clock time-budget cap (default 60 s, configurable
    via ACP_THREAT_IMPACT_MAX_SECONDS) so a runaway scan can't overlap the
    next hourly tick. Prometheus metrics emitted from the inner loop."""
    import time as _t
    from db import AgentModel, MCPServerTrustModel, MascotAlertModel, AuditModel

    try:
        advisories = _load_advisories(session)
    except TypeError:                              # tests patch _load_advisories with a zero-arg callable
        advisories = _load_advisories()
    if not advisories:
        return {"agents": 0, "advisories": 0, "matches": 0, "alerts_written": 0,
                "deduped": 0, "auto_paused": 0, "elapsed_seconds": 0.0,
                "aborted_for_budget": False}

    agents = session.query(AgentModel).filter(
        AgentModel.is_test_agent == False,  # noqa: E712
    ).all()

    matches = 0
    alerts_written = 0
    deduped = 0
    paused_count = 0
    auto_pause_on = is_auto_pause_enabled()
    start_t = _t.time()
    max_seconds = float(os.environ.get("ACP_THREAT_IMPACT_MAX_SECONDS", "60"))
    aborted = False

    # v59.5.2: try to import the metrics module — best-effort, don't crash
    # the scan if Prometheus isn't installed in this environment.
    try:
        from metrics import (
            acp_threat_impact_matches_total,
            acp_threat_impact_alerts_written_total,
            acp_threat_impact_paused_total,
            acp_threat_impact_last_scan_seconds,
            acp_threat_impact_last_scan_at,
        )
        _metrics_on = True
    except Exception:
        _metrics_on = False

    # Fix #8 (2026-04-27): explicit `i` counter. The previous
    # ``len([a for a in agents if a is agent or a.id < agent.id])`` did a
    # string-compare on UUID hex IDs (alphabetical, not chronological) so
    # the "stopped after N agents" log was meaningless. With an explicit
    # counter the operator can now correlate "scan aborted at index N of M"
    # with the agents query order to know exactly which agents the
    # scheduler did NOT cover this hour.
    for i, agent in enumerate(agents):
        if (_t.time() - start_t) > max_seconds:
            logger.warning(
                "[threat_impact] scan time budget exceeded (%.1fs > %.1fs); "
                "stopped after %d of %d agents (index %d skipped onwards)",
                _t.time() - start_t, max_seconds, i, len(agents), i,
            )
            aborted = True
            break
        mcp_rows = session.query(MCPServerTrustModel).filter(
            MCPServerTrustModel.agent_id == agent.id,
        ).all()
        mcp_urls = [m.mcp_url for m in mcp_rows if m.mcp_url]
        for adv in advisories:
            ok, reason = match_agent(agent.framework, mcp_urls, adv)
            if not ok:
                continue
            matches += 1
            if _metrics_on:
                acp_threat_impact_matches_total.labels(
                    severity=adv.get("severity", "?")).inc()
            sig = alert_signature(adv.get("id", "?"), agent.id)
            already_alerted = _recent_alert_exists(session, sig)

            row = _build_alert_row(adv, agent.id, agent.bu or "", reason)
            if already_alerted:
                deduped += 1
                # v59.5.3 fix: don't `continue` here — we still need to
                # consider auto-pause below. Earlier the continue meant a
                # CRITICAL match that was already alert-deduped never
                # reached the pause check (e.g., flag flipped ON between
                # ticks: first tick wrote alert with flag OFF, second
                # tick deduped + skipped pause). Now we just skip the
                # alert/audit writes but still evaluate pause.
            else:
                session.add(MascotAlertModel(
                    id=uuid.uuid4().hex[:16],
                    **row,
                ))
                if _metrics_on:
                    acp_threat_impact_alerts_written_total.labels(
                        severity=row["severity"]).inc()
                session.add(AuditModel(
                    agent_id=agent.id,
                    tool_name="THREAT_IMPACT_DETECTED",
                    bu=str(agent.bu or "")[:64],
                    user_role="system",
                    allowed=True,
                    reason=f"advisory={adv.get('id')}; match={reason}"[:2000],
                    query_text=f"scanner=v59.5; advisory_severity={adv.get('severity')}"[:2000],
                    response_summary=f"alert_severity={row['severity']}; signature={sig}"[:2000],
                    args_json=row["context_json"],
                    span_type="threat_impact_scan",
                ))
                alerts_written += 1

            # v59.5: auto-pause on CRITICAL match if the operator has
            # opted in via ACP_THREAT_AUTO_PAUSE=1. Only one pause per
            # agent per scan — if this agent already got paused on a prior
            # advisory in this loop, pause_agent() returns False (no-op).
            # v59.5.3: this block now runs even when the alert deduped,
            # so flag-flip-mid-cycle still pauses correctly.
            if (
                auto_pause_on
                and adv.get("severity") == "CRITICAL"
                and pause_agent(session, agent.id, adv.get("id", "?"), reason)
            ):
                paused_count += 1
                if _metrics_on:
                    acp_threat_impact_paused_total.inc()
                session.add(AuditModel(
                    agent_id=agent.id,
                    tool_name="THREAT_IMPACT_AUTO_PAUSE",
                    bu=str(agent.bu or "")[:64],
                    user_role="system",
                    allowed=False,
                    reason=f"AUTO-PAUSED on {adv.get('id')} ({reason})"[:2000],
                    query_text="scanner=v59.5; ACP_THREAT_AUTO_PAUSE=1"[:2000],
                    response_summary=f"agent paused; unpause via /api/agents/{agent.id}/unpause"[:2000],
                    args_json=row["context_json"],
                    span_type="threat_impact_scan",
                ))

    if alerts_written or paused_count:
        session.commit()

    elapsed = _t.time() - start_t
    if _metrics_on:
        acp_threat_impact_last_scan_seconds.set(elapsed)
        acp_threat_impact_last_scan_at.set(_t.time())

    return {
        "agents": len(agents),
        "advisories": len(advisories),
        "matches": matches,
        "alerts_written": alerts_written,
        "deduped": deduped,
        "auto_paused": paused_count,
        "auto_pause_enabled": auto_pause_on,
        "elapsed_seconds": round(elapsed, 3),
        "aborted_for_budget": aborted,
    }


def is_scan_enabled() -> bool:
    """Master flag — scheduled tick is opt-in via ACP_THREAT_IMPACT_SCAN=1.
    On-demand /api/cyber-risk/threat-impact-scan endpoint runs regardless
    of this flag (operator chose to scan)."""
    return os.environ.get("ACP_THREAT_IMPACT_SCAN", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def is_auto_pause_enabled() -> bool:
    """v59.5 — second-stage flag. When ON, scan_all_agents auto-pauses
    every agent with at least one CRITICAL advisory match. Default OFF
    because a false-positive pause on a financial agent is a customer
    incident — the operator opts in only after they've eyeballed a few
    detection cycles in v59.4 mode and trust the matcher.

    Pause = AgentModel.paused_at is set; the heartbeat + audit-batch
    endpoints return 423 Locked so the SDK stops doing real LLM work.
    Operator clears via POST /api/agents/{id}/unpause."""
    return os.environ.get("ACP_THREAT_AUTO_PAUSE", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def pause_agent(
    session: Session,
    agent_id: str,
    advisory_id: str,
    match_reason: str,
    *,
    paused_by: str = "system:threat_impact",
) -> bool:
    """Set AgentModel.paused_at + paused_reason + paused_by. Returns True
    on first pause (caller writes the matching MascotAlert + audit row),
    False if the agent was already paused (no-op so the hourly tick doesn't
    overwrite an operator-supplied pause reason).

    H1 fix (2026-04-27): on successful pause, invalidate the dashboard's
    in-process pause-state cache so the very next heartbeat returns 423
    instead of waiting up to 30 s for the cache TTL. Late-import to avoid
    a circular dep with app.py; swallow ImportError when running standalone
    (e.g. unit tests, CLI scripts).
    """
    from db import AgentModel
    agent = session.query(AgentModel).filter(AgentModel.id == agent_id).first()
    if agent is None:
        return False
    if agent.paused_at is not None:
        return False  # already paused — don't overwrite
    agent.paused_at = datetime.utcnow()
    agent.paused_reason = (
        f"Auto-paused by Q on advisory {advisory_id}. {match_reason} "
        f"Unpause via POST /api/agents/{agent_id}/unpause once mitigated."
    )[:1000]
    agent.paused_by = paused_by[:64]
    session.flush()
    # Tell the dashboard process to drop its cached active-state for this
    # agent so the next heartbeat sees the pause immediately.
    # Only check ``sys.modules`` rather than ``import app``: a fresh import
    # would trigger app.py's startup bootstrap (DB connect, OAuth client
    # init, etc.) which we explicitly do not want to run inside a scanner
    # or test process. If app isn't already loaded, there is no cache to
    # invalidate — we're not running inside the dashboard worker.
    try:
        import sys as _sys
        _app = _sys.modules.get("app")
        if _app is not None and hasattr(_app, "_invalidate_pause_cache"):
            _app._invalidate_pause_cache(agent_id)
    except Exception:  # noqa: BLE001
        # Best-effort — never fail the pause write because the cache hook
        # threw. The 30 s TTL will catch up if invalidation misses.
        pass
    return True


def unpause_agent(
    session: Session,
    agent_id: str,
    *,
    unpaused_by: str = "operator",
) -> bool:
    """Clear pause state. Returns True if the agent was paused (caller
    writes the audit row), False if it wasn't paused (no-op)."""
    from db import AgentModel
    agent = session.query(AgentModel).filter(AgentModel.id == agent_id).first()
    if agent is None or agent.paused_at is None:
        return False
    agent.paused_at = None
    agent.paused_reason = None
    agent.paused_by = None
    session.flush()
    return True
