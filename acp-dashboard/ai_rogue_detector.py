"""Mythos rogue-detection scanner — v54.0 Phase 1.

Pure detector module. Five detectors run against a SQLAlchemy Session and
emit alert dicts shaped:

    {
        "severity":  "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO",
        "issue_type": "heartbeat_silence" | "fresh_incident" |
                      "control_spike" | "budget_runaway" |
                      "undeclared_subagent",
        "agent_id":   str | None,
        "title":      str,
        "message":    str,
        "action_cta": [ {label, href?, action?, agent_id?}, ... ],
        "signature":  str,   # idempotency key for the mascot_alerts table
        "context":    dict,  # raw signal so the caller can run it through
                             # ai_monitor.summarize_event() for narration
    }

Caller (the scheduler tick in app.py) is responsible for:
  - opening the Session
  - persisting alerts via the mascot_alerts table, deduplicating by signature
  - optionally narrating via ai_monitor.summarize_event(...)

Fail-quiet: each detector wraps its body in try/except and returns [] on
error. A single broken query never crashes the scanner tick.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.ai_rogue_detector")


# ── Severity scaling helpers ─────────────────────────────────────────────

def _heartbeat_severity(gap_seconds: float) -> str:
    if gap_seconds > 900:
        return "CRITICAL"
    if gap_seconds > 300:
        return "HIGH"
    return "MEDIUM"


def _spike_severity(ratio: float) -> str:
    if ratio >= 5.0:
        return "CRITICAL"
    if ratio >= 3.0:
        return "HIGH"
    return "MEDIUM"


def _budget_severity(ratio: float) -> str:
    if ratio >= 4.0:
        return "CRITICAL"
    if ratio >= 3.0:
        return "HIGH"
    return "MEDIUM"


def _incident_severity(p_level: str) -> str:
    return {"P1": "CRITICAL", "P2": "HIGH", "P3": "MEDIUM", "P4": "LOW"}.get(
        (p_level or "").upper(), "MEDIUM"
    )


# ── Detectors ────────────────────────────────────────────────────────────

def detect_heartbeat_silence(session, *, now: datetime | None = None) -> list[dict]:
    """Running agents whose last_heartbeat aged out (>60s).

    Severity scales with gap: 60-300s MEDIUM, 300-900s HIGH, >900s CRITICAL.
    Test agents are excluded — they don't carry production SLAs.
    """
    try:
        from db import AgentModel  # local import keeps tests independent
        now = now or datetime.utcnow()
        cutoff = now - timedelta(seconds=60)
        rows = (
            session.query(AgentModel)
            .filter(AgentModel.status == "running")
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .filter(AgentModel.last_heartbeat.isnot(None))
            .filter(AgentModel.last_heartbeat < cutoff)
            .all()
        )
        out: list[dict] = []
        for a in rows:
            gap_s = (now - a.last_heartbeat).total_seconds()
            sev = _heartbeat_severity(gap_s)
            mins = int(gap_s // 60)
            out.append({
                "severity": sev,
                "issue_type": "heartbeat_silence",
                "agent_id": a.id,
                "title": f"{a.name} silent for {mins}m",
                "message": (
                    f"{a.name} hasn't checked in for {mins} minute(s) "
                    f"but is still marked running. May have crashed."
                ),
                "action_cta": [
                    {"label": "Open monitor", "href": f"/agents/{a.id}/monitor"},
                    {"label": "Pause", "action": "pause_agent", "agent_id": a.id},
                    {"label": "Kill", "action": "kill_agent", "agent_id": a.id},
                ],
                "signature": f"heartbeat_silence:{a.id}",
                "context": {
                    "agent_id": a.id, "agent_name": a.name,
                    "gap_seconds": int(gap_s),
                    "last_heartbeat": a.last_heartbeat.isoformat(),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("heartbeat detector failed: %s", e)
        return []


def detect_fresh_incidents(session, *, now: datetime | None = None) -> list[dict]:
    """Unresolved P1/P2 incidents created in the last 15 min."""
    try:
        from db import IncidentModel
        now = now or datetime.utcnow()
        since = now - timedelta(minutes=15)
        rows = (
            session.query(IncidentModel)
            .filter(IncidentModel.created_at >= since)
            .filter(IncidentModel.severity.in_(("P1", "P2")))
            .filter(~IncidentModel.status.in_(("RESOLVED", "CLOSED")))
            .order_by(IncidentModel.created_at.desc())
            .all()
        )
        out: list[dict] = []
        for inc in rows:
            sev = _incident_severity(inc.severity or "")
            target_name = inc.agent_name or inc.agent_id or "platform"
            out.append({
                "severity": sev,
                "issue_type": "fresh_incident",
                "agent_id": inc.agent_id,
                "title": f"{inc.severity} {inc.incident_type or 'incident'} on {target_name}",
                "message": (
                    f"{inc.title or inc.incident_type or 'New incident'}"
                    f" — {inc.severity}, opened just now and still {inc.status or 'OPEN'}."
                ),
                "action_cta": [
                    {"label": "Open incidents", "href": "/incidents"},
                    *([{"label": "Pause agent", "action": "pause_agent", "agent_id": inc.agent_id}]
                      if inc.agent_id else []),
                ][:3],
                "signature": f"fresh_incident:{inc.id}",
                "context": {
                    "incident_id": inc.id,
                    "incident_type": inc.incident_type,
                    "severity": inc.severity,
                    "agent_id": inc.agent_id,
                    "agent_name": inc.agent_name,
                    "title": inc.title,
                    "created_at": inc.created_at.isoformat() if inc.created_at else None,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("incident detector failed: %s", e)
        return []


def detect_control_spike(
    session,
    *,
    now: datetime | None = None,
    window_minutes: int = 10,
    ratio_threshold: float = 3.0,
    min_count: int = 3,
) -> list[dict]:
    """Incident bursts on (agent_id, incident_type) > 3x baseline 24h ago.

    Uses IncidentModel as the proxy for "control firing" — incident_type
    carries the policy/control identifier (e.g. PII_LEAK, BUDGET_EXCEEDED)
    so we can group by it without joining into other tables.

    Requires at least `min_count` incidents in the current window so a
    single P3 fluke doesn't trip a 3x ratio against a quiet baseline.
    """
    try:
        from sqlalchemy import func
        from db import IncidentModel
        now = now or datetime.utcnow()
        win = timedelta(minutes=window_minutes)

        # Current window
        cur_since = now - win
        cur_rows = (
            session.query(
                IncidentModel.agent_id,
                IncidentModel.incident_type,
                func.count(IncidentModel.id).label("n"),
            )
            .filter(IncidentModel.created_at >= cur_since)
            .filter(IncidentModel.agent_id.isnot(None))
            .group_by(IncidentModel.agent_id, IncidentModel.incident_type)
            .all()
        )
        if not cur_rows:
            return []

        # Baseline 24h ago, same window length
        base_end = now - timedelta(hours=24)
        base_start = base_end - win
        base_rows = (
            session.query(
                IncidentModel.agent_id,
                IncidentModel.incident_type,
                func.count(IncidentModel.id).label("n"),
            )
            .filter(IncidentModel.created_at >= base_start)
            .filter(IncidentModel.created_at < base_end)
            .filter(IncidentModel.agent_id.isnot(None))
            .group_by(IncidentModel.agent_id, IncidentModel.incident_type)
            .all()
        )
        baseline = {(r.agent_id, r.incident_type): r.n for r in base_rows}

        out: list[dict] = []
        for r in cur_rows:
            if r.n < min_count:
                continue
            base = baseline.get((r.agent_id, r.incident_type), 0)
            # Treat zero baseline as 1 so first-time bursts still surface,
            # but only if current count comfortably clears the threshold.
            effective_base = max(base, 1)
            ratio = r.n / effective_base
            if ratio < ratio_threshold:
                continue
            sev = _spike_severity(ratio)
            out.append({
                "severity": sev,
                "issue_type": "control_spike",
                "agent_id": r.agent_id,
                "title": f"{r.incident_type} firing {r.n}x on {r.agent_id[:18]}",
                "message": (
                    f"{r.incident_type} fired {r.n} times in last {window_minutes}m "
                    f"({ratio:.1f}x baseline). Something changed."
                ),
                "action_cta": [
                    {"label": "Open monitor", "href": f"/agents/{r.agent_id}/monitor"},
                    {"label": "Pause", "action": "pause_agent", "agent_id": r.agent_id},
                ],
                "signature": f"control_spike:{r.agent_id}:{r.incident_type}",
                "context": {
                    "agent_id": r.agent_id,
                    "incident_type": r.incident_type,
                    "current_count": int(r.n),
                    "baseline_count": int(base),
                    "ratio": round(ratio, 2),
                    "window_minutes": window_minutes,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("control spike detector failed: %s", e)
        return []


def detect_budget_runaway(
    session,
    *,
    now: datetime | None = None,
    ratio_threshold: float = 2.0,
    min_recent_usd: float = 0.10,
) -> list[dict]:
    """Cost burn last 60 min > 2x rolling 24h hourly average.

    Reads cost from trace_spans (authoritative — AuditModel cost_usd is
    architecturally $0 per the v41/v42 join workaround). Only running
    agents are scanned. Requires `min_recent_usd` so $0.001 vs $0.0005
    tooling jitter doesn't cause a 2x ratio alert.
    """
    try:
        from sqlalchemy import func
        from db import AgentModel, TraceSpanModel
        now = now or datetime.utcnow()
        recent_since = now - timedelta(minutes=60)
        baseline_since = now - timedelta(hours=24)

        # Recent burn per agent
        recent = dict(
            session.query(
                TraceSpanModel.agent_id,
                func.coalesce(func.sum(TraceSpanModel.cost_usd), 0.0),
            )
            .filter(TraceSpanModel.started_at >= recent_since)
            .filter(TraceSpanModel.agent_id.isnot(None))
            .filter(TraceSpanModel.agent_id != "")
            .group_by(TraceSpanModel.agent_id)
            .all()
        )
        # 24h baseline per agent
        baseline = dict(
            session.query(
                TraceSpanModel.agent_id,
                func.coalesce(func.sum(TraceSpanModel.cost_usd), 0.0),
            )
            .filter(TraceSpanModel.started_at >= baseline_since)
            .filter(TraceSpanModel.agent_id.isnot(None))
            .filter(TraceSpanModel.agent_id != "")
            .group_by(TraceSpanModel.agent_id)
            .all()
        )

        out: list[dict] = []
        for agent_id, recent_cost in recent.items():
            if recent_cost < min_recent_usd:
                continue
            base_24h = float(baseline.get(agent_id, 0.0))
            base_hourly = base_24h / 24.0 if base_24h else 0.0
            # If no baseline, only alert when recent burn is meaningful.
            effective_base = base_hourly if base_hourly > 0.001 else 0.001
            ratio = float(recent_cost) / effective_base
            if ratio < ratio_threshold:
                continue
            agent = session.get(AgentModel, agent_id)
            if not agent:
                continue
            agent_name = agent.name or agent_id
            sev = _budget_severity(ratio)
            out.append({
                "severity": sev,
                "issue_type": "budget_runaway",
                "agent_id": agent_id,
                "title": f"{agent_name} burning {ratio:.1f}x normal",
                "message": (
                    f"{agent_name} spent ${float(recent_cost):.2f} in last 60m vs "
                    f"${base_hourly:.2f}/h average. Tighten cap or pause."
                ),
                "action_cta": [
                    {"label": "Open cost", "href": "/cost"},
                    {"label": "Pause", "action": "pause_agent", "agent_id": agent_id},
                    {"label": "Kill", "action": "kill_agent", "agent_id": agent_id},
                ],
                "signature": f"budget_runaway:{agent_id}",
                "context": {
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "recent_60m_usd": round(float(recent_cost), 4),
                    "baseline_hourly_usd": round(base_hourly, 4),
                    "ratio": round(ratio, 2),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("budget detector failed: %s", e)
        return []


def detect_undeclared_subagent(
    session,
    *,
    now: datetime | None = None,
    window_minutes: int = 10,
) -> list[dict]:
    """Audit-log tool calls naming another agent that isn't in sub_agents_json.

    Mirrors the substring heuristic used by /api/agents/{id}/sub-agent-coverage
    (app.py:2597). For each non-test agent, look at audit_log.tool_name in
    the last `window_minutes`. If a tool_name contains the name or
    agent_code of a *different* agent in the registry AND none of the
    declared sub_agents.name strings appear in it, flag the call.
    """
    try:
        from db import AgentModel, AuditModel
        now = now or datetime.utcnow()
        since = now - timedelta(minutes=window_minutes)

        agents = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .all()
        )
        if not agents:
            return []

        # Build lookup of every other agent's name + code (lowercase) so we can
        # tell a cross-agent invocation apart from a regular tool call.
        other_idents: dict[str, list[str]] = {}
        for a in agents:
            idents = []
            if a.name:
                idents.append(a.name.lower())
            if a.agent_code:
                idents.append(a.agent_code.lower())
            other_idents[a.id] = [i for i in idents if len(i) >= 4]

        out: list[dict] = []
        for parent in agents:
            declared_names = [
                str(sub.get("name", "")).strip().lower()
                for sub in (parent.sub_agents or [])
                if isinstance(sub, dict) and sub.get("name")
            ]
            declared_names = [n for n in declared_names if len(n) >= 3]

            rows = (
                session.query(AuditModel.tool_name)
                .filter(AuditModel.agent_id == parent.id)
                .filter(AuditModel.created_at >= since)
                .filter(AuditModel.sandbox_run_id.is_(None))
                .filter(AuditModel.tool_name.isnot(None))
                .filter(AuditModel.tool_name != "")
                .distinct()
                .all()
            )
            for (tool_name,) in rows:
                tn = (tool_name or "").lower()
                if not tn:
                    continue
                if any(d in tn for d in declared_names):
                    continue
                # Cross-agent invocation? tool_name contains the name/code
                # of a different registered agent.
                matched_other: str | None = None
                for other_id, idents in other_idents.items():
                    if other_id == parent.id:
                        continue
                    if any(i in tn for i in idents):
                        matched_other = other_id
                        break
                if not matched_other:
                    continue
                out.append({
                    "severity": "HIGH",
                    "issue_type": "undeclared_subagent",
                    "agent_id": parent.id,
                    "title": f"{parent.name} called {tool_name} (undeclared)",
                    "message": (
                        f"{parent.name} invoked '{tool_name}' which looks like "
                        f"another agent ({matched_other}) but isn't in its "
                        f"declared sub-agent list. Could be shadow infra."
                    ),
                    "action_cta": [
                        {"label": "Open monitor", "href": f"/agents/{parent.id}/monitor"},
                        {"label": "Pause", "action": "pause_agent", "agent_id": parent.id},
                    ],
                    "signature": f"undeclared_subagent:{parent.id}:{tool_name}",
                    "context": {
                        "agent_id": parent.id,
                        "agent_name": parent.name,
                        "tool_name": tool_name,
                        "looks_like_agent_id": matched_other,
                        "declared_sub_agents": declared_names,
                    },
                })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("undeclared sub-agent detector failed: %s", e)
        return []


# ── Entry point ──────────────────────────────────────────────────────────

def scan_all(session, *, now: datetime | None = None) -> list[dict]:
    """Run every detector against `session`. Returns a flat list of alerts.

    Detectors fail-quiet so a single broken query never disables the
    others. Order is stable so deduplication keys map cleanly across
    consecutive ticks.
    """
    now = now or datetime.utcnow()
    alerts: list[dict] = []
    alerts.extend(detect_heartbeat_silence(session, now=now))
    alerts.extend(detect_fresh_incidents(session, now=now))
    alerts.extend(detect_control_spike(session, now=now))
    alerts.extend(detect_budget_runaway(session, now=now))
    alerts.extend(detect_undeclared_subagent(session, now=now))
    return alerts


# ── Optional narration helper ────────────────────────────────────────────

def narrate(alert: dict) -> dict:
    """Replace the alert's message with an SLM-narrated version when Groq
    is wired. Falls back to the rule-based message already on the alert.

    Routes through ai_monitor.summarize_event() so the existing cache,
    timeout, and rule-based fallback all carry over.
    """
    try:
        from ai_monitor import summarize_event
        result = summarize_event(alert.get("issue_type", "unknown"), alert.get("context") or {})
        if result.get("message"):
            alert = {**alert, "message": result["message"]}
        if result.get("severity") and not alert.get("_keep_severity"):
            # Detector severity wins — SLM rephrase is text-only.
            pass
    except Exception as e:  # noqa: BLE001
        logger.debug("narrate fallback (%s)", e)
    return alert
