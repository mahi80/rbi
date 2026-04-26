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

import logging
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


# ── Entry point ──────────────────────────────────────────────────────────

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
    alerts: list[dict] = []
    alerts.extend(detect_heartbeat_silence(session, now=now))
    alerts.extend(detect_fresh_incidents(session, now=now))
    alerts.extend(detect_control_spike(session, now=now))
    alerts.extend(detect_budget_runaway(session, now=now))
    alerts.extend(detect_undeclared_subagent(session, now=now))
    alerts.extend(detect_threat_detections_open(session, now=now))
    alerts.extend(detect_critical_cyber_risk_score(session, now=now))
    alerts.extend(detect_cyber_risk_score_jump(session, now=now))
    # v57.0 — daily AI threat-intel pulse per non-test agent.
    alerts.extend(detect_threat_intel_pulse(session, now=now))
    # v58.0 — weekly relaxation opportunity per calm-streak agent.
    alerts.extend(detect_relaxation_opportunity(session, now=now))
    # v58.4 — multi-signal correlation across the alerts the eight
    # detectors above just emitted (or recently emitted). Runs LAST so
    # it can correlate freshly-inserted alerts on the next tick.
    try:
        from mascot_correlator import detect_correlated_signals
        alerts.extend(detect_correlated_signals(session, now=now))
    except Exception as e:  # noqa: BLE001
        logger.warning("correlation hookup failed: %s", e)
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

        if narrate_with_slm and out.get("issue_type") not in ("morning_digest",):
            slm_msg = _slm_narrate(out, message)
            if slm_msg:
                message = _redact_message(slm_msg)

        out["message"] = message
        ctx = dict(out.get("context") or {})
        ctx["nth_today"] = nth
        out["context"] = ctx
        return out
    except Exception as e:  # noqa: BLE001
        logger.warning("enrich_alert failed (%s) — using raw alert", e)
        return alert


def _slm_narrate(alert: dict, current_message: str) -> str | None:
    """Best-effort Groq rewrite via ai_monitor.summarize_event.

    Returns None on any failure so the caller falls back to the
    rule-based message. Uses the existing 60s cache + 2.5s timeout in
    ai_monitor, so a tick that re-emits the same alert won't burn
    quota.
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
        return msg.strip()
    except Exception as e:  # noqa: BLE001
        logger.debug("_slm_narrate fallback (%s)", e)
        return None


# Kept for backwards-compat with v54.0 callers; thin wrapper around
# enrich_alert that ignores the memory side and only narrates.
def narrate(alert: dict) -> dict:
    msg = _slm_narrate(alert, alert.get("message") or "")
    if msg:
        return {**alert, "message": _redact_message(msg)}
    return alert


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
