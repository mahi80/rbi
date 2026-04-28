"""Mascot multi-signal correlator — v58.4.

A single detector firing is a heuristic; two correlated detectors firing
on the same agent inside a short window is a *story*. This module turns
co-occurring `mascot_alerts` into one **CORRELATED** meta-alert per
matched pattern per agent per ISO-week — so the operator sees the
narrative, not seven separate cards.

Patterns are declared as data so the security team can add or tune them
without touching detector code. Each pattern matches when:
    (a) every required `issue_type` has at least one alert in the window
    (b) those alerts pair on `agent_id` (when `same_agent=True`)
    (c) any optional `extra_filter` callable returns True
    (d) the meta-alert's signature isn't already live for this week

Output: `correlated_pattern` issue_type, severity = pattern.severity, with
`context.constituent_alert_ids` listing the alerts that triggered it.
The Watch tab can then surface "View constituent alerts" deep-link.

Operator-gated like every other Q surface — the meta-alert lists the
proposed action but never auto-applies. Q just connects the dots.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

logger = logging.getLogger("acp.mascot_correlator")


# ── Pattern definitions ─────────────────────────────────────────────────


@dataclass(frozen=True)
class CorrelationPattern:
    """A named pattern that fires when ≥1 alert of each required type
    appears in a window, optionally constrained to the same agent.

    `name`      — short snake_case id (becomes part of the meta-alert
                  signature, e.g. ``correlated:agent_compromised_suspect:...``)
    `issue_types` — the set of issue_types that must each have at
                  least one alert in the window for this pattern to fire
    `severity`  — meta-alert severity
    `same_agent` — when True, all constituent alerts must share an agent_id
    `window_minutes` — lookback window
    `title_template` — Python format string with {agent_name} / {bu}
    `message_template` — same; describes the narrative
    `recommended_action` — one-sentence operator nudge
    `extra_filter` — optional callable (alerts_subset → bool) to veto
                  matches that fail a custom check (e.g. only fire on
                  TIER_1 agents)
    """

    name: str
    issue_types: frozenset[str]
    severity: str
    same_agent: bool = True
    window_minutes: int = 10
    title_template: str = "{name} on {agent_name}"
    message_template: str = "Multiple signals fired together — {agent_name}."
    recommended_action: str = "Open the agent and review the constituent alerts."
    # v59.6 — explicit priority for deterministic emit order when two
    # patterns can match the same constituent set. Lower = higher
    # priority. Each pattern still emits its own dedup-keyed meta-alert,
    # but priority controls which one lands first in the result list,
    # in audit logs, and in operator-facing UIs (so the most-severe
    # narrative shows up at the top of the Watch tab).
    priority: int = 100
    # v59.7 — when True, bucket alerts by BU (extracted from
    # context.bu) instead of agent_id. Enables cross-agent / BU-wide
    # correlation — e.g. "all 3 lending agents hit budget_runaway in
    # 10 min" → bu_wide_cost_shock. Mutually exclusive with same_agent;
    # the matcher prefers same_bu when both are set.
    same_bu: bool = False
    # v59.7 — minimum number of alerts of EACH required issue_type
    # before the pattern fires. Default 1 keeps existing behavior;
    # bumping to 3 lets BU-level shocks gate on multi-agent participation
    # (one isolated budget_runaway shouldn't claim "BU-wide shock").
    min_count_per_type: int = 1
    extra_filter: Callable[[list[Any]], bool] | None = field(
        default=None, compare=False, hash=False,
    )


# Built-in patterns. Order matters: the first pattern whose constituents
# all match wins for a given (agent_id, window). Subsequent patterns
# whose alerts overlap will still match if their distinct constituent
# set is present, since each pattern emits its own dedup-keyed alert.
_DEFAULT_PATTERNS: tuple[CorrelationPattern, ...] = (
    CorrelationPattern(
        name="agent_compromised_suspect",
        issue_types=frozenset({"control_spike", "budget_runaway"}),
        severity="CRITICAL",
        same_agent=True,
        window_minutes=10,
        title_template="Possible compromise — {agent_name}",
        message_template=(
            "Both a control-firing spike AND a budget-runaway hit {agent_name} "
            "inside 10 minutes. Two independent signals on the same agent "
            "look like an attacker driving load through the agent. "
            "Pause first, investigate after."
        ),
        recommended_action="Pause the agent and check tool-call traces for the last 30 min.",
        priority=10,
    ),
    CorrelationPattern(
        name="active_attack_silenced_agent",
        issue_types=frozenset({"heartbeat_silence", "threat_detection_open"}),
        severity="CRITICAL",
        same_agent=True,
        window_minutes=10,
        title_template="Agent went silent during a threat — {agent_name}",
        message_template=(
            "{agent_name} stopped sending heartbeats while an open ATLAS-mapped "
            "threat detection is active. Either the attacker silenced our "
            "telemetry or the agent crashed mid-attack — both deserve a "
            "page-out."
        ),
        recommended_action="Page on-call security; preserve trace logs before container restart.",
        priority=20,
    ),
    CorrelationPattern(
        name="multi_control_failure",
        issue_types=frozenset({"control_spike", "fresh_incident"}),
        severity="HIGH",
        same_agent=True,
        window_minutes=15,
        title_template="Multiple controls firing — {agent_name}",
        message_template=(
            "Both a control-spike pattern AND a fresh P1/P2 incident hit "
            "{agent_name} within 15 minutes. The spike is usually the "
            "leading indicator; the incident is the impact. Worth "
            "tightening the agent's policy now."
        ),
        recommended_action="Review the agent's policy; consider re-tightening Q1/Q2 thresholds.",
        priority=30,
    ),
    CorrelationPattern(
        name="atlas_technique_landed",
        issue_types=frozenset({"cyber_risk_jump", "threat_detection_open"}),
        severity="HIGH",
        same_agent=True,
        window_minutes=15,
        title_template="ATLAS technique landed — {agent_name}",
        message_template=(
            "{agent_name}'s cyber-risk score jumped sharply at the same "
            "time an ATLAS-mapped threat detection went open. The risk "
            "model and the rule-engine agree this agent is being abused."
        ),
        recommended_action="Review threat detection evidence + cyber-risk components; consider TIER downgrade.",
        priority=40,
    ),
    CorrelationPattern(
        name="undeclared_subagent_with_spike",
        issue_types=frozenset({"undeclared_subagent", "control_spike"}),
        severity="HIGH",
        same_agent=True,
        window_minutes=15,
        title_template="Shadow sub-agent with abnormal traffic — {agent_name}",
        message_template=(
            "An undeclared sub-agent invocation AND a control-spike hit "
            "{agent_name} together. Agents calling other agents that "
            "weren't declared is bad enough; doing so while controls "
            "are firing looks like a privilege-escalation chain."
        ),
        recommended_action="Pause the agent; audit sub_agents_json declared list against last 24h tool calls.",
        priority=50,
    ),
    # v59.7 — BU-wide cost shock. Three or more agents in the same BU
    # hitting `budget_runaway` inside 15 min is rarely a coincidence.
    # Either an external API doubled in price, an upstream prompt-template
    # change blew up token usage across the BU, or someone is running
    # cost-amplification probes against the BU's agents.
    CorrelationPattern(
        name="bu_wide_cost_shock",
        issue_types=frozenset({"budget_runaway"}),
        severity="HIGH",
        same_agent=False,
        same_bu=True,
        window_minutes=15,
        min_count_per_type=3,
        title_template="BU-wide cost shock — {agent_name}",
        message_template=(
            "Multiple agents in the same BU just hit budget_runaway inside "
            "15 minutes. This is either an external pricing event "
            "(LLM provider rate change, FX shift), an upstream prompt-"
            "template regression, OR a cost-amplification attack pattern. "
            "Agent-level pause won't help — the BU-level signal is louder."
        ),
        recommended_action="Open the BU's cost page; freeze new agent onboarding for the BU until root cause is found.",
        priority=15,  # CRITICAL-adjacent — second only to compromise-suspect
    ),
)


# ── Core matcher ────────────────────────────────────────────────────────


def find_correlations(
    recent_alerts: list[Any],
    *,
    now: datetime | None = None,
    patterns: tuple[CorrelationPattern, ...] = _DEFAULT_PATTERNS,
) -> list[dict]:
    """Match patterns against a list of recent MascotAlertModel rows.

    Returns a list of meta-alert dicts (same shape as detector outputs
    in ``ai_rogue_detector.py``) ready for `_persist_rogue_alerts`.

    Pure function — does not query the DB. Caller is responsible for
    the SQLAlchemy query that fills `recent_alerts`. Stable signature
    so tests can pass synthetic alert lists without hitting Postgres.
    """
    now = now or datetime.utcnow()
    iso_year, iso_week, _ = now.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"

    out: list[dict] = []

    # v59.6 — iterate by explicit priority (lower = higher priority) so
    # overlapping patterns emit in a deterministic order. Same-priority
    # ties fall back to the order in which patterns were declared, since
    # `sorted` is stable.
    ordered_patterns = sorted(
        patterns, key=lambda p: getattr(p, "priority", 100),
    )
    for pattern in ordered_patterns:
        cutoff = now - timedelta(minutes=pattern.window_minutes)
        in_window = [
            a for a in recent_alerts
            if getattr(a, "created_at", None) and a.created_at >= cutoff
        ]
        if not in_window:
            continue

        matches_for_pattern = _matches_for_pattern(pattern, in_window)
        for key, constituents in matches_for_pattern.items():
            if pattern.extra_filter and not pattern.extra_filter(constituents):
                continue
            # v59.7 — when key starts with "bu:" the bucket is BU-scoped
            # (cross-agent), so agent_id is None on the meta-alert and
            # the bu travels through context.
            if isinstance(key, str) and key.startswith("bu:"):
                bu = key[3:]
                out.append(_build_meta_alert(
                    pattern, agent_id=None,
                    constituents=constituents, week_key=week_key,
                    bu_override=bu,
                ))
            else:
                out.append(_build_meta_alert(
                    pattern, agent_id=key,
                    constituents=constituents, week_key=week_key,
                ))

    return out


def _alert_bu(alert: Any) -> str:
    """Best-effort BU extraction from an alert row's context_json. Returns
    "" when missing or unparseable. Used by `same_bu` correlation paths."""
    try:
        import json as _json
        ctx = _json.loads(getattr(alert, "context_json", "") or "{}")
        return (ctx.get("bu") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _matches_for_pattern(
    pattern: CorrelationPattern,
    in_window: list[Any],
) -> dict[str | None, list[Any]]:
    """Bucket alerts by agent_id (or by BU when ``same_bu`` is set) and
    return the buckets that contain at least ``min_count_per_type``
    alerts for every required ``issue_type``."""
    buckets: dict[str | None, dict[str, list[Any]]] = {}
    for a in in_window:
        if a.issue_type not in pattern.issue_types:
            continue
        # v59.7 — same_bu wins over same_agent when both are set so
        # cross-agent BU-level patterns can fire without falsely
        # bucketing per-agent.
        if pattern.same_bu:
            bu = _alert_bu(a)
            if not bu:
                continue  # alerts without a BU can't participate
            key: str | None = f"bu:{bu}"
        elif pattern.same_agent:
            key = a.agent_id
        else:
            key = None
        bucket = buckets.setdefault(key, {})
        bucket.setdefault(a.issue_type, []).append(a)

    matched: dict[str | None, list[Any]] = {}
    for key, by_type in buckets.items():
        # Must have at least one alert per required issue_type AND each
        # of those buckets must meet `min_count_per_type`.
        if pattern.issue_types <= set(by_type.keys()) and all(
            len(by_type[t]) >= pattern.min_count_per_type
            for t in pattern.issue_types
        ):
            constituents = [a for alerts in by_type.values() for a in alerts]
            matched[key] = constituents
    return matched


def _build_meta_alert(
    pattern: CorrelationPattern,
    *,
    agent_id: str | None,
    constituents: list[Any],
    week_key: str,
    bu_override: str | None = None,
) -> dict:
    """Pack the pattern hit + its constituent alerts into the standard
    detector-output shape.

    ``bu_override`` is set by `find_correlations` when the bucket key is
    BU-scoped (``same_bu=True``); the meta-alert then narrates at BU
    level and `agent_name` reads as ``"all <bu> agents"`` in the title."""
    # Best-effort agent_name / bu from the first constituent's context.
    first = constituents[0]
    agent_name = "platform"
    bu = bu_override or ""
    process_name = ""
    try:
        import json as _json
        ctx = _json.loads(first.context_json or "{}") if hasattr(first, "context_json") else {}
        agent_name = ctx.get("agent_name") or agent_id or "platform"
        if not bu:
            bu = ctx.get("bu") or ""
        process_name = ctx.get("process_name") or ""
    except Exception:  # noqa: BLE001
        pass
    if bu_override:
        # BU-scoped meta-alert — speak about the cohort, not the first
        # agent. Distinct constituent agents drive the narrative.
        distinct_agents = sorted({
            getattr(a, "agent_id", "") for a in constituents
            if getattr(a, "agent_id", "")
        })
        agent_name = f"{len(distinct_agents)} agents in {bu_override}"

    constituent_ids = [getattr(a, "id", None) for a in constituents if getattr(a, "id", None)]
    constituent_summary = [
        {
            "id": getattr(a, "id", None),
            "issue_type": getattr(a, "issue_type", None),
            "severity": getattr(a, "severity", None),
            "title": (getattr(a, "title", None) or "")[:120],
        }
        for a in constituents
    ]

    title = pattern.title_template.format(
        name=pattern.name, agent_name=agent_name, bu=bu,
    )
    message = pattern.message_template.format(
        agent_name=agent_name, bu=bu,
    )
    actions: list[dict] = []
    if agent_id:
        actions.extend([
            {"label": "Open monitor", "href": f"/agents/{agent_id}/monitor"},
            {"label": "Pause", "action": "pause_agent", "agent_id": agent_id},
            {"label": "Open audit", "href": f"/audit?agent_id={agent_id}"},
        ])
    else:
        actions.append({"label": "Open governance map", "href": "/governance-map"})

    return {
        "severity": pattern.severity,
        "issue_type": "correlated_pattern",
        "agent_id": agent_id,
        "title": title,
        "message": message + f" Recommended: {pattern.recommended_action}",
        "action_cta": actions[:3],
        "signature": f"correlated:{pattern.name}:{agent_id or 'platform'}:{week_key}",
        "context": {
            "agent_id": agent_id,
            "agent_name": agent_name,
            "bu": bu,
            "process_name": process_name,
            "sub_agent_name": None,
            "pattern_name": pattern.name,
            "pattern_window_minutes": pattern.window_minutes,
            "constituent_alert_ids": constituent_ids,
            "constituents": constituent_summary,
            "recommended_action": pattern.recommended_action,
        },
    }


# ── DB-fetching wrapper for the detector ────────────────────────────────


def detect_correlated_signals(
    session, *, now: datetime | None = None,
    lookback_minutes: int = 30,
) -> list[dict]:
    """Detector entry point. Pulls the last ``lookback_minutes`` of
    `mascot_alerts` once, then runs every correlation pattern over the
    same buffer.

    `lookback_minutes` is the OUTER window — it must be ≥ the largest
    `pattern.window_minutes` so we don't miss long patterns. Default 30
    comfortably covers every default pattern's 10-15 min window.

    Fail-quiet on any DB error — never crashes the scanner tick.
    """
    try:
        from db import MascotAlertModel
        now = now or datetime.utcnow()
        cutoff = now - timedelta(minutes=lookback_minutes)
        rows = (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.created_at >= cutoff)
            # Don't recurse on our own meta-alerts.
            .filter(MascotAlertModel.issue_type != "correlated_pattern")
            # Skip morning_digest cards too — they're informational, not signal.
            .filter(MascotAlertModel.issue_type != "morning_digest")
            .all()
        )
        return find_correlations(rows, now=now)
    except Exception as e:  # noqa: BLE001
        logger.warning("correlation detector failed: %s", e)
        return []


__all__ = [
    "CorrelationPattern",
    "find_correlations",
    "detect_correlated_signals",
]
