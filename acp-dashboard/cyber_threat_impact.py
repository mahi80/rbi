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
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger("acp.cyber_threat_impact")

# Idempotency window — same (advisory, agent) pair can re-alert after this gap.
# 24 h matches the daily threat-intel fetcher cadence; new severity bumps from
# the upstream feed will surface as a fresh alert the next day.
ALERT_DEDUP_WINDOW_HOURS = 24

# Severity ladder for advisories → alert severity. We don't elevate INFO/LOW
# advisories to HIGH alerts (would be noise). MEDIUM+ bumps to HIGH because
# any agent currently exposed to a known threat is operator-actionable.
_SEVERITY_TO_ALERT = {
    "CRITICAL": "CRITICAL",
    "HIGH": "HIGH",
    "MEDIUM": "HIGH",
    "LOW": "MEDIUM",
    "INFO": "LOW",
}


def _load_advisories() -> list[dict[str, Any]]:
    """Read the curated seed file. Live-fetched intel (mascot_threat_intel)
    is queried separately by the scheduled tick — this function is for the
    pure path the unit tests exercise."""
    seed = Path(__file__).parent / "seed" / "ai_threat_intel.json"
    if not seed.exists():
        return []
    try:
        return json.loads(seed.read_text(encoding="utf-8")).get("advisories", []) or []
    except Exception as e:  # noqa: BLE001
        logger.warning("[threat_impact] seed load failed: %s", e)
        return []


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
    HIGH MascotAlerts on impact. Returns counters for the scheduler log."""
    from db import AgentModel, MCPServerTrustModel, MascotAlertModel, AuditModel

    advisories = _load_advisories()
    if not advisories:
        return {"agents": 0, "advisories": 0, "matches": 0, "alerts_written": 0,
                "deduped": 0}

    agents = session.query(AgentModel).filter(
        AgentModel.is_test_agent == False,  # noqa: E712
    ).all()

    matches = 0
    alerts_written = 0
    deduped = 0

    for agent in agents:
        mcp_rows = session.query(MCPServerTrustModel).filter(
            MCPServerTrustModel.agent_id == agent.id,
        ).all()
        mcp_urls = [m.mcp_url for m in mcp_rows if m.mcp_url]
        for adv in advisories:
            ok, reason = match_agent(agent.framework, mcp_urls, adv)
            if not ok:
                continue
            matches += 1
            sig = alert_signature(adv.get("id", "?"), agent.id)
            if _recent_alert_exists(session, sig):
                deduped += 1
                continue
            row = _build_alert_row(adv, agent.id, agent.bu or "", reason)
            session.add(MascotAlertModel(
                id=uuid.uuid4().hex[:16],
                **row,
            ))
            session.add(AuditModel(
                agent_id=agent.id,
                tool_name="THREAT_IMPACT_DETECTED",
                bu=str(agent.bu or "")[:64],
                user_role="system",
                allowed=True,
                reason=f"advisory={adv.get('id')}; match={reason}"[:2000],
                query_text=f"scanner=v59.4; advisory_severity={adv.get('severity')}"[:2000],
                response_summary=f"alert_severity={row['severity']}; signature={sig}"[:2000],
                args_json=row["context_json"],
                span_type="threat_impact_scan",
            ))
            alerts_written += 1

    if alerts_written:
        session.commit()

    return {
        "agents": len(agents),
        "advisories": len(advisories),
        "matches": matches,
        "alerts_written": alerts_written,
        "deduped": deduped,
    }


def is_scan_enabled() -> bool:
    """Master flag — scheduled tick is opt-in via ACP_THREAT_IMPACT_SCAN=1.
    On-demand /api/cyber-risk/threat-impact-scan endpoint runs regardless
    of this flag (operator chose to scan)."""
    return os.environ.get("ACP_THREAT_IMPACT_SCAN", "").strip().lower() in {
        "1", "true", "yes", "on",
    }
