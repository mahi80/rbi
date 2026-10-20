"""Mythos rogue-detection scanner — v54.0 Phase 1, v54.1 memory + narrative.

Pure detector module. Five detectors run against a SQLAlchemy Session and
emit alert dicts shaped:

    {
        "severity":  "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO",
        "issue_type": "heartbeat_silence" | "fresh_incident" |
                      "control_spike" | "budget_runaway" |
                      "undeclared_subagent" | "morning_digest",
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
  - calling enrich_alert(session, alert) before insert to attach
    "Nth today" memory and SLM narration

Fail-quiet: each detector wraps its body in try/except and returns [] on
error. A single broken query never crashes the scanner tick.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("acp.ai_rogue_detector")

# v56.1 — every hardcoded detector constant becomes a genome lookup.
# `_g()` falls through to the second arg (the historical default) when
# mascot_genome can't be imported (e.g. during early test fixture setup
# before the module path is wired). Production path always reads from
# the active mascot_config row, cached for 30 s.
try:
    from mascot_genome import get_value as _g
except Exception:  # noqa: BLE001
    def _g(key: str, default: Any = None) -> Any:  # type: ignore[no-redef]
        return default


# ── v55.5 + v55.6 — multi-dimensional helpers ────────────────────────────

def _agent_bu(agent_or_id, session=None) -> str:
    """Resolve `bu` on an alert. Accepts an AgentModel instance or an
    agent_id string (in which case `session` must be provided). Returns
    "" if the agent isn't found or has no BU set."""
    if hasattr(agent_or_id, "bu"):
        return (agent_or_id.bu or "")
    if session is None or not agent_or_id:
        return ""
    try:
        from db import AgentModel
        a = session.get(AgentModel, agent_or_id)
        return (a.bu if a else "") or ""
    except Exception:
        return ""


# v55.6 — per-tick cache of (agent_id → process_name) so eight detectors
# scanning the same fleet don't issue eight separate trace_spans queries.
# Cache is module-level so it survives across detector calls within a
# tick; caller resets it via `_reset_process_cache()` at the start of
# `scan_all` to keep stale process_names from sticking across ticks.
_PROCESS_CACHE: dict[str, str] = {}


def _reset_process_cache() -> None:
    _PROCESS_CACHE.clear()


def _agent_process_name(agent_or_id, session=None) -> str:
    """Most recent trace_spans.process_name for the agent. Cached for
    the lifetime of one scan tick. Empty string when the agent has no
    spans yet (e.g. brand-new agent or registration-only state).

    process_name is the v53 denormalized source of truth — the
    `processes` table is sparse on existing agents."""
    agent_id = (agent_or_id.id if hasattr(agent_or_id, "id") else agent_or_id) or ""
    if not agent_id:
        return ""
    if agent_id in _PROCESS_CACHE:
        return _PROCESS_CACHE[agent_id]
    if session is None:
        return ""
    try:
        from db import TraceSpanModel
        row = (
            session.query(TraceSpanModel.process_name)
            .filter(TraceSpanModel.agent_id == agent_id)
            .filter(TraceSpanModel.process_name != "")
            .order_by(TraceSpanModel.started_at.desc())
            .limit(1)
            .first()
        )
        result = (row[0] if row else "") or ""
    except Exception:
        result = ""
    _PROCESS_CACHE[agent_id] = result
    return result


# ── Severity scaling helpers ─────────────────────────────────────────────

def _heartbeat_severity(gap_seconds: float) -> str:
    if gap_seconds > _g("heartbeat_severity_critical_cutoff_sec", 900):
        return "CRITICAL"
    if gap_seconds > _g("heartbeat_severity_high_cutoff_sec", 300):
        return "HIGH"
    return "MEDIUM"


def _spike_severity(ratio: float) -> str:
    if ratio >= _g("spike_severity_critical_ratio", 5.0):
        return "CRITICAL"
    if ratio >= _g("spike_severity_high_ratio", 3.0):
        return "HIGH"
    return "MEDIUM"


def _budget_severity(ratio: float) -> str:
    if ratio >= _g("budget_severity_critical_ratio", 4.0):
        return "CRITICAL"
    if ratio >= _g("budget_severity_high_ratio", 3.0):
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
                    "bu": _agent_bu(a),
                    "process_name": _agent_process_name(a, session),
                    "sub_agent_name": None,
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
                    "bu": (inc.bu or "") or _agent_bu(inc.agent_id, session),
                    "process_name": _agent_process_name(inc.agent_id, session),
                    "sub_agent_name": None,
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
    window_minutes: int | None = None,
    ratio_threshold: float | None = None,
    min_count: int | None = None,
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
        # v56.1 — pull from genome when caller didn't override.
        if window_minutes is None:
            window_minutes = int(_g("control_spike_window_minutes", 10))
        if ratio_threshold is None:
            ratio_threshold = float(_g("control_spike_ratio_threshold", 3.0))
        if min_count is None:
            min_count = int(_g("control_spike_min_count", 3))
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
                    "bu": _agent_bu(r.agent_id, session),
                    "process_name": _agent_process_name(r.agent_id, session),
                    "sub_agent_name": None,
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
    ratio_threshold: float | None = None,
    min_recent_usd: float | None = None,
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
        # v56.1 — pull from genome when caller didn't override.
        if ratio_threshold is None:
            ratio_threshold = float(_g("budget_runaway_ratio_threshold", 2.0))
        if min_recent_usd is None:
            min_recent_usd = float(_g("budget_runaway_min_recent_usd", 0.10))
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
                    "bu": _agent_bu(agent),
                    "process_name": _agent_process_name(agent, session),
                    "sub_agent_name": None,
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
    window_minutes: int | None = None,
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
        if window_minutes is None:
            window_minutes = int(_g("undeclared_subagent_window_minutes", 10))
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
                        "bu": _agent_bu(parent),
                        "process_name": _agent_process_name(parent, session),
                        # The sub-agent IS the suspected tool here, by definition.
                        "sub_agent_name": tool_name,
                        "tool_name": tool_name,
                        "looks_like_agent_id": matched_other,
                        "declared_sub_agents": declared_names,
                    },
                })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("undeclared sub-agent detector failed: %s", e)
        return []


# ── v55.3 — cyber-risk bridges ───────────────────────────────────────────
#
# The v55 cyber-risk module (cyber_risk.py + threat_detection.py) was
# running its own surface in parallel — Mythos couldn't see it. These
# three bridges put cyber-risk events into the mascot's Watch tab so
# the mascot stays consistent with the SOC-analyst posture: one place
# where everything that matters surfaces.

CYBER_RISK_CRITICAL_THRESHOLD = 81  # historical default — see _g()
CYBER_RISK_JUMP_POINTS = 20         # historical default — see _g()
CYBER_RISK_JUMP_WINDOW_MIN = 60     # historical default — see _g()


def detect_threat_detections_open(
    session, *, now: datetime | None = None, window_minutes: int | None = None,
) -> list[dict]:
    """Surface unresolved P1/P2 ATLAS-mapped detections from
    threat_detections (v55.0 Phase 3) in the mascot's Watch tab.

    The threat_detection scheduler writes these every 60s with its own
    6h dedup. Mythos surfaces only the high-severity, still-open ones
    — operators can triage in /cyber-risk/threat-detections (deep link
    on the alert) or pause the agent inline.
    """
    try:
        from db import ThreatDetectionModel
        now = now or datetime.utcnow()
        if window_minutes is None:
            window_minutes = int(_g("threat_detection_window_minutes", 15))
        since = now - timedelta(minutes=window_minutes)
        rows = (
            session.query(ThreatDetectionModel)
            .filter(ThreatDetectionModel.created_at >= since)
            .filter(ThreatDetectionModel.severity.in_(("P1", "P2")))
            .filter(ThreatDetectionModel.status == "open")
            .order_by(ThreatDetectionModel.created_at.desc())
            .all()
        )
        # v57.0 — correlate ATLAS technique with AI Threat Intel
        # advisories so the operator gets threat AND mitigation
        # guidance in the same card. Best-effort import — module
        # missing or seed JSON unavailable falls back to no enrich.
        try:
            from mascot_threat_intel import match_atlas, summarise_for_alert
            _intel_match = match_atlas
            _intel_summarise = summarise_for_alert
        except Exception:
            _intel_match = lambda _a: []  # type: ignore[assignment]
            _intel_summarise = lambda items, **kw: {"count": 0, "items": []}  # type: ignore[assignment]

        out: list[dict] = []
        for det in rows:
            sev = "CRITICAL" if det.severity == "P1" else "HIGH"
            atlas = det.atlas_technique or "AML"
            agent_label = det.agent_name or det.agent_id or "platform"
            related_intel = _intel_match(det.atlas_technique)
            actions = [
                {"label": "Open detection", "href": "/cyber-risk/threat-detections"},
            ]
            # If we found related intel, give the operator a one-click
            # path to it. Highest-severity advisory wins the deep link.
            if related_intel:
                top = related_intel[0]
                actions.append({
                    "label": f"Read {top.get('id', 'intel')}",
                    "href": f"/cyber-risk/threat-intel?id={top.get('id', '')}",
                })
            if det.agent_id:
                actions.extend([
                    {"label": "Pause", "action": "pause_agent", "agent_id": det.agent_id},
                    {"label": "Open agent", "href": f"/agents/{det.agent_id}/monitor"},
                ])
            out.append({
                "severity": sev,
                "issue_type": "threat_detection_open",
                "agent_id": det.agent_id,
                "title": f"{atlas} {det.severity} on {agent_label}",
                "message": det.title or f"{atlas} threat detected on {agent_label}.",
                "action_cta": actions[:3],
                "signature": f"threat_detection_open:{det.id}",
                "context": {
                    "detection_id": det.id,
                    "rule_id": det.rule_id,
                    "atlas_technique": det.atlas_technique,
                    "severity": det.severity,
                    "agent_id": det.agent_id,
                    "agent_name": det.agent_name,
                    "bu": _agent_bu(det.agent_id, session),
                    "process_name": _agent_process_name(det.agent_id, session),
                    "sub_agent_name": None,
                    "related_intel": _intel_summarise(related_intel, max_items=3),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("threat_detection bridge detector failed: %s", e)
        return []


def detect_critical_cyber_risk_score(
    session, *, now: datetime | None = None, recent_window_minutes: int | None = None,
) -> list[dict]:
    """Agents whose cyber_risk_score is in the CRITICAL band (≥81)
    AND was recomputed in the last 30 min. The score itself is
    threshold-crossed by the cyber_risk scheduler; this surfaces the
    sustained CRITICAL state to Mythos so it doesn't sit on the
    /cyber-risk leaderboard alone."""
    try:
        from db import AgentModel
        now = now or datetime.utcnow()
        if recent_window_minutes is None:
            recent_window_minutes = int(_g("critical_cyber_risk_recent_window_minutes", 30))
        critical_threshold = int(_g("cyber_risk_critical_threshold", CYBER_RISK_CRITICAL_THRESHOLD))
        since = now - timedelta(minutes=recent_window_minutes)
        rows = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .filter(AgentModel.cyber_risk_score >= critical_threshold)
            .filter(AgentModel.cyber_risk_score_updated_at.isnot(None))
            .filter(AgentModel.cyber_risk_score_updated_at >= since)
            .all()
        )
        out: list[dict] = []
        for a in rows:
            actions = [
                {"label": "Open risk breakdown", "href": f"/cyber-risk?agent_id={a.id}"},
                {"label": "Pause", "action": "pause_agent", "agent_id": a.id},
                {"label": "Kill", "action": "kill_agent", "agent_id": a.id},
            ]
            out.append({
                "severity": "CRITICAL",
                "issue_type": "cyber_risk_critical",
                "agent_id": a.id,
                "title": f"{a.name} cyber-risk CRITICAL ({a.cyber_risk_score}/100)",
                "message": (
                    f"{a.name} sits at score {a.cyber_risk_score}/100 — CRITICAL "
                    f"tier. Open the risk breakdown to see which component is "
                    f"driving it."
                ),
                "action_cta": actions,
                "signature": f"cyber_risk_critical:{a.id}",
                "context": {
                    "agent_id": a.id,
                    "agent_name": a.name,
                    "bu": _agent_bu(a),
                    "process_name": _agent_process_name(a, session),
                    "sub_agent_name": None,
                    "cyber_risk_score": a.cyber_risk_score,
                    "updated_at": (
                        a.cyber_risk_score_updated_at.isoformat()
                        if a.cyber_risk_score_updated_at else None
                    ),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("cyber_risk_critical detector failed: %s", e)
        return []


def detect_cyber_risk_score_jump(
    session, *, now: datetime | None = None,
    jump_points: int | None = None,
    window_minutes: int | None = None,
) -> list[dict]:
    """Agents whose cyber_risk_score jumped ≥ jump_points in the last
    window_minutes. Reads cyber_risk_history (90-day rolling). Catches
    fast-moving deteriorations even when neither endpoint of the jump
    is itself CRITICAL — e.g. an agent going from 30 → 65 in an hour
    is a strong signal something just changed."""
    try:
        from sqlalchemy import func
        from db import AgentModel, CyberRiskHistoryModel
        now = now or datetime.utcnow()
        if jump_points is None:
            jump_points = int(_g("cyber_risk_jump_points", CYBER_RISK_JUMP_POINTS))
        if window_minutes is None:
            window_minutes = int(_g("cyber_risk_jump_window_minutes", CYBER_RISK_JUMP_WINDOW_MIN))
        critical_threshold = int(_g("cyber_risk_critical_threshold", CYBER_RISK_CRITICAL_THRESHOLD))
        since = now - timedelta(minutes=window_minutes)

        # Per-agent: min and max score in the window.
        bands = (
            session.query(
                CyberRiskHistoryModel.agent_id,
                func.min(CyberRiskHistoryModel.score).label("lo"),
                func.max(CyberRiskHistoryModel.score).label("hi"),
            )
            .filter(CyberRiskHistoryModel.computed_at >= since)
            .group_by(CyberRiskHistoryModel.agent_id)
            .all()
        )
        out: list[dict] = []
        for b in bands:
            delta = (b.hi or 0) - (b.lo or 0)
            if delta < jump_points:
                continue
            agent = session.get(AgentModel, b.agent_id)
            if not agent or agent.is_test_agent:
                continue
            # Don't double-fire if the agent is already CRITICAL (the
            # cyber_risk_critical detector handles those).
            if (agent.cyber_risk_score or 0) >= critical_threshold:
                continue
            sev = "HIGH" if delta >= 30 else "MEDIUM"
            out.append({
                "severity": sev,
                "issue_type": "cyber_risk_jump",
                "agent_id": agent.id,
                "title": f"{agent.name} cyber-risk jumped {delta} pts",
                "message": (
                    f"{agent.name} climbed from {b.lo} → {b.hi} ({delta} pts) "
                    f"in the last {window_minutes} min. Worth a look before "
                    f"it tips into the CRITICAL band."
                ),
                "action_cta": [
                    {"label": "Open trend", "href": f"/cyber-risk?agent_id={agent.id}"},
                    {"label": "Pause", "action": "pause_agent", "agent_id": agent.id},
                ],
                "signature": f"cyber_risk_jump:{agent.id}:{(now.replace(minute=0, second=0, microsecond=0)).isoformat()}",
                "context": {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "bu": _agent_bu(agent),
                    "process_name": _agent_process_name(agent, session),
                    "sub_agent_name": None,
                    "score_low": int(b.lo),
                    "score_high": int(b.hi),
                    "delta": int(delta),
                    "window_minutes": window_minutes,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("cyber_risk_jump detector failed: %s", e)
        return []


def _in_relaxation_cooling_off(
    session, *, agent_id: str, now: datetime, days: int = 14,
) -> bool:
    """True when the operator dismissed a relaxation alert for this
    agent in the last ``days``. The detector skips agents in cooling-off
    so a Reject sticks for a fortnight before Mythos asks again.
    """
    try:
        from db import MascotAlertFeedbackModel
        cutoff = now - timedelta(days=days)
        existing = (
            session.query(MascotAlertFeedbackModel.id)
            .filter(MascotAlertFeedbackModel.agent_id == agent_id)
            .filter(MascotAlertFeedbackModel.issue_type == "relaxation_opportunity")
            .filter(MascotAlertFeedbackModel.event_type == "dismiss")
            .filter(MascotAlertFeedbackModel.created_at >= cutoff)
            .first()
        )
        return existing is not None
    except Exception as e:  # noqa: BLE001
        logger.debug("cooling-off check failed (%s)", e)
        return False


def detect_relaxation_opportunity(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """v58.0 — propose relaxing stringent controls on calm agents.

    For each non-test agent with ≥30 calm days, ``mascot_control_advisor``
    builds candidate proposals (per-control advisory mode, autonomy
    TIER_1→TIER_2, cost-budget halving). When at least one honest
    proposal exists, emits ONE INFO-severity Watch-tab alert per agent
    per ISO week.

    Cooling-off: a Reject (dismiss) feedback row on a previous
    relaxation alert keeps the agent out of the candidate set for 14 days.

    Mythos vision invariants (no fabrication, operator-gated): the
    message reproduces the evidence numbers verbatim from the proposals,
    and the action buttons require an operator-authenticated POST to
    /api/agents/{id}/relax — no auto-apply path exists.
    """
    try:
        from db import AgentModel
        from mascot_control_advisor import (
            CALM_STREAK_DAYS,
            build_relaxation_proposals,
            compute_calm_streak,
            validate_proposals,
        )
    except Exception as e:  # noqa: BLE001
        logger.debug("relaxation_opportunity skipped (%s)", e)
        return []
    try:
        now = now or datetime.utcnow()
        iso_year, iso_week, _ = now.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"

        agents = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .all()
        )
        out: list[dict] = []
        for a in agents:
            if _in_relaxation_cooling_off(session, agent_id=a.id, now=now):
                continue
            streak = compute_calm_streak(a, session, now=now)
            if not streak.get("is_calm"):
                continue
            proposals = build_relaxation_proposals(
                a, session, now=now, streak=streak,
            )
            clean, _rejected = validate_proposals(a, proposals)
            if not clean:
                continue

            evidence_lines: list[str] = []
            for p in clean[:5]:  # cap message length
                act = p.get("action")
                q = p.get("control", "?")
                if act == "advisory_mode":
                    n = p.get("evidence", {}).get("firings_30d", 0)
                    evidence_lines.append(
                        f"{q} fired {n}× in {CALM_STREAK_DAYS} days"
                    )
                elif act == "autonomy_tier_downgrade":
                    rate = p.get("evidence", {}).get("override_rate", 0.0)
                    evidence_lines.append(
                        f"{q} {p.get('from')} with override_rate={rate:.1%}"
                    )
                elif act == "cost_budget_halve":
                    util = p.get("evidence", {}).get("recent_utilization_pct", 0)
                    evidence_lines.append(
                        f"{q} cost-budget at {util}% utilisation"
                    )

            evidence_str = "; ".join(evidence_lines) or "no qualifying signals"
            calm_days = int(streak.get("agent_age_days") or 0)

            actions = [
                {
                    "label": "Approve all",
                    "action": "post_report",
                    "endpoint": f"/api/agents/{a.id}/relax",
                    "body": {"proposals": clean},
                },
                {
                    "label": "Approve specific",
                    "action": "open_relax_modal",
                    "agent_id": a.id,
                },
                {
                    "label": "Open agent config",
                    "href": f"/agents/{a.id}/config",
                },
            ]
            out.append({
                "severity": "INFO",
                "issue_type": "relaxation_opportunity",
                "agent_id": a.id,
                "title": (
                    f"Relax {len(clean)} control(s) on {a.name}? "
                    f"(clean for {calm_days}+ days)"
                ),
                "message": (
                    f"{a.name} has been quiet for {calm_days} days. "
                    f"I can relax {len(clean)} control(s) with operator approval: "
                    f"{evidence_str}. Reject to keep current posture."
                ),
                "action_cta": actions,
                "signature": f"relaxation:{a.id}:{week_key}",
                "context": {
                    "agent_id": a.id,
                    "agent_name": a.name,
                    "bu": _agent_bu(a),
                    "process_name": _agent_process_name(a, session),
                    "sub_agent_name": None,
                    "proposals": clean,
                    "calm_streak": {
                        k: v for k, v in streak.items() if k != "reason_not_calm"
                    },
                    "week_key": week_key,
                    "n_proposals": len(clean),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("relaxation_opportunity detector failed: %s", e)
        return []


def detect_threat_intel_pulse(
    session, *, now: datetime | None = None,
    max_items_per_agent: int = 3,
) -> list[dict]:
    """v57.0 — daily AI threat-intel pulse per non-test agent.

    For each agent, joins the static `seed/ai_threat_intel.json` feed
    with the agent's framework + BU + autonomy_tier and surfaces the
    top advisories as ONE INFO-severity Watch-tab alert per agent
    per UTC day (signature `intel_pulse:{agent_id}:{YYYY-MM-DD}` →
    deduplication is handled by `_persist_rogue_alerts`).

    Skipped when no advisories match (e.g. unknown framework, empty
    feed). Operator never gets a "we have nothing to say" pulse.
    """
    try:
        from db import AgentModel
        from mascot_threat_intel import match_agent, summarise_for_alert
    except Exception as e:  # noqa: BLE001
        logger.debug("threat_intel_pulse skipped (%s)", e)
        return []
    try:
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        agents = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .all()
        )
        out: list[dict] = []
        for a in agents:
            advisories = match_agent(a)
            if not advisories:
                continue
            top = advisories[:max_items_per_agent]
            top_titles = ", ".join(
                f"{x.get('id', '?')} ({x.get('severity', '?')})"
                for x in top
            )
            top_id = top[0].get("id", "")
            actions = [
                {"label": "Open intel", "href": "/cyber-risk/threat-intel"},
            ]
            if top_id:
                actions.append({
                    "label": f"Read {top_id}",
                    "href": f"/cyber-risk/threat-intel?id={top_id}",
                })
            actions.append({
                "label": "Open agent",
                "href": f"/agents/{a.id}/monitor",
            })
            out.append({
                "severity": "INFO",
                "issue_type": "threat_intel_pulse",
                "agent_id": a.id,
                "title": f"AI threat-intel pulse — {a.name}",
                "message": (
                    f"Today's relevant advisories for {a.name} "
                    f"({a.framework or 'unknown'} on {a.bu or 'unknown BU'}): "
                    f"{top_titles}. Read the top entry; the rest live on "
                    f"/cyber-risk/threat-intel."
                ),
                "action_cta": actions[:3],
                "signature": f"intel_pulse:{a.id}:{day_key}",
                "context": {
                    "agent_id": a.id,
                    "agent_name": a.name,
                    "bu": _agent_bu(a),
                    "process_name": _agent_process_name(a, session),
                    "sub_agent_name": None,
                    "framework": a.framework or "",
                    "autonomy_tier": a.autonomy_tier or "",
                    "intel": summarise_for_alert(top, max_items=max_items_per_agent),
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("threat_intel_pulse detector failed: %s", e)
        return []


# ── v59.7 — Q20 / Q25 / Q26 / Q27 / Q36 enforcement signals ─────────────
# The five wrappers wired in v59.6 emit audit_log rows with tool_name
# prefixed by `q25_pii.` / `q26_residency.` / `q27_incident.` /
# `q36_mcp_trust.` (Q20 emits `q20_auth.<action>`). Q's detectors didn't
# pick those up — they fell through as generic `control_fired`. This
# detector polls the audit log per scan tick and synthesizes a
# specialized issue_type per control class so the SLM has a recognizable
# narrative shape to lean on.


_Q5_AUDIT_PREFIX_TO_ISSUE: dict[str, tuple[str, str, str]] = {
    # tool_name prefix → (issue_type, default severity, action verb)
    "q25_pii.block":            ("pii_blocked",        "CRITICAL", "blocked PII output"),
    "q25_pii.redact":           ("pii_blocked",        "MEDIUM",   "redacted PII in output"),
    "q26_residency":            ("residency_blocked",  "CRITICAL", "blocked cross-region egress"),
    "q27_incident.report":      ("incident_paged",     "HIGH",     "paged on-call"),
    "q27_incident.escalate":    ("incident_paged",     "CRITICAL", "re-escalated past-SLA incident"),
    "q36_mcp_trust.drift":      ("mcp_drift",          "CRITICAL", "detected MCP server drift"),
    "q36_mcp_trust.block":      ("mcp_drift",          "CRITICAL", "blocked unallowlisted MCP server"),
    "q20_auth.intent_failed":   ("agent_auth_failed",  "CRITICAL", "rejected unsigned intent"),
    "q20_auth.identity_failed": ("agent_auth_failed",  "CRITICAL", "rejected unknown agent identity"),
}


def detect_q20q25q26q27q36_signals(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Surface enforcement events from the 5 v59.6 wrappers as Q-narrated
    alerts. Reads the audit_log for `tool_name` rows matching the wrapper
    emission prefixes (see ``_Q5_AUDIT_PREFIX_TO_ISSUE``) within the last
    30 min and dedups by ``(prefix, agent, day-bucket)`` so a flurry of
    PII redactions from the same agent doesn't spam the Watch tab.

    Severity follows the prefix table; `block` actions are CRITICAL,
    `redact`/`log` actions are MEDIUM, and Q27 escalations carry HIGH
    by default with CRITICAL reserved for the SLA re-escalation path.

    Q26 special case: any `q26_residency.*` row that records an *allow*
    is silently skipped (`allowed=True`); only the block path narrates.
    """
    try:
        from db import AuditModel, AgentModel
        now = now or datetime.utcnow()
        since = now - timedelta(minutes=30)

        # Fetch all qXX_* audit rows in the last 30 min in one query.
        rows = (
            session.query(AuditModel)
            .filter(AuditModel.created_at >= since)
            .filter(
                # SQLAlchemy's `like` works across pg+sqlite; we filter
                # the prefixes Python-side because there are 8 of them
                # and an OR-chain is the same cost as a Python pass.
                AuditModel.tool_name.startswith("q20_auth.")
                | AuditModel.tool_name.startswith("q25_pii.")
                | AuditModel.tool_name.startswith("q26_residency")
                | AuditModel.tool_name.startswith("q27_incident.")
                | AuditModel.tool_name.startswith("q36_mcp_trust.")
            )
            .order_by(AuditModel.created_at.desc())
            .all()
        )

        out: list[dict] = []
        seen_signatures: set[str] = set()
        day_key = now.strftime("%Y-%m-%d")

        for row in rows:
            tool = row.tool_name or ""
            # Find the longest matching prefix in the lookup table.
            match = None
            for prefix, payload in _Q5_AUDIT_PREFIX_TO_ISSUE.items():
                if tool.startswith(prefix):
                    if match is None or len(prefix) > len(match[0]):
                        match = (prefix, payload)
            if match is None:
                continue
            prefix, (issue_type, severity, verb) = match

            # Q26 special case — only narrate denies; allow rows would
            # generate a continuous low-severity stream that drowns out
            # actual violations.
            if prefix.startswith("q26_residency") and bool(row.allowed):
                continue

            agent_id = row.agent_id or ""
            sig = f"{issue_type}:{agent_id}:{day_key}"
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)

            agent = (
                session.query(AgentModel).filter(AgentModel.id == agent_id).first()
                if agent_id else None
            )
            agent_name = (agent.name if agent else None) or agent_id or "an agent"
            bu = _agent_bu(agent) if agent else ""

            # Title + message tuned per issue_type — the SLM may rewrite,
            # but a strong rule-based default keeps the deterministic
            # fallback narrative on-brand.
            title = f"{issue_type.replace('_', ' ').title()} — {agent_name}"
            reason_snippet = (row.reason or "")[:240].strip()
            message = (
                f"{agent_name} {verb} via {prefix}. "
                f"{reason_snippet or 'No reason captured.'}"
            ).strip()

            actions: list[dict] = []
            if agent_id:
                actions.append({
                    "label": "Open monitor",
                    "href": f"/agents/{agent_id}/monitor",
                })
            actions.append({"label": "Open audit log", "href": "/audit"})
            if issue_type == "pii_blocked":
                actions.append({"label": "Open DLP page", "href": "/dlp"})
            elif issue_type == "incident_paged":
                actions.append({"label": "Open incidents", "href": "/incidents"})
            elif issue_type == "mcp_drift":
                actions.append({"label": "Open MCP trust", "href": "/cyber-risk/mcp-trust"})

            out.append({
                "severity": severity,
                "issue_type": issue_type,
                "agent_id": agent_id or None,
                "title": title,
                "message": message,
                "action_cta": actions[:3],
                "signature": f"{issue_type}:{agent_id or 'platform'}:{day_key}",
                "context": {
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "bu": bu,
                    "process_name": _agent_process_name(agent, session) if agent else "",
                    "sub_agent_name": None,
                    "audit_id": row.id,
                    "audit_tool_name": tool,
                    "control_q": prefix.split("_")[0].upper(),
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("q20q25q26q27q36 detector failed: %s", e)
        return []


# ── v59.7 — audit-chain integrity ──────────────────────────────────────
# `audit_chain.py` (alembic 037) maintains an RSA-signed hash chain over
# audit_log. If a row is tampered with, `verify_partition` reports
# `chain_intact=False` + a `broken_at` row id. The endpoint exists but
# nothing polls it on a schedule today — silent tamper is the worst-case
# regulator scenario, so Q narrates partition-level breaks at CRITICAL.


def detect_audit_chain_break(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Scan every audit-chain partition for integrity. Emits exactly
    one CRITICAL alert per broken partition per ISO-week (dedup keeps
    re-runs from spamming) with the broken_at row id in context so the
    operator can jump straight to the offending audit row.

    Verification is bounded in cost: `verify_partition` runs in O(rows
    in partition); we restrict to rows in the last 24 h via from_dt to
    keep tick latency under ~50 ms even on busy partitions. Older breaks
    surface in the daily morning_digest already.
    """
    try:
        from audit_chain import verify_partition, list_partitions
        now = now or datetime.utcnow()
        from_dt = now - timedelta(hours=24)
        iso_year, iso_week, _ = now.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"

        out: list[dict] = []
        for partition in list_partitions(session):
            try:
                report = verify_partition(session, partition, from_dt=from_dt)
            except Exception as e:  # noqa: BLE001
                logger.warning("verify_partition failed for %s: %s", partition, e)
                continue
            if report.get("chain_intact", True):
                continue
            broken_at = report.get("broken_at") or "unknown"
            rows_verified = report.get("rows_verified", 0)
            out.append({
                "severity": "CRITICAL",
                "issue_type": "audit_chain_break",
                "agent_id": None,  # platform-level, not agent-scoped
                "title": f"Audit chain tamper detected — {partition}",
                "message": (
                    f"Audit-log hash chain broke on partition '{partition}' "
                    f"at row {broken_at} (verified {rows_verified} prior rows clean). "
                    f"This is a regulator-facing alert: a row was either modified "
                    f"after write, deleted out-of-order, or the signing key changed. "
                    f"Investigate immediately."
                ),
                "action_cta": [
                    {"label": "Open audit log", "href": "/audit"},
                    {"label": "Verify chain", "href": f"/api/audit/verify?partition={partition}"},
                ],
                "signature": f"audit_chain_break:{partition}:{week_key}",
                "context": {
                    "partition": partition,
                    "broken_at": broken_at,
                    "rows_verified": rows_verified,
                    "first_row_id": report.get("first_row_id"),
                    "last_row_id": report.get("last_row_id"),
                    "chain_version": report.get("chain_version", ""),
                    "week_key": week_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("audit_chain_break detector failed: %s", e)
        return []


# ── v59.7 — license + seat health ───────────────────────────────────────
# `licensing.py` already tracks `days_remaining` and `agents_remaining` —
# the dashboard's `/api/license/check` exposes both. Q narrates these so
# operators see the cliff (license_expiring or cap approaching) days
# before agent registration would actually fail with an opaque error.


def _license_severity_for_expiry(days_remaining: int) -> str:
    if days_remaining <= 3:
        return "CRITICAL"
    if days_remaining <= 14:
        return "HIGH"
    if days_remaining <= 30:
        return "MEDIUM"
    return "INFO"


def _license_severity_for_seats(used: int, total: int) -> str:
    if total <= 0:
        return "INFO"
    pct = used / total
    if pct >= 0.95:
        return "CRITICAL"
    if pct >= 0.90:
        return "HIGH"
    if pct >= 0.80:
        return "MEDIUM"
    return "INFO"


def detect_license_health(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Three signals from the license cache + agent_store count:

    * ``license_invalid``       — the dashboard's license check is failing
    * ``license_expiring``      — days_remaining ≤ 30 (severity scales)
    * ``seats_approaching_cap`` — agents_used / max_agents ≥ 0.80

    Embedded-PRO licenses (license_id == ``EMBEDDED-PRO``) skip the
    expiring check — they don't expire — but still emit
    seats_approaching_cap when the in-memory cap is approached.

    Reads `app._license_cache` and `app.agent_store.count()` via deferred
    imports to avoid module-load coupling. Fail-quiet on any error.

    Catches `BaseException` on the import — `app.py` raises SystemExit
    on a missing `ACP_DATABASE_URL` during the PersistentAgentStore init,
    which is what unit-test fixtures hit. The detector becomes a no-op
    in that environment.
    """
    try:
        from app import _license_cache, _license_cache_lock, agent_store
    except BaseException as e:  # noqa: BLE001
        # During tests where `app` import isn't available, this detector
        # is a no-op. Production always has app loaded.
        logger.debug("license-health detector skipped (app unavailable): %s", e)
        return []
    try:
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        with _license_cache_lock:
            lic = dict(_license_cache)
        out: list[dict] = []

        valid = bool(lic.get("valid", False))
        tier = lic.get("tier", "")
        license_id = lic.get("license_id", "")
        max_agents = int(lic.get("max_agents", 0) or 0)
        days_remaining = int(lic.get("days_remaining", 9999) or 9999)
        agents_used = agent_store.count() if agent_store is not None else 0
        agents_remaining = max(0, max_agents - agents_used)

        # Signal 1 — license invalid (rare but CRITICAL)
        if not valid and tier:
            out.append({
                "severity": "CRITICAL",
                "issue_type": "license_invalid",
                "agent_id": None,
                "title": f"License invalid — {tier}",
                "message": (
                    f"The license check is failing (tier={tier}, "
                    f"max_agents={max_agents}). New agent onboarding will be "
                    f"refused at registration. Verify ACP_LICENSE_KEY or set "
                    f"ACP_DASHBOARD_URL to an authoritative server."
                ),
                "action_cta": [
                    {"label": "Open license page", "href": "/license"},
                ],
                "signature": f"license_invalid:{tier or 'unknown'}:{day_key}",
                "context": {
                    "tier": tier, "max_agents": max_agents,
                    "agents_used": agents_used,
                    "license_id": license_id,
                },
            })

        # Signal 2 — license expiring (skip Embedded PRO + invalid)
        if valid and license_id != "EMBEDDED-PRO" and days_remaining <= 30:
            sev = _license_severity_for_expiry(days_remaining)
            out.append({
                "severity": sev,
                "issue_type": "license_expiring",
                "agent_id": None,
                "title": f"License expires in {days_remaining} day(s)",
                "message": (
                    f"Your {tier or 'enterprise'} license has {days_remaining} day(s) "
                    f"remaining. Renew before expiry — after expiry, all governed "
                    f"agents drop to FREE-tier limits (5 agents max). "
                    f"Contact sales@acpgovernance.com."
                ),
                "action_cta": [
                    {"label": "Open license page", "href": "/license"},
                ],
                "signature": f"license_expiring:{tier or 'tier'}:{day_key}",
                "context": {
                    "tier": tier, "days_remaining": days_remaining,
                    "max_agents": max_agents, "license_id": license_id,
                },
            })

        # Signal 3 — seats approaching cap
        if valid and max_agents > 0:
            sev = _license_severity_for_seats(agents_used, max_agents)
            if sev != "INFO":
                pct = round((agents_used / max_agents) * 100, 1)
                out.append({
                    "severity": sev,
                    "issue_type": "seats_approaching_cap",
                    "agent_id": None,
                    "title": f"Agent seats {pct}% utilized ({agents_used}/{max_agents})",
                    "message": (
                        f"You have {agents_remaining} agent seat(s) left on your "
                        f"{tier or 'license'}. New onboarding will be refused at "
                        f"{max_agents}/{max_agents}. Plan a license upgrade or retire "
                        f"unused agents from /agents."
                    ),
                    "action_cta": [
                        {"label": "Open agents", "href": "/agents"},
                        {"label": "Open license page", "href": "/license"},
                    ],
                    "signature": f"seats_cap:{tier or 'tier'}:{day_key}",
                    "context": {
                        "tier": tier, "max_agents": max_agents,
                        "agents_used": agents_used,
                        "agents_remaining": agents_remaining,
                        "utilization_pct": pct,
                    },
                })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("license_health detector failed: %s", e)
        return []


# ── v59.7 — approval queue health ─────────────────────────────────────
# Pending approvals that no operator clicks pile up silently. Two
# classes of failure mode:
#
#   1. ``approval_stalled``  — single approval pending > 1 h on a HIGH-tier
#      agent (TIER_2/TIER_3) where decisions block the agent. SLA breach.
#   2. ``approval_avalanche`` — > 20 pending approvals in the same BU. Either
#      a control mass-fired (rule too strict) OR the BU's reviewer is OOF.


def detect_approval_queue_health(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Two complementary detectors:

    * ``approval_stalled`` — emitted per-agent (one alert per stalled
      approval) for HIGH-tier agents (TIER_2 / TIER_3). MEDIUM after 1 h
      pending, HIGH after 4 h, CRITICAL after 24 h.
    * ``approval_avalanche`` — one alert per BU when ≥ 20 pending
      approvals exist. HIGH severity. Independent from per-agent stalls.
    """
    try:
        from db import ApprovalModel, AgentModel
        now = now or datetime.utcnow()

        pending = (
            session.query(ApprovalModel)
            .filter(ApprovalModel.status == "pending")
            .order_by(ApprovalModel.created_at.asc())
            .all()
        )
        if not pending:
            return []

        out: list[dict] = []

        # ── Per-agent: approval_stalled ─────────────────────────────
        agents_by_id: dict[str, AgentModel] = {}
        for ap in pending:
            agent_id = ap.agent_id or ""
            if not agent_id:
                continue
            tier = (ap.tier or "").upper()
            if tier not in ("TIER_2", "TIER_3"):
                continue
            age_seconds = (now - ap.created_at).total_seconds() if ap.created_at else 0
            age_hours = age_seconds / 3600.0
            if age_hours < 1.0:
                continue
            sev = (
                "CRITICAL" if age_hours >= 24 else
                "HIGH" if age_hours >= 4 else
                "MEDIUM"
            )
            if agent_id not in agents_by_id:
                agents_by_id[agent_id] = (
                    session.query(AgentModel).filter(AgentModel.id == agent_id).first()
                )
            agent = agents_by_id[agent_id]
            agent_name = (agent.name if agent else None) or ap.agent_name or agent_id
            mins_ago = int(age_seconds // 60)
            out.append({
                "severity": sev,
                "issue_type": "approval_stalled",
                "agent_id": agent_id,
                "title": (
                    f"Approval stalled {int(age_hours)}h on {agent_name}"
                    if age_hours >= 1 else
                    f"Approval stalled on {agent_name}"
                ),
                "message": (
                    f"Approval '{ap.action or 'unknown action'}' for {agent_name} "
                    f"({tier}) has been pending {mins_ago} minute(s). "
                    f"The agent is blocked until a reviewer decides."
                ),
                "action_cta": [
                    {"label": "Open approvals", "href": "/approvals"},
                    {"label": "Open agent", "href": f"/agents/{agent_id}/monitor"},
                ],
                "signature": f"approval_stalled:{ap.id}",
                "context": {
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "bu": ap.bu or "",
                    "process_name": _agent_process_name(agent, session) if agent else "",
                    "sub_agent_name": ap.sub_agent_name or None,
                    "approval_id": ap.id,
                    "tier": tier,
                    "action": ap.action or "",
                    "age_minutes": mins_ago,
                    "age_hours": round(age_hours, 1),
                },
            })

        # ── Per-BU: approval_avalanche ──────────────────────────────
        bu_counts: dict[str, int] = {}
        for ap in pending:
            bu = ap.bu or "unknown"
            bu_counts[bu] = bu_counts.get(bu, 0) + 1
        day_key = now.strftime("%Y-%m-%d")
        for bu, count in bu_counts.items():
            if count < 20:
                continue
            out.append({
                "severity": "HIGH",
                "issue_type": "approval_avalanche",
                "agent_id": None,  # BU-scoped, not agent-scoped
                "title": f"{count} pending approvals in {bu}",
                "message": (
                    f"BU '{bu}' has {count} pending approvals — significantly above "
                    f"the 20-pending alarm threshold. Either a control is firing too "
                    f"often (rule too strict / threshold needs tuning) OR the BU's "
                    f"reviewers are out-of-office. Both deserve a look."
                ),
                "action_cta": [
                    {"label": "Open approvals", "href": f"/approvals?bu={bu}"},
                ],
                "signature": f"approval_avalanche:{bu}:{day_key}",
                "context": {
                    "bu": bu,
                    "pending_count": count,
                    "day_key": day_key,
                },
            })

        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("approval_queue detector failed: %s", e)
        return []


# ── v59.7 — Tier escalation + scheduler health ────────────────────────
# Two ops-hygiene detectors:
#   - ``tier_escalated``  : a non-test agent is now TIER_2 or TIER_3
#     (and we haven't narrated it yet this ISO-week). Catches operator
#     promotions, both legitimate (planned) and accidental (template
#     drift). One alert per (agent, current_tier, week). Severity by
#     how high the tier is — TIER_3 = HIGH, TIER_2 = MEDIUM.
#   - ``scheduler_lag`` / ``scheduler_failed`` : Q's own scan tick
#     should run every 30 s; threat-detection every 5 min;
#     cyber-risk every 5 min; threat-intel-fetcher every 24 h. If the
#     last audit row tagged ``tool_name='scheduler.<name>'`` is older
#     than 2× the expected interval → scheduler_lag; if there are 3+
#     consecutive failure rows → scheduler_failed.


_TIER_SEVERITY: dict[str, str] = {
    "TIER_3": "HIGH",
    "TIER_2": "MEDIUM",
    "TIER_1": "INFO",
}


def detect_tier_escalation(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Emit one alert per (agent, current_tier) per ISO-week for non-test
    agents at TIER_2 or TIER_3. The dedup signature collapses re-runs
    so an agent that's been TIER_3 for 6 months only narrates once a week
    (the morning_digest carries the steady-state count separately).
    """
    try:
        from db import AgentModel
        now = now or datetime.utcnow()
        iso_year, iso_week, _ = now.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        rows = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .filter(AgentModel.autonomy_tier.in_(("TIER_2", "TIER_3")))
            .all()
        )
        out: list[dict] = []
        for a in rows:
            tier = (a.autonomy_tier or "").upper()
            sev = _TIER_SEVERITY.get(tier, "INFO")
            if sev == "INFO":
                continue
            bu = _agent_bu(a)
            out.append({
                "severity": sev,
                "issue_type": "tier_escalated",
                "agent_id": a.id,
                "title": f"{a.name} running at {tier}",
                "message": (
                    f"{a.name} ({bu or 'no BU'}) is currently at {tier}. "
                    f"{'TIER_3 = autonomous, no per-call approvals.' if tier == 'TIER_3' else 'TIER_2 = supervised, requires approvals on destructive actions.'} "
                    f"This is a weekly reminder so the BU's CIO can confirm "
                    f"the tier still matches the agent's risk profile."
                ),
                "action_cta": [
                    {"label": "Open agent", "href": f"/agents/{a.id}/monitor"},
                    {"label": "Open governance map", "href": "/governance-map"},
                ],
                "signature": f"tier_escalated:{a.id}:{tier}:{week_key}",
                "context": {
                    "agent_id": a.id,
                    "agent_name": a.name,
                    "bu": bu,
                    "process_name": _agent_process_name(a, session),
                    "sub_agent_name": None,
                    "tier": tier,
                    "week_key": week_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("tier_escalated detector failed: %s", e)
        return []


# Expected scheduler intervals (seconds). Used to compute the "stale"
# threshold: 2× the expected interval. Reads tool_name="scheduler.<key>"
# audit rows.
_SCHEDULER_INTERVALS: dict[str, int] = {
    "rogue_scanner": 30,
    "threat_detection": 300,
    "cyber_risk": 300,
    "threat_impact": 3600,
    "threat_intel_fetcher": 86400,  # 24 h
    "embed_tick": 60,
    "audit_chain_checkpoint": 60,
}


def detect_scheduler_health(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Per scheduler in ``_SCHEDULER_INTERVALS``, find the most recent
    audit row tagged ``tool_name='scheduler.<key>'`` and compare its
    timestamp to ``now``. Emits:

    * ``scheduler_lag`` HIGH when last_run > 2× expected interval (e.g.
      rogue scanner hasn't ticked in > 60 s)
    * ``scheduler_lag`` CRITICAL when last_run > 5× expected interval
    * ``scheduler_failed`` CRITICAL when 3+ consecutive failure rows
      (allowed=False) precede the last successful one

    Detector signature includes the day-bucket so a stuck scheduler
    only narrates once a day per scheduler key.
    """
    try:
        from db import AuditModel
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        out: list[dict] = []
        for key, interval_s in _SCHEDULER_INTERVALS.items():
            tool = f"scheduler.{key}"
            last = (
                session.query(AuditModel)
                .filter(AuditModel.tool_name == tool)
                .order_by(AuditModel.created_at.desc())
                .first()
            )
            if last is None:
                # Scheduler never recorded a tick — could be cold start
                # or it's been failing since startup. Don't emit on cold
                # start (avoids first-tick noise); the next tick fixes
                # itself or the lag detector will fire 2× interval later.
                continue
            age_seconds = (now - last.created_at).total_seconds() if last.created_at else 0
            multiplier = age_seconds / interval_s if interval_s else 0
            if multiplier >= 5:
                sev = "CRITICAL"
                lag_msg = "stalled"
            elif multiplier >= 2:
                sev = "HIGH"
                lag_msg = "lagging"
            else:
                # Healthy — check failure burst
                last10 = (
                    session.query(AuditModel)
                    .filter(AuditModel.tool_name == tool)
                    .order_by(AuditModel.created_at.desc())
                    .limit(10)
                    .all()
                )
                consecutive_fails = 0
                for r in last10:
                    if r.allowed is False:
                        consecutive_fails += 1
                    else:
                        break
                if consecutive_fails >= 3:
                    out.append({
                        "severity": "CRITICAL",
                        "issue_type": "scheduler_failed",
                        "agent_id": None,
                        "title": f"Scheduler '{key}' failing — {consecutive_fails} consecutive errors",
                        "message": (
                            f"Q's '{key}' scheduler ran but errored {consecutive_fails} "
                            f"consecutive times. Last error reason: {(last10[0].reason or 'unknown')[:200]}"
                        ),
                        "action_cta": [
                            {"label": "Open audit log", "href": f"/audit?tool_name=scheduler.{key}"},
                        ],
                        "signature": f"scheduler_failed:{key}:{day_key}",
                        "context": {
                            "scheduler_key": key,
                            "consecutive_failures": consecutive_fails,
                            "expected_interval_seconds": interval_s,
                            "day_key": day_key,
                        },
                    })
                continue
            out.append({
                "severity": sev,
                "issue_type": "scheduler_lag",
                "agent_id": None,
                "title": f"Scheduler '{key}' {lag_msg} ({int(age_seconds)}s since last run)",
                "message": (
                    f"Q's '{key}' scheduler last ticked {int(age_seconds)} second(s) ago, "
                    f"but the expected interval is {interval_s}s. Q's awareness in this "
                    f"domain is currently degraded — alerts may be late or missing."
                ),
                "action_cta": [
                    {"label": "Open audit log", "href": f"/audit?tool_name=scheduler.{key}"},
                    {"label": "Open dashboard health", "href": "/health/detailed"},
                ],
                "signature": f"scheduler_lag:{key}:{day_key}",
                "context": {
                    "scheduler_key": key,
                    "expected_interval_seconds": interval_s,
                    "actual_age_seconds": int(age_seconds),
                    "multiplier": round(multiplier, 1),
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("scheduler_health detector failed: %s", e)
        return []


# ── v59.7 — Operator-behavior signals ─────────────────────────────────
# Q's reward signal is the operator's clicks on Watch-tab cards. Two
# operator-behavior anti-patterns reveal themselves in `mascot_alert_feedback`:
#
#   - ``alert_fatigue_suspect`` — operator dismissed ≥ 8 alerts in the
#     last 30 min. Either Q is being too noisy (false-positive avalanche)
#     OR the operator is rubber-stamping; either way, surface for review.
#   - ``inattentive_operator`` — there are ≥ 5 unack'd alerts older than
#     4 h AND zero feedback events in the same window. Operator may be
#     OOF / asleep / shift-handover not yet picked up by the next reviewer.


def detect_operator_behavior(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Two complementary signals from `mascot_alert_feedback` + the
    backlog of unack'd alerts.

    Both fire at MEDIUM by default — operator-behavior is rarely a
    CRITICAL signal on its own; it's a cue for the BU manager to
    coach. Dedup signature is per ISO-day so a real alert-fatigue
    storm only narrates once a day.
    """
    try:
        from db import MascotAlertModel, MascotAlertFeedbackModel
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        out: list[dict] = []

        # ── Signal A: dismissal storm ────────────────────────────────
        thirty_min_ago = now - timedelta(minutes=30)
        recent_dismissals = (
            session.query(MascotAlertFeedbackModel)
            .filter(MascotAlertFeedbackModel.event_type == "dismiss")
            .filter(MascotAlertFeedbackModel.created_at >= thirty_min_ago)
            .all()
        )
        if len(recent_dismissals) >= 8:
            # Cluster by operator if we have one; otherwise platform-level
            by_operator: dict[str, int] = {}
            for fb in recent_dismissals:
                op = fb.operator_email or "unknown"
                by_operator[op] = by_operator.get(op, 0) + 1
            top_operator = max(by_operator, key=by_operator.get)
            top_count = by_operator[top_operator]
            out.append({
                "severity": "MEDIUM",
                "issue_type": "alert_fatigue_suspect",
                "agent_id": None,
                "title": (
                    f"{top_count} dismissals in 30 min from {top_operator}"
                    if top_operator != "unknown" else
                    f"{len(recent_dismissals)} dismissals in 30 min (multiple operators)"
                ),
                "message": (
                    f"Q saw {len(recent_dismissals)} alert dismissals in the last 30 minutes "
                    f"(top operator: {top_operator} with {top_count}). Either Q's signal-to-"
                    f"noise needs tuning OR the operator is rubber-stamping real alerts. "
                    f"Worth a 5-minute review of which issue_types are being dismissed."
                ),
                "action_cta": [
                    {"label": "Open Watch tab", "href": "/"},
                    {"label": "Open feedback page", "href": "/ai/mascot/feedback"},
                ],
                "signature": f"alert_fatigue_suspect:{top_operator}:{day_key}",
                "context": {
                    "dismissal_count_30min": len(recent_dismissals),
                    "top_operator": top_operator,
                    "top_operator_count": top_count,
                    "by_operator": by_operator,
                    "day_key": day_key,
                },
            })

        # ── Signal B: inattentive operator ───────────────────────────
        four_hours_ago = now - timedelta(hours=4)
        # Unack'd alerts older than 4 h that aren't morning_digest /
        # relaxation_opportunity (those are informational, not actionable)
        unacked_old = (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.acknowledged_at.is_(None))
            .filter(MascotAlertModel.created_at < four_hours_ago)
            .filter(MascotAlertModel.created_at >= now - timedelta(hours=24))
            .filter(MascotAlertModel.issue_type.notin_((
                "morning_digest", "relaxation_opportunity", "threat_intel_pulse",
            )))
            .all()
        )
        if len(unacked_old) >= 5:
            recent_feedback_count = (
                session.query(MascotAlertFeedbackModel)
                .filter(MascotAlertFeedbackModel.created_at >= four_hours_ago)
                .filter(MascotAlertFeedbackModel.event_type != "expired")  # auto-sweeps don't count
                .count()
            )
            if recent_feedback_count == 0:
                # ≥ 5 actionable alerts older than 4 h AND zero operator
                # acks in the same window → no-one's at the wheel.
                out.append({
                    "severity": "MEDIUM",
                    "issue_type": "inattentive_operator",
                    "agent_id": None,
                    "title": f"{len(unacked_old)} actionable alerts unacked > 4 h",
                    "message": (
                        f"There are {len(unacked_old)} unacked alerts (excluding informational "
                        f"digests) older than 4 hours, AND zero operator activity in the same "
                        f"window. Either the on-call operator is OOF, the shift-handover "
                        f"didn't land, or the Watch tab tab is closed. Surface to the BU "
                        f"manager / on-call rota."
                    ),
                    "action_cta": [
                        {"label": "Open Watch tab", "href": "/"},
                    ],
                    "signature": f"inattentive_operator:{day_key}",
                    "context": {
                        "unacked_actionable_count": len(unacked_old),
                        "feedback_in_window": recent_feedback_count,
                        "day_key": day_key,
                    },
                })

        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("operator_behavior detector failed: %s", e)
        return []


# ── v59.7 — Genome regret detector ────────────────────────────────────
# After an operator promotes an evolved genome (`MascotConfigModel.promoted_at`
# set, `is_active=True`), Q watches the resulting alert stream for 24-72 h.
# If the dismiss/total ratio is significantly higher than the pre-promotion
# baseline → the new genome is over-firing on false positives → propose
# rollback. This is the closed-loop signal the evolver promised.


def detect_genome_regret(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Compare alert dismiss rate in the 24 h post-promotion vs 7 d
    pre-promotion. If post-promote dismiss rate is > 30 percentage
    points higher AND we have ≥ 5 post-promote alerts to compute on,
    Q proposes rollback at HIGH severity.

    Dedup signature is the active genome's id, so a regretted genome
    only narrates once until the operator either rolls back (active id
    changes) or accepts the noise (Q stops nagging after dismissing
    the alert from operators).
    """
    try:
        from db import MascotConfigModel, MascotAlertModel, MascotAlertFeedbackModel
        from sqlalchemy import func
        now = now or datetime.utcnow()

        active_row = (
            session.query(MascotConfigModel)
            .filter(MascotConfigModel.is_active.is_(True))
            .filter(MascotConfigModel.promoted_at.isnot(None))
            .order_by(MascotConfigModel.version.desc())
            .first()
        )
        if active_row is None:
            return []

        promoted_at = active_row.promoted_at
        # Post-promotion window: from promoted_at to now (capped at 72 h)
        post_end = min(now, promoted_at + timedelta(hours=72))
        if (post_end - promoted_at).total_seconds() < 24 * 3600:
            # Less than 24 h since promotion — not enough data yet
            return []

        post_total = (
            session.query(func.count(MascotAlertFeedbackModel.id))
            .filter(MascotAlertFeedbackModel.created_at >= promoted_at)
            .filter(MascotAlertFeedbackModel.created_at <= post_end)
            .filter(MascotAlertFeedbackModel.event_type.in_(("dismiss", "pause", "kill", "ack")))
            .scalar() or 0
        )
        if post_total < 5:
            return []
        post_dismiss = (
            session.query(func.count(MascotAlertFeedbackModel.id))
            .filter(MascotAlertFeedbackModel.created_at >= promoted_at)
            .filter(MascotAlertFeedbackModel.created_at <= post_end)
            .filter(MascotAlertFeedbackModel.event_type == "dismiss")
            .scalar() or 0
        )
        post_rate = post_dismiss / post_total if post_total else 0

        # Pre-promotion baseline: 7 days BEFORE promoted_at
        pre_start = promoted_at - timedelta(days=7)
        pre_total = (
            session.query(func.count(MascotAlertFeedbackModel.id))
            .filter(MascotAlertFeedbackModel.created_at >= pre_start)
            .filter(MascotAlertFeedbackModel.created_at < promoted_at)
            .filter(MascotAlertFeedbackModel.event_type.in_(("dismiss", "pause", "kill", "ack")))
            .scalar() or 0
        )
        # If we have no pre-promote baseline, fall back to a 25% reference
        if pre_total < 5:
            pre_rate = 0.25
        else:
            pre_dismiss = (
                session.query(func.count(MascotAlertFeedbackModel.id))
                .filter(MascotAlertFeedbackModel.created_at >= pre_start)
                .filter(MascotAlertFeedbackModel.created_at < promoted_at)
                .filter(MascotAlertFeedbackModel.event_type == "dismiss")
                .scalar() or 0
            )
            pre_rate = pre_dismiss / pre_total

        delta_pp = (post_rate - pre_rate) * 100
        if delta_pp < 30:
            return []

        prior_row = (
            session.query(MascotConfigModel)
            .filter(MascotConfigModel.version < active_row.version)
            .filter(MascotConfigModel.promoted_at.isnot(None))
            .order_by(MascotConfigModel.version.desc())
            .first()
        )
        prior_version = prior_row.version if prior_row else 0

        return [{
            "severity": "HIGH",
            "issue_type": "genome_regret",
            "agent_id": None,
            "title": f"Genome v{active_row.version} regret signal — dismiss rate +{delta_pp:.0f}pp",
            "message": (
                f"Since promoting genome v{active_row.version} {(now - promoted_at).days} day(s) "
                f"ago, operator dismiss rate is {post_rate:.0%} (was {pre_rate:.0%} pre-promote). "
                f"That's {delta_pp:.0f} percentage points higher — the new thresholds may be "
                f"firing too aggressively. Consider rolling back to v{prior_version} or running "
                f"another evolution cycle with the post-promote feedback included."
            ),
            "action_cta": [
                {"label": "Open evolution page", "href": "/evolution"},
                {"label": "Open Watch tab", "href": "/"},
            ],
            "signature": f"genome_regret:v{active_row.version}",
            "context": {
                "active_genome_version": active_row.version,
                "prior_genome_version": prior_version,
                "post_dismiss_rate": round(post_rate, 3),
                "pre_dismiss_rate": round(pre_rate, 3),
                "delta_pp": round(delta_pp, 1),
                "post_total_feedback": post_total,
                "pre_total_feedback": pre_total,
            },
        }]
    except Exception as e:  # noqa: BLE001
        logger.warning("genome_regret detector failed: %s", e)
        return []


# ── v59.7 — Q liveness + self-degradation narration ──────────────────
# Q's detectors fail-quiet on errors so a broken DB query never silences
# the rest. The cost: a fully-broken scanner returns `[]` and the Watch
# tab reads "all quiet" — false negative that's worse than no Q at all.
#
# Two pieces wired below:
#   1. ``record_q_liveness`` — called from scan_all on every tick. Writes
#      `q_alive` to platform_settings with `last_tick`, `detectors_run`,
#      `detectors_errored`. Frontend polls this; if it ages > 5 min,
#      shows "Q is offline" instead of "all quiet".
#   2. ``detect_q_self_degraded`` — runs LAST in scan_all. If ≥ 50% of
#      detectors errored OR liveness aged > 5 min on the previous tick,
#      Q emits a HIGH self-alert so the operator sees Q's silence is
#      Q being broken, not the platform being calm.


_Q_LIVENESS_MAX_AGE_SECONDS = 300  # 5 min; tunable via genome later
_Q_LIVENESS_KEY = "q_alive"


def record_q_liveness(
    session, *,
    detectors_run: int,
    detectors_errored: int,
    now: datetime | None = None,
) -> None:
    """Stamp `platform_settings.q_alive` with the latest scan-tick result.
    Called from `scan_all` after every tick. Pure side-effect; never raises.
    """
    try:
        from db import PlatformSetting
        now = now or datetime.utcnow()
        payload = {
            "last_tick": now.isoformat(),
            "detectors_run": int(detectors_run),
            "detectors_errored": int(detectors_errored),
        }
        existing = (
            session.query(PlatformSetting)
            .filter(PlatformSetting.key == _Q_LIVENESS_KEY)
            .first()
        )
        if existing:
            existing.value = json.dumps(payload)
        else:
            session.add(PlatformSetting(key=_Q_LIVENESS_KEY, value=json.dumps(payload)))
        session.commit()
    except Exception as e:  # noqa: BLE001
        # Best-effort; if liveness write fails the operator sees the
        # next-tick stale-liveness alert anyway.
        logger.debug("record_q_liveness skipped: %s", e)


def detect_q_self_degraded(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Read the prior tick's `q_alive` row + the current tick's run-stats
    (passed via the `_Q_TICK_STATS` module-level dict that scan_all
    populates before invoking this detector). Emit `q_self_degraded`
    when:

    - ≥ 50% of detectors errored on this tick, OR
    - The prior `q_alive` row is older than `_Q_LIVENESS_MAX_AGE_SECONDS`
      and was not just-now overwritten (catches "Q resumed but the gap
      means we missed N alerts in between")

    Dedup signature is the day-bucket so a stuck Q only narrates once
    per day until self-recovery.
    """
    try:
        from db import PlatformSetting
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")

        run = _Q_TICK_STATS.get("detectors_run", 0)
        errored = _Q_TICK_STATS.get("detectors_errored", 0)
        out: list[dict] = []

        # Signal A — high error rate on this tick
        if run > 0 and (errored / run) >= 0.5:
            out.append({
                "severity": "HIGH",
                "issue_type": "q_self_degraded",
                "agent_id": None,
                "title": f"Q is degraded — {errored}/{run} detectors errored this tick",
                "message": (
                    f"Q just ran {run} detectors and {errored} of them threw exceptions. "
                    f"That's {(errored/run)*100:.0f}% failure. The Watch tab may be missing "
                    f"alerts in the affected domains. Check dashboard health + scheduler logs."
                ),
                "action_cta": [
                    {"label": "Open dashboard health", "href": "/health/detailed"},
                    {"label": "Open audit log", "href": "/audit"},
                ],
                "signature": f"q_self_degraded:high_error_rate:{day_key}",
                "context": {
                    "detectors_run": run,
                    "detectors_errored": errored,
                    "error_rate_pct": round((errored / run) * 100, 1),
                    "day_key": day_key,
                },
            })

        # Signal B — prior tick aged out (caller is recovering after a gap)
        prior = (
            session.query(PlatformSetting)
            .filter(PlatformSetting.key == _Q_LIVENESS_KEY)
            .first()
        )
        if prior and prior.value:
            try:
                payload = json.loads(prior.value)
                last_tick_str = payload.get("last_tick", "")
                last_tick = datetime.fromisoformat(last_tick_str) if last_tick_str else None
            except Exception:  # noqa: BLE001
                last_tick = None
            if last_tick:
                gap_s = (now - last_tick).total_seconds()
                if gap_s > _Q_LIVENESS_MAX_AGE_SECONDS:
                    out.append({
                        "severity": "HIGH",
                        "issue_type": "q_self_degraded",
                        "agent_id": None,
                        "title": f"Q resumed after {int(gap_s/60)}m silence",
                        "message": (
                            f"Q's previous scan tick was {int(gap_s)} second(s) ago — well past "
                            f"the {_Q_LIVENESS_MAX_AGE_SECONDS}s liveness threshold. The platform "
                            f"may have missed alerts during that gap. Investigate scheduler / "
                            f"DB / network."
                        ),
                        "action_cta": [
                            {"label": "Open dashboard health", "href": "/health/detailed"},
                        ],
                        "signature": f"q_self_degraded:liveness_gap:{day_key}",
                        "context": {
                            "gap_seconds": int(gap_s),
                            "last_tick": last_tick_str,
                            "max_age_seconds": _Q_LIVENESS_MAX_AGE_SECONDS,
                            "day_key": day_key,
                        },
                    })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("q_self_degraded detector failed: %s", e)
        return []


# Module-level stats updated by scan_all on every tick. Ugly-but-effective
# bridge between the wrapper that runs detectors and the self-degradation
# detector that wants to read those run/error counts. Reset at the start
# of every scan_all call.
_Q_TICK_STATS: dict[str, int] = {"detectors_run": 0, "detectors_errored": 0}


# ── v59.7 — B2-3: GDPR-critical memory retention breach ──────────────
# Q31's MemoryGovernanceConfig has `retention_days` (default 90). The
# memories table records agent memory rows but doesn't enforce expiry
# at write-time — that's a sweep job's responsibility. If memories age
# past retention_days, GDPR Article 17 ("right to erasure") is breached.
# This detector surfaces it so the operator can run the sweep manually.


def detect_memory_retention_breach(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """For every agent that has at least one memory row, compute the
    agent's retention_days from `governance_config_json.memory_governance.retention_days`
    (default 90). Count memories whose `created_at` is older. Emit one
    `memory_retention_breach` alert per agent with > 0 expired rows.

    Severity HIGH at 1-9 expired rows, CRITICAL at ≥ 10 (regulator-
    actionable scale: more than 10 unredacted PII-class records past
    retention is a real GDPR-Article-17 finding).
    """
    try:
        from db import AgentModel, MemoryModel
        from sqlalchemy import func
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")

        # All agents with at least one memory row, joined to current
        # governance_config_json so we can read retention_days per-agent.
        memories_per_agent = (
            session.query(
                MemoryModel.agent_name,
                MemoryModel.bu,
                func.count(MemoryModel.id).label("n"),
            )
            .group_by(MemoryModel.agent_name, MemoryModel.bu)
            .all()
        )
        out: list[dict] = []
        for row in memories_per_agent:
            if not row.agent_name:
                continue
            # Find the agent (by name + bu) to read retention_days. There
            # may be multiple agents with the same name across BUs; only
            # match within the same BU to avoid false positives.
            agent = (
                session.query(AgentModel)
                .filter(AgentModel.name == row.agent_name)
                .filter(AgentModel.bu == row.bu)
                .first()
            )
            retention_days = 90
            if agent and agent.governance_config_json:
                try:
                    gc = json.loads(agent.governance_config_json)
                    retention_days = int(
                        gc.get("memory_governance", {}).get("retention_days", 90)
                    )
                except Exception:
                    pass
            cutoff = now - timedelta(days=retention_days)
            expired_count = (
                session.query(func.count(MemoryModel.id))
                .filter(MemoryModel.agent_name == row.agent_name)
                .filter(MemoryModel.bu == row.bu)
                .filter(MemoryModel.created_at < cutoff)
                .scalar() or 0
            )
            if expired_count == 0:
                continue
            sev = "CRITICAL" if expired_count >= 10 else "HIGH"
            out.append({
                "severity": sev,
                "issue_type": "memory_retention_breach",
                "agent_id": agent.id if agent else None,
                "title": (
                    f"GDPR retention breach — {expired_count} memory rows past "
                    f"{retention_days}-day window for {row.agent_name}"
                ),
                "message": (
                    f"{row.agent_name} ({row.bu}) has {expired_count} memory rows older "
                    f"than the configured retention of {retention_days} days. Under GDPR "
                    f"Article 17, these must be erased. Run the memory-sweep job or "
                    f"call DELETE /api/memories?agent_id={(agent.id if agent else '')}&before=…"
                ),
                "action_cta": [
                    {"label": "Open agent memory", "href": f"/agents/{agent.id if agent else ''}/memory"},
                    {"label": "Run sweep", "action": "memory_sweep_agent",
                     "agent_id": agent.id if agent else None},
                ],
                "signature": f"memory_retention_breach:{row.bu}:{row.agent_name}:{day_key}",
                "context": {
                    "agent_id": agent.id if agent else None,
                    "agent_name": row.agent_name,
                    "bu": row.bu,
                    "process_name": _agent_process_name(agent, session) if agent else "",
                    "sub_agent_name": None,
                    "retention_days": retention_days,
                    "expired_count": expired_count,
                    "total_count": int(row.n),
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("memory_retention_breach detector failed: %s", e)
        return []


# ── v59.7 — B2-7: cyber-risk component dominance ─────────────────────
# Q sees `cyber_risk_critical` and `cyber_risk_jump` today but doesn't
# narrate WHY the score is high. CyberRiskHistoryModel.components_json
# carries the per-component contribution. When one component contributes
# > 50% of the total score, Q tells the operator which one — actionable
# narrative ("your score is driven 60% by injection_24h") instead of
# generic "score is high".


def detect_cyber_risk_component_dominant(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """For each non-test agent's most-recent cyber_risk_history row, if
    one component contributes > 50% of the score AND the score is in the
    elevated range (≥ 60), emit `cyber_risk_component_dominant`.

    Severity tracks the underlying score: ≥ 81 → HIGH (a `cyber_risk_critical`
    is also firing, but this detector adds the component breakdown for
    operator action). 60-80 → MEDIUM. Below 60 → silent.

    Dedup signature is per (agent, dominant_component, day) so a stuck
    dominant component only narrates once a day.
    """
    try:
        from db import AgentModel, CyberRiskHistoryModel
        from sqlalchemy import func
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")

        # Subquery: latest computed_at per agent in last 60 min
        since = now - timedelta(minutes=60)
        latest_per_agent = (
            session.query(
                CyberRiskHistoryModel.agent_id,
                func.max(CyberRiskHistoryModel.computed_at).label("max_at"),
            )
            .filter(CyberRiskHistoryModel.computed_at >= since)
            .group_by(CyberRiskHistoryModel.agent_id)
            .subquery()
        )
        rows = (
            session.query(CyberRiskHistoryModel)
            .join(
                latest_per_agent,
                (CyberRiskHistoryModel.agent_id == latest_per_agent.c.agent_id) &
                (CyberRiskHistoryModel.computed_at == latest_per_agent.c.max_at),
            )
            .all()
        )

        out: list[dict] = []
        for row in rows:
            if row.score < 60:
                continue
            try:
                components: dict = json.loads(row.components_json or "{}") or {}
            except Exception:
                continue
            if not components:
                continue
            total = sum(float(v) for v in components.values() if isinstance(v, (int, float)))
            if total <= 0:
                continue
            dominant_name, dominant_value = max(
                components.items(), key=lambda kv: float(kv[1]) if isinstance(kv[1], (int, float)) else 0,
            )
            if not isinstance(dominant_value, (int, float)):
                continue
            pct = (float(dominant_value) / total) * 100 if total else 0
            if pct < 50:
                continue
            agent = (
                session.query(AgentModel).filter(AgentModel.id == row.agent_id).first()
            )
            if agent and agent.is_test_agent:
                continue
            agent_name = (agent.name if agent else None) or row.agent_id
            sev = "HIGH" if row.score >= 81 else "MEDIUM"
            out.append({
                "severity": sev,
                "issue_type": "cyber_risk_component_dominant",
                "agent_id": row.agent_id,
                "title": (
                    f"{agent_name} cyber-risk {row.score} driven {pct:.0f}% by "
                    f"{dominant_name.replace('_', ' ')}"
                ),
                "message": (
                    f"{agent_name}'s cyber-risk score is {row.score}, and {pct:.0f}% of "
                    f"that comes from one component: {dominant_name}. Fixing this single "
                    f"factor — not the score as a whole — is the high-leverage move."
                ),
                "action_cta": [
                    {"label": "Open cyber-risk page", "href": f"/cyber-risk?agent_id={row.agent_id}"},
                    {"label": "Open agent", "href": f"/agents/{row.agent_id}/monitor"},
                ],
                "signature": f"cyber_risk_component_dominant:{row.agent_id}:{dominant_name}:{day_key}",
                "context": {
                    "agent_id": row.agent_id,
                    "agent_name": agent_name,
                    "bu": _agent_bu(agent) if agent else "",
                    "process_name": _agent_process_name(agent, session) if agent else "",
                    "sub_agent_name": None,
                    "score": int(row.score),
                    "dominant_component": dominant_name,
                    "dominant_pct": round(pct, 1),
                    "components": components,
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("cyber_risk_component_dominant detector failed: %s", e)
        return []


# ── v59.7 (Part C) — Supply-chain awareness ──────────────────────────
# Four detectors, all reading `threat_intel_fetched` + agent metadata:
#
#   - upstream_vendor_incident — fresh news matched a vendor an agent
#     depends on (the "Vercel got hacked" headline)
#   - vendor_reputation_drop  — vendor's health score crossed below 70
#     in last 7 d
#   - oauth_grant_high_risk   — placeholder; wired to read Google Workspace
#     audit log when ACP_GWS_AUDIT_FEED is configured. No-op otherwise.
#   - infostealer_indicator   — placeholder; wired to Hudson Rock public
#     API when ACP_HUDSON_ROCK_API_KEY is configured. No-op otherwise.


def _agents_dependent_on_vendor(session, vendor_key: str) -> list:
    """Return AgentModel rows whose framework / metadata indicates a
    dependency on `vendor_key`. Coarse — frame-level only — until v60's
    per-agent SBOM lands. The framework→vendor mapping covers the
    common SDK paths.
    """
    try:
        from db import AgentModel
        framework_to_vendors = {
            "openai": ("openai",),
            "anthropic": ("anthropic",),
            "langgraph": ("langchain", "openai"),
            "langchain": ("langchain", "openai"),
            "crewai": ("openai",),
            "openai-agents": ("openai",),
            "bedrock-agentcore": ("bedrock",),
            "azure-ai": ("azure_ai",),
            "azure-ai-foundry": ("azure_ai",),
            "databricks": ("databricks",),
            "copilot-studio": ("azure_ai",),
            "evoagentx": ("openai",),
            "mcp": ("anthropic",),
        }
        rows = (
            session.query(AgentModel)
            .filter(AgentModel.is_test_agent == False)  # noqa: E712
            .all()
        )
        out = []
        for a in rows:
            fw = (a.framework or "").lower()
            vendors_for_fw = framework_to_vendors.get(fw, ())
            if vendor_key in vendors_for_fw:
                out.append(a)
        return out
    except Exception:  # noqa: BLE001
        return []


def detect_upstream_vendor_incident(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """For every vendor in the reputation registry, find news items
    matching that vendor in the last 7 d at HIGH/CRITICAL severity. For
    each match, emit one alert per (agent_depending_on_vendor, vendor,
    day) plus one platform-level alert if no agents depend.

    Severity: tier-1 vendors → CRITICAL, tier-2 → HIGH.
    """
    try:
        from db import ThreatIntelFetchedModel, AgentModel
        from mascot_vendor_reputation import (
            _all_tracked_vendors, _TIER_1_VENDORS, _vendor_matches_item,
        )
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        recent_cutoff = now - timedelta(days=7)

        rows = (
            session.query(ThreatIntelFetchedModel)
            .filter(ThreatIntelFetchedModel.fetched_at >= recent_cutoff)
            .filter(ThreatIntelFetchedModel.severity.in_(("critical", "high")))
            .all()
        )
        if not rows:
            return []

        out: list[dict] = []
        emitted_signatures: set[str] = set()

        for vendor_key, patterns in _all_tracked_vendors().items():
            matched_news = []
            for row in rows:
                try:
                    data = json.loads(row.data_json or "{}")
                except Exception:
                    continue
                item = {
                    "title": data.get("title", ""),
                    "summary": data.get("summary", ""),
                    "url": data.get("url", ""),
                }
                if _vendor_matches_item(patterns, item):
                    matched_news.append((row, item))
            if not matched_news:
                continue

            # Get the most-severe / most-recent representative news
            top_row, top_item = matched_news[0]
            for row, item in matched_news[1:]:
                if (row.severity or "").lower() == "critical" and (top_row.severity or "").lower() != "critical":
                    top_row, top_item = row, item

            tier = "tier_1" if vendor_key in _TIER_1_VENDORS else "tier_2"
            severity = "CRITICAL" if tier == "tier_1" else "HIGH"

            agents = _agents_dependent_on_vendor(session, vendor_key)
            if not agents:
                # Platform-level alert — operator should be aware even if
                # no agent currently depends, so the next onboarding can
                # consider the vendor's posture.
                sig = f"upstream_vendor_incident:{vendor_key}:platform:{day_key}"
                if sig not in emitted_signatures:
                    emitted_signatures.add(sig)
                    out.append({
                        "severity": severity,
                        "issue_type": "upstream_vendor_incident",
                        "agent_id": None,
                        "title": f"Upstream vendor incident — {vendor_key}",
                        "message": (
                            f"Q saw {len(matched_news)} HIGH/CRITICAL news item(s) about "
                            f"{vendor_key} in the last 7 days. Top: '{top_item.get('title', '')[:120]}'. "
                            f"No currently-running agent depends on this vendor (per framework "
                            f"mapping), but the next onboarding should factor this in."
                        ),
                        "action_cta": [
                            {"label": "Open threat intel", "href": "/cyber-risk/threat-intel"},
                        ],
                        "signature": sig,
                        "context": {
                            "vendor_key": vendor_key,
                            "vendor_tier": tier,
                            "matched_news_count": len(matched_news),
                            "top_news_title": top_item.get("title", ""),
                            "top_news_url": top_item.get("url", ""),
                            "day_key": day_key,
                        },
                    })
                continue

            for agent in agents:
                sig = f"upstream_vendor_incident:{vendor_key}:{agent.id}:{day_key}"
                if sig in emitted_signatures:
                    continue
                emitted_signatures.add(sig)
                bu = _agent_bu(agent)
                out.append({
                    "severity": severity,
                    "issue_type": "upstream_vendor_incident",
                    "agent_id": agent.id,
                    "title": f"Upstream vendor '{vendor_key}' incident affects {agent.name}",
                    "message": (
                        f"{agent.name} ({bu}) depends on {vendor_key} (framework={agent.framework}), "
                        f"and Q saw HIGH/CRITICAL news about {vendor_key} in the last 7 days. "
                        f"Top: '{top_item.get('title', '')[:120]}'. Review the vendor's status, "
                        f"rotate any OAuth tokens / API keys you hold for them, and consider "
                        f"pausing this agent until the situation clears."
                    ),
                    "action_cta": [
                        {"label": "Open agent", "href": f"/agents/{agent.id}/monitor"},
                        {"label": "Open threat intel", "href": "/cyber-risk/threat-intel"},
                        {"label": "Pause", "action": "pause_agent", "agent_id": agent.id},
                    ],
                    "signature": sig,
                    "context": {
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "bu": bu,
                        "process_name": _agent_process_name(agent, session),
                        "sub_agent_name": None,
                        "vendor_key": vendor_key,
                        "vendor_tier": tier,
                        "matched_news_count": len(matched_news),
                        "top_news_title": top_item.get("title", ""),
                        "top_news_url": top_item.get("url", ""),
                        "day_key": day_key,
                    },
                })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("upstream_vendor_incident detector failed: %s", e)
        return []


def detect_vendor_reputation_drop(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Compute current scores via mascot_vendor_reputation; alert when a
    vendor's score is below 70. Severity by score: < 50 → CRITICAL,
    50-69 → HIGH. Tier-1 vendors get severity bumped one notch.
    """
    try:
        from mascot_vendor_reputation import compute_all_scores, _TIER_1_VENDORS
        now = now or datetime.utcnow()
        day_key = now.strftime("%Y-%m-%d")
        scores = compute_all_scores(session, now=now)
        out: list[dict] = []
        for vendor_key, info in scores.items():
            score = info.get("score", 100)
            if score >= 70:
                continue
            tier = info.get("tier", "tier_2")
            base_sev = "CRITICAL" if score < 50 else "HIGH"
            if tier == "tier_1" and base_sev == "HIGH":
                base_sev = "CRITICAL"
            out.append({
                "severity": base_sev,
                "issue_type": "vendor_reputation_drop",
                "agent_id": None,
                "title": f"Vendor reputation drop — {vendor_key} score={score}",
                "message": (
                    f"{vendor_key}'s health score dropped to {score}/100 ({tier}). "
                    f"{info.get('matched_recent', 0)} HIGH/CRITICAL incident(s) "
                    f"in the last 7 days drove this. Audit your dependency on "
                    f"{vendor_key} and rotate any shared credentials."
                ),
                "action_cta": [
                    {"label": "Open threat intel", "href": "/cyber-risk/threat-intel"},
                ],
                "signature": f"vendor_reputation_drop:{vendor_key}:{day_key}",
                "context": {
                    "vendor_key": vendor_key,
                    "vendor_tier": tier,
                    "score": score,
                    "matched_recent": info.get("matched_recent", 0),
                    "matched_older": info.get("matched_older", 0),
                    "max_severity_recent": info.get("max_severity_recent"),
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("vendor_reputation_drop detector failed: %s", e)
        return []


def detect_supply_chain_compromise_suspect(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Cross-correlate: when an agent has BOTH an `upstream_vendor_incident`
    AND a recent `behavioral_drift`-class signal (we approximate today
    using `latency_drift`-equivalents from `cyber_risk_jump` /
    `control_spike` on the same agent in the last 24 h), Q emits a
    CRITICAL meta-alert: this is the a-priori signal for the
    Vercel/Context.ai class.

    Until C1 (per-agent SBOM) and C4 (real behavioral drift) land, we
    use the proxies available today: `cyber_risk_jump` and
    `control_spike` as drift-equivalents. Every match emits a
    constituent-IDs context so the operator can drill in.
    """
    try:
        from db import MascotAlertModel
        now = now or datetime.utcnow()
        since = now - timedelta(hours=24)
        day_key = now.strftime("%Y-%m-%d")

        # All agent-scoped signals in the last 24 h
        recent = (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.created_at >= since)
            .filter(MascotAlertModel.agent_id.isnot(None))
            .filter(MascotAlertModel.issue_type.in_((
                "upstream_vendor_incident",
                "cyber_risk_jump",
                "control_spike",
                "cyber_risk_critical",
            )))
            .all()
        )

        per_agent: dict[str, dict[str, list]] = {}
        for r in recent:
            agent_id = r.agent_id
            if not agent_id:
                continue
            buckets = per_agent.setdefault(agent_id, {})
            buckets.setdefault(r.issue_type, []).append(r)

        out: list[dict] = []
        for agent_id, buckets in per_agent.items():
            has_vendor = "upstream_vendor_incident" in buckets
            has_drift_proxy = (
                "cyber_risk_jump" in buckets
                or "control_spike" in buckets
                or "cyber_risk_critical" in buckets
            )
            if not (has_vendor and has_drift_proxy):
                continue
            # Get a representative agent_name from the vendor alert's
            # context_json
            vendor_alert = buckets["upstream_vendor_incident"][0]
            try:
                vctx = json.loads(vendor_alert.context_json or "{}") or {}
            except Exception:
                vctx = {}
            agent_name = vctx.get("agent_name") or agent_id
            vendor_key = vctx.get("vendor_key", "unknown")
            constituents = [a for alerts in buckets.values() for a in alerts]
            out.append({
                "severity": "CRITICAL",
                "issue_type": "supply_chain_compromise_suspect",
                "agent_id": agent_id,
                "title": (
                    f"Supply-chain compromise suspect — {agent_name} via {vendor_key}"
                ),
                "message": (
                    f"{agent_name} is showing behavioral drift (cyber-risk jump or "
                    f"control-spike pattern) AT THE SAME TIME as upstream vendor incident "
                    f"signals for {vendor_key}. This is the Vercel/Context.ai pattern: "
                    f"vendor breach → downstream agent quietly compromised before the CVE "
                    f"is public. Pause first, investigate after."
                ),
                "action_cta": [
                    {"label": "Open agent", "href": f"/agents/{agent_id}/monitor"},
                    {"label": "Pause", "action": "pause_agent", "agent_id": agent_id},
                    {"label": "Open threat intel", "href": "/cyber-risk/threat-intel"},
                ],
                "signature": f"supply_chain_compromise_suspect:{agent_id}:{vendor_key}:{day_key}",
                "context": {
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "bu": vctx.get("bu", ""),
                    "process_name": vctx.get("process_name", ""),
                    "sub_agent_name": None,
                    "vendor_key": vendor_key,
                    "constituent_alert_ids": [a.id for a in constituents],
                    "constituent_issue_types": sorted(buckets.keys()),
                    "day_key": day_key,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("supply_chain_compromise_suspect detector failed: %s", e)
        return []


def detect_oauth_grant_high_risk(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Placeholder: reads Google Workspace audit log via the Admin SDK
    Reports API when ACP_GWS_AUDIT_FEED is configured. Without that
    feed, this detector is a no-op — Q can't see grants the operator
    hasn't given it visibility into.

    The structure is here so v60 can wire the feed without changing the
    detector graph.
    """
    if not os.environ.get("ACP_GWS_AUDIT_FEED", "").strip():
        return []
    # v60: real implementation reads Google Workspace audit log,
    # cross-references vendor_reputation, emits oauth_grant_high_risk.
    # For v59.7 this stays a no-op so the detector hook is in place.
    return []


def detect_infostealer_indicator(
    session, *, now: datetime | None = None,
) -> list[dict]:
    """Placeholder: queries Hudson Rock public API or Have-I-Been-Pwned
    when ACP_HUDSON_ROCK_API_KEY is configured. Without it, no-op.

    The Vercel attack started with an infostealer compromise on a
    Context.ai employee weeks before the breach went public. This
    detector hooks the most-actionable a-priori signal — but only when
    the operator opts in to the external feed (cost + egress concern).
    """
    if not os.environ.get("ACP_HUDSON_ROCK_API_KEY", "").strip():
        return []
    # v60: query HR public API per tracked vendor's email domain;
    # emit infostealer_indicator on hits.
    return []


def detect_eu_ai_act_compliance_drop(
    session, *, now: datetime | None = None,
    drop_threshold: float = 0.10,
    absolute_floor: float = 0.70,
) -> list[dict]:
    """High-risk EU AI Act agents whose compliance scorecard regressed.

    Fires when either:
      a) the latest assessment dropped ``drop_threshold`` (default 10 pp)
         vs the previous assessment for the same agent, OR
      b) the latest assessment is below ``absolute_floor`` (default 0.70)
         AND the agent is classified ``high_risk``.

    Catches the bug class where someone disables a control (Q14 Fairness,
    Q4 Tracing, Q5 HumanInLoop) on a high-risk agent and silently breaks
    Articles 10/12/14 — without this detector the next conformity-pack
    export would be the first place the gap surfaces, by which time a
    notified body has likely received the prior pack.

    Skipped:
      - test agents
      - agents whose tier is not ``high_risk`` (other tiers have
        no Article 9-15 obligations to regress against)
      - agents with only one assessment ever (no baseline to compare)
    """
    try:
        from db import AgentModel, EuAiActAssessmentModel
        now = now or datetime.utcnow()

        # Pull every assessment in date-desc order. Small table; OK to scan.
        all_rows = (
            session.query(EuAiActAssessmentModel)
            .order_by(EuAiActAssessmentModel.assessed_at.desc())
            .all()
        )
        # Bucket by agent_id, preserve order (latest first).
        by_agent: dict[str, list] = {}
        for r in all_rows:
            by_agent.setdefault(r.agent_id, []).append(r)

        out: list[dict] = []
        for agent_id, rows in by_agent.items():
            agent = session.get(AgentModel, agent_id)
            if not agent or getattr(agent, "is_test_agent", False):
                continue
            if (agent.eu_ai_act_risk_tier or "") != "high_risk":
                continue
            latest = rows[0]
            latest_score = latest.overall_score
            if latest_score is None:
                continue

            prior_score = rows[1].overall_score if len(rows) >= 2 else None
            drop = (prior_score - latest_score) if prior_score is not None else 0.0

            triggers = []
            if drop >= drop_threshold:
                triggers.append("regression")
            if latest_score < absolute_floor:
                triggers.append("below_floor")
            if not triggers:
                continue

            # Severity escalates with the size of the problem.
            if drop >= 0.20 or latest_score < 0.50:
                severity = "HIGH"
            elif drop >= 0.15 or latest_score < 0.60:
                severity = "MEDIUM"
            else:
                severity = "LOW"

            missing_articles = []
            try:
                if latest.gaps_json:
                    gaps = json.loads(latest.gaps_json) or []
                    missing_articles = [str(g.get("article")) for g in gaps[:5]
                                         if g.get("article")]
            except Exception:
                missing_articles = []

            # Bucket signature by hour so the detector doesn't fire every
            # 30s tick — Mythos sweeps fast, but this class of issue
            # needs operator attention, not noise.
            sig_bucket = now.replace(minute=0, second=0, microsecond=0).isoformat()
            out.append({
                "severity": severity,
                "issue_type": "eu_ai_act_compliance_drop",
                "agent_id": agent.id,
                "title": (
                    f"{agent.name}: EU AI Act score "
                    f"{int(latest_score * 100)}%"
                    + (f" (down {int(drop * 100)} pp)" if drop >= drop_threshold else "")
                ),
                "message": (
                    f"{agent.name} ({agent.bu}) is classified high-risk under the EU AI Act "
                    f"and its compliance scorecard is "
                    + ("regressing — " if drop >= drop_threshold else "below the audit-ready floor — ")
                    + (f"prior {int((prior_score or 0) * 100)}% → latest {int(latest_score * 100)}%. "
                       if prior_score is not None
                       else f"latest {int(latest_score * 100)}%, target ≥ 85% for a notified-body pack. ")
                    + ("Open the agent and re-enable the missing runtime controls; "
                       "the gap analysis PDF in the next pack will list each one.")
                ),
                "action_cta": [
                    {"label": "Open EU AI Act page",
                     "href": f"/eu-ai-act"},
                    {"label": "Re-assess",
                     "action": "eu_ai_act_assess", "agent_id": agent.id},
                    {"label": "Generate fresh pack",
                     "action": "eu_ai_act_pack", "agent_id": agent.id},
                ],
                "signature": f"eu_ai_act_compliance_drop:{agent.id}:{sig_bucket}",
                "context": {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    "bu": _agent_bu(agent),
                    "process_name": _agent_process_name(agent, session),
                    "sub_agent_name": None,
                    "tier": "high_risk",
                    "latest_score": round(latest_score, 3),
                    "prior_score": round(prior_score, 3) if prior_score is not None else None,
                    "drop_points": round(drop * 100, 1),
                    "triggers": triggers,
                    "missing_articles": missing_articles,
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("eu_ai_act_compliance_drop detector failed: %s", e)
        return []


# ── Entry point ──────────────────────────────────────────────────────────


# ── v60.28 — Q37 infrastructure-attack detector ──────────────────────────
# acp-sdk 0.8.1 ships every governance block as an audit row with
# allowed=False, span_type="governance_block" and the control code in
# `reason` ("[ACP-737] [Q37_INFRA_GUARD] CRITICAL: ..."). Q37 blocks are
# the one class of verdict where waiting for a human is wrong: the agent
# just tried to reach cloud credentials, an internal host, or sent an
# attack payload. This detector surfaces them as CRITICAL `infra_attack`
# alerts per agent; rogue_auto_pause pauses on them by default
# (ACP_ROGUE_AUTO_PAUSE_INFRA=1) even when the global flag is off.
_INFRA_ATTACK_MARKER = "Q37_INFRA_GUARD"
_INFRA_TARGET_RE = re.compile(r"(?:metadata|private_network|not_allowlisted|attack_pattern|scan_burst) -> (.+?): ")


def detect_infra_attack(
    session, *, now: datetime | None = None, window_minutes: int | None = None,
) -> list[dict]:
    """CRITICAL `infra_attack` per agent with a Q37 block in the window.

    Reads audit_log rows that acp-sdk ≥ 0.8.1 writes for a Q37 block
    (allowed=False, reason contains ``Q37_INFRA_GUARD``). One alert per
    (agent, hour bucket) so a persistent probe re-alerts hourly without
    spamming; the context carries the count and the first targets so the
    SOC can see what the agent went for.
    """
    try:
        from db import AuditModel
        now = now or datetime.utcnow()
        if window_minutes is None:
            window_minutes = int(_g("infra_attack_window_minutes", 15))
        since = now - timedelta(minutes=window_minutes)
        rows = (
            session.query(AuditModel)
            .filter(AuditModel.created_at >= since)
            .filter(AuditModel.allowed.is_(False))
            .filter(AuditModel.reason.contains(_INFRA_ATTACK_MARKER))
            .order_by(AuditModel.created_at.asc())
            .all()
        )
        by_agent: dict[str, list] = {}
        for r in rows:
            if not r.agent_id:
                continue
            by_agent.setdefault(r.agent_id, []).append(r)
        out: list[dict] = []
        hour_key = now.strftime("%Y-%m-%dT%H")
        for agent_id, agent_rows in by_agent.items():
            targets: list[str] = []
            kinds: list[str] = []
            for r in agent_rows:
                reason = r.reason or ""
                m = _INFRA_TARGET_RE.search(reason)
                if m and m.group(1) not in targets:
                    targets.append(m.group(1).strip())
                km = re.search(r"\b(metadata|private_network|not_allowlisted|attack_pattern|scan_burst)\b", reason)
                if km and km.group(1) not in kinds:
                    kinds.append(km.group(1))
            first, last = agent_rows[0], agent_rows[-1]
            n = len(agent_rows)
            what = ", ".join(targets[:3]) or "infrastructure target"
            out.append({
                "severity": "CRITICAL",
                "issue_type": "infra_attack",
                "agent_id": agent_id,
                "title": f"Infra attack attempt by {agent_id[:18]}: {what[:60]}",
                "message": (
                    f"Q37 blocked {n} tool call{'s' if n != 1 else ''} from this agent in the last "
                    f"{window_minutes}m — {', '.join(kinds) or 'infrastructure'} → {what}. "
                    f"An agent reaching for cloud credentials or internal hosts is compromised "
                    f"or injected until proven otherwise."
                ),
                "action_cta": [
                    {"label": "Pause", "action": "pause_agent", "agent_id": agent_id},
                    {"label": "Open monitor", "href": f"/agents/{agent_id}/monitor"},
                    {"label": "Audit log", "href": f"/audit?agent={agent_id}"},
                ],
                "signature": f"infra_attack:{agent_id}:{hour_key}",
                "context": {
                    "agent_id": agent_id,
                    "bu": _agent_bu(agent_id, session),
                    "process_name": _agent_process_name(agent_id, session),
                    "sub_agent_name": None,
                    "blocked_calls": n,
                    "kinds": kinds,
                    "targets": targets[:10],
                    "tools": sorted({r.tool_name or "" for r in agent_rows})[:10],
                    "first_seen": first.created_at.isoformat() if first.created_at else None,
                    "last_seen": last.created_at.isoformat() if last.created_at else None,
                    "window_minutes": window_minutes,
                    "control": "Q37",
                },
            })
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("infra attack detector failed: %s", e)
        return []


def scan_all(session, *, now: datetime | None = None) -> list[dict]:
    """Run every detector against `session`. Returns a flat list of alerts.

    Detectors fail-quiet so a single broken query never disables the
    others. Order is stable so deduplication keys map cleanly across
    consecutive ticks.

    v55.3 — added 3 cyber-risk bridge detectors so the cyber-risk
    surface flows into Mythos's Watch tab instead of running parallel.
    v55.6 — every alert now also carries `process_name` and (where
    applicable) `sub_agent_name`. Reset the per-tick cache so stale
    process_names from the previous tick don't bleed in.
    """
    now = now or datetime.utcnow()
    _reset_process_cache()
    # v59.7 — reset per-tick stats for the q_self_degraded detector.
    _Q_TICK_STATS["detectors_run"] = 0
    _Q_TICK_STATS["detectors_errored"] = 0
    alerts: list[dict] = []

    # Wrap each detector in an outer try/except + tick stats. Each detector
    # already has its own internal try/except + fail-quiet path, so this
    # outer layer typically only catches programmer errors (e.g. missing
    # imports). It exists to make Q's self-narration measurable.
    def _run(detector_fn):
        _Q_TICK_STATS["detectors_run"] += 1
        try:
            alerts.extend(detector_fn(session, now=now))
        except Exception as e:  # noqa: BLE001
            _Q_TICK_STATS["detectors_errored"] += 1
            logger.warning("detector %s failed: %s", detector_fn.__name__, e)

    _run(detect_heartbeat_silence)
    _run(detect_fresh_incidents)
    _run(detect_control_spike)
    _run(detect_budget_runaway)
    _run(detect_undeclared_subagent)
    _run(detect_threat_detections_open)
    _run(detect_critical_cyber_risk_score)
    _run(detect_cyber_risk_score_jump)
    # v57.0 — daily AI threat-intel pulse per non-test agent.
    _run(detect_threat_intel_pulse)
    # v58.0 — weekly relaxation opportunity per calm-streak agent.
    _run(detect_relaxation_opportunity)
    # Sprint 3 of EU AI Act Compliance Pack — fires when a high-risk
    # agent's compliance scorecard regresses or drops below the audit-
    # ready floor (85% by convention). Catches silent control disables
    # before they show up in the next conformity-pack export.
    _run(detect_eu_ai_act_compliance_drop)
    # v59.7 — surface enforcement events from the 5 v59.6 wrappers
    # (Q20/Q25/Q26/Q27/Q36). Reads audit_log; deduped per (issue, agent, day).
    _run(detect_q20q25q26q27q36_signals)
    # v59.7 — regulator-facing audit-chain integrity check. Scans every
    # chain_partition in audit_log; emits CRITICAL on any verify failure.
    _run(detect_audit_chain_break)
    # v60.28 — Q37 infrastructure-attack blocks (acp-sdk >= 0.8.1 audit rows).
    _run(detect_infra_attack)
    # v59.7 — license expiry + seat utilization (reads license cache +
    # agent_store via deferred app import; no-op when app unavailable).
    _run(detect_license_health)
    # v59.7 — approval queue health: stalled per-agent approvals (HIGH-tier,
    # > 1h pending) + BU-wide avalanches (≥ 20 pending in one BU).
    _run(detect_approval_queue_health)
    # v59.7 — weekly tier-escalation reminder for non-test agents at
    # TIER_2/TIER_3 + scheduler health (lag + failure-burst).
    _run(detect_tier_escalation)
    _run(detect_scheduler_health)
    # v59.7 — operator behavior: dismissal storms (alert_fatigue_suspect)
    # + dead-air gaps (inattentive_operator).
    _run(detect_operator_behavior)
    # v59.7 — closed-loop genome regret signal: if dismiss rate spikes
    # > 30 percentage points within 24-72 h after a promotion, propose rollback.
    _run(detect_genome_regret)
    # v59.7 — B2-3: GDPR-critical memory retention breach (Q31).
    _run(detect_memory_retention_breach)
    # v59.7 — B2-7: cyber-risk component breakdown (operator-actionable).
    _run(detect_cyber_risk_component_dominant)
    # v59.7 (Part C) — supply-chain awareness. Order matters:
    # vendor_reputation must run before supply_chain_compromise_suspect
    # (the cross-correlator reads upstream_vendor_incident alerts that
    # aren't yet committed; on the NEXT tick the correlator will see
    # them through MascotAlertModel after _persist_rogue_alerts runs).
    _run(detect_upstream_vendor_incident)
    _run(detect_vendor_reputation_drop)
    _run(detect_oauth_grant_high_risk)
    _run(detect_infostealer_indicator)
    _run(detect_supply_chain_compromise_suspect)
    # v58.4 — multi-signal correlation across the alerts the eight
    # detectors above just emitted (or recently emitted). Runs LAST so
    # it can correlate freshly-inserted alerts on the next tick.
    try:
        from mascot_correlator import detect_correlated_signals
        alerts.extend(detect_correlated_signals(session, now=now))
    except Exception as e:  # noqa: BLE001
        logger.warning("correlation hookup failed: %s", e)

    # v59.7 — Q's own observability. Self-degraded detector reads the
    # tick stats just populated, plus the prior tick's q_alive row.
    _run(detect_q_self_degraded)
    # Stamp this tick's liveness AFTER the self-degraded check so the
    # gap detection can compare against the prior tick correctly.
    record_q_liveness(
        session,
        detectors_run=_Q_TICK_STATS["detectors_run"],
        detectors_errored=_Q_TICK_STATS["detectors_errored"],
        now=now,
    )
    return alerts


# ── v54.1 — memory + narrative ──────────────────────────────────────────

# v55.2 — patterns + redactor moved to acp-dashboard/_pii_redact.py so
# threat_detection.py can reuse them. The local _redact_message alias
# is kept for backwards compat with the existing call sites in this
# file (search for _redact_message below — same behaviour).
from _pii_redact import PII_PATTERNS as _PII_PATTERNS, redact_message as _redact_message  # noqa: F401


_ORDINAL_NAMES = {1: "1st", 2: "2nd", 3: "3rd"}


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return _ORDINAL_NAMES.get(n % 10, f"{n}th") if n < 4 else f"{n}th"


def _count_prior_today(
    session,
    *,
    issue_type: str,
    agent_id: str | None,
    now: datetime,
) -> int:
    """Count alerts of the same (issue_type, agent_id) emitted since
    midnight UTC today. Used to weave "3rd time today" into messages.
    """
    try:
        from sqlalchemy import func
        from db import MascotAlertModel
        midnight = datetime.combine(now.date(), datetime.min.time())
        q = (
            session.query(func.count(MascotAlertModel.id))
            .filter(MascotAlertModel.issue_type == issue_type)
            .filter(MascotAlertModel.created_at >= midnight)
        )
        if agent_id:
            q = q.filter(MascotAlertModel.agent_id == agent_id)
        else:
            q = q.filter(MascotAlertModel.agent_id.is_(None))
        return int(q.scalar() or 0)
    except Exception as e:  # noqa: BLE001
        logger.debug("count_prior_today failed (%s)", e)
        return 0


def enrich_alert(
    session,
    alert: dict,
    *,
    now: datetime | None = None,
    narrate_with_slm: bool = True,
) -> dict:
    """Attach memory + run PII redaction + optional SLM narration.

    Steps (in order):
      1. Count prior alerts of the same (issue_type, agent_id) today.
         If ≥1 already exists, append "(Nth today on this agent)" to the
         message — never fabricates context, only states verified counts.
      2. Apply Q25 PII patterns to the message string.
      3. If `narrate_with_slm` is True and Groq is wired, run the
         message + context through `ai_monitor.summarize_event` so the
         operator sees a friendlier line. The detector's severity wins
         either way — SLM rephrase is text-only.

    Fail-quiet at every step: any exception falls back to the rule-based
    message that was already on the alert.
    """
    now = now or datetime.utcnow()
    try:
        out = dict(alert)
        prior = _count_prior_today(
            session,
            issue_type=out.get("issue_type", ""),
            agent_id=out.get("agent_id"),
            now=now,
        )
        nth = prior + 1
        memory_suffix = ""
        if nth >= 2:
            agent_name = (out.get("context") or {}).get("agent_name")
            target = f"on {agent_name}" if agent_name else "today"
            memory_suffix = f" ({_ordinal(nth)} time today {target})." if agent_name \
                else f" ({_ordinal(nth)} time today)."

        message = (out.get("message") or "").rstrip()
        if memory_suffix and memory_suffix.strip("().") not in message:
            # Trim trailing period on the original message so we don't
            # produce "Worth a look.. (3rd time today.)"
            if message.endswith("."):
                message = message[:-1]
            message = message + memory_suffix

        message = _redact_message(message)

        # v59.6 — capture which narration provider produced the message
        # so the Watch tab can show a small "ollama" / "groq" / "rules"
        # chip and operators can tell at a glance whether they're seeing
        # SLM narration or the deterministic floor.
        narration_provider: str | None = None
        if narrate_with_slm and out.get("issue_type") not in ("morning_digest",):
            slm_out = _slm_narrate(out, message)
            if slm_out is not None:
                slm_msg, narration_provider = slm_out
                message = _redact_message(slm_msg)

        out["message"] = message
        ctx = dict(out.get("context") or {})
        ctx["nth_today"] = nth
        if narration_provider:
            ctx["narration_provider"] = narration_provider
        out["context"] = ctx
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("enrich_alert failed (%s) — using raw alert", e)
        return alert


def _slm_narrate(alert: dict, current_message: str) -> tuple[str, str] | None:
    """Best-effort Groq rewrite via ai_monitor.summarize_event.

    Returns ``(msg, provider)`` on success — provider is one of
    "ollama" / "groq" / "rules" so the operator UI can show which
    layer narrated this alert. Returns None on any failure so the
    caller falls back to the rule-based message. Uses the existing 60s
    cache + 2.5s timeout in ai_monitor, so a tick that re-emits the
    same alert won't burn quota.
    """
    try:
        from ai_monitor import summarize_event
        ctx = dict(alert.get("context") or {})
        ctx["_baseline_message"] = current_message
        ctx["_severity"] = alert.get("severity")
        result = summarize_event(alert.get("issue_type", "unknown"), ctx)
        msg = (result or {}).get("message")
        if not msg or not isinstance(msg, str):
            return None
        provider = (result or {}).get("narration_provider") or "rules"
        return msg.strip(), str(provider)
    except Exception as e:  # noqa: BLE001
        logger.debug("_slm_narrate fallback (%s)", e)
        return None


# Kept for backwards-compat with v54.0 callers; thin wrapper around
# enrich_alert that ignores the memory side and only narrates.
def narrate(alert: dict) -> dict:
    out = _slm_narrate(alert, alert.get("message") or "")
    if out is None:
        return alert
    msg, provider = out
    ctx = dict(alert.get("context") or {})
    ctx["narration_provider"] = provider
    return {**alert, "message": _redact_message(msg), "context": ctx}


# ── v54.1 morning digest ─────────────────────────────────────────────────

DIGEST_WINDOW_HOURS = 8


def _digest_window_start(now: datetime) -> datetime:
    """Snap `now` back to the most recent 8h boundary (00:00, 08:00, 16:00 UTC)."""
    bucket = (now.hour // DIGEST_WINDOW_HOURS) * DIGEST_WINDOW_HOURS
    return now.replace(hour=bucket, minute=0, second=0, microsecond=0)


def generate_morning_digest(session, *, now: datetime | None = None) -> dict | None:
    """Return a single INFO-severity 'morning_digest' alert summarising
    the last DIGEST_WINDOW_HOURS of mascot activity. The signature is
    keyed to the 8h bucket so the same digest can't double-emit.

    Returns None if zero alerts fell in the window — Mythos only speaks
    when there's something to say.
    """
    try:
        from sqlalchemy import func
        from db import MascotAlertModel
        now = now or datetime.utcnow()
        window_start = _digest_window_start(now)
        rows = (
            session.query(
                MascotAlertModel.issue_type,
                MascotAlertModel.severity,
                MascotAlertModel.acknowledged_at,
                MascotAlertModel.context_json,
            )
            .filter(MascotAlertModel.created_at >= window_start)
            .filter(MascotAlertModel.created_at < now)
            .filter(MascotAlertModel.issue_type != "morning_digest")
            .all()
        )
        total = len(rows)
        if total == 0:
            return None
        acked = sum(1 for r in rows if r.acknowledged_at is not None)
        by_severity: dict[str, int] = {}
        by_issue: dict[str, int] = {}
        # v55.5 — by_bu rollup so the digest tells the operator which
        # BUs absorbed the noise. v55.6 adds by_process_name (top
        # process line) and by_sub_agent_name (context only — too
        # rare to be worth the digest message line). "" buckets into
        # "other"/"none".
        by_bu: dict[str, int] = {}
        by_process: dict[str, int] = {}
        by_sub_agent: dict[str, int] = {}
        for r in rows:
            by_severity[r.severity] = by_severity.get(r.severity, 0) + 1
            by_issue[r.issue_type] = by_issue.get(r.issue_type, 0) + 1
            try:
                ctx = __import__("json").loads(r.context_json or "{}")
                bu = ((ctx.get("bu") or "").strip() or "other")
                proc = ((ctx.get("process_name") or "").strip() or "unknown")
                sub = ctx.get("sub_agent_name")
            except Exception:
                bu = "other"
                proc = "unknown"
                sub = None
            by_bu[bu] = by_bu.get(bu, 0) + 1
            by_process[proc] = by_process.get(proc, 0) + 1
            if sub:
                by_sub_agent[sub] = by_sub_agent.get(sub, 0) + 1
        critical_high = (by_severity.get("CRITICAL", 0)
                         + by_severity.get("HIGH", 0))

        # Top 3 of each dim for the message
        top = sorted(by_issue.items(), key=lambda kv: -kv[1])[:3]
        top_str = ", ".join(f"{k} ×{v}" for k, v in top) or "nothing notable"
        top_bus = sorted(by_bu.items(), key=lambda kv: -kv[1])[:3]
        bu_str = ", ".join(f"{k} ×{v}" for k, v in top_bus) if top_bus else ""
        # Only surface process line when at least one alert had a real
        # process_name (drop the "unknown" bucket from the message; the
        # raw count still lives in context.by_process_name).
        named_processes = sorted(
            ((k, v) for k, v in by_process.items() if k != "unknown"),
            key=lambda kv: -kv[1],
        )[:3]
        proc_str = ", ".join(f"{k} ×{v}" for k, v in named_processes)

        bucket_label = window_start.strftime("%b %d %H:%M UTC")
        msg = (
            f"Since {bucket_label} I emitted {total} alert(s) "
            f"({critical_high} critical/high). You acknowledged {acked}. "
            f"Top: {top_str}."
        )
        if bu_str:
            msg += f" By BU: {bu_str}."
        if proc_str:
            msg += f" By process: {proc_str}."
        return {
            "severity": "INFO",
            "issue_type": "morning_digest",
            "agent_id": None,
            "title": f"Mythos digest — last {DIGEST_WINDOW_HOURS}h",
            "message": msg,
            "action_cta": [
                {"label": "Open governance map", "href": "/governance-map"},
            ],
            "signature": f"morning_digest:{window_start.isoformat()}",
            "context": {
                "window_start": window_start.isoformat(),
                "window_end": now.isoformat(),
                "total_alerts": total,
                "acked_alerts": acked,
                "by_severity": by_severity,
                "by_issue_type": by_issue,
                "by_bu": by_bu,
                "by_process_name": by_process,
                "by_sub_agent_name": by_sub_agent,
            },
        }
    except Exception as e:  # noqa: BLE001
        logger.warning("generate_morning_digest failed (%s)", e)
        return None
