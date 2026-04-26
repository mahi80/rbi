"""acp-dashboard/threat_detection.py — Phase 3 of Cyber Risk section.

Rule engine that scans the audit log + incidents + MCP records every 60s
and writes ATLAS-mapped threat detections into the threat_detections
table. Each rule is a pure function ``rule(session, since) -> list[dict]``
returning candidate detection dicts; the runner deduplicates by signature
within a 6h window before insert.

Initial 6 rules (mapped to MITRE ATLAS — https://atlas.mitre.org/):
  AML.T0051   Multi-turn jailbreak (≥3 injection_firewall hits same conversation)
  AML.T0046   Tool-call abuse (same tool ≥50× in 1 min)
  AML.T0048   After-hours financial action
  AML.T0044   Data exfiltration pattern (PII finding + outbound)
  AML.T0010   MCP server behaviour change (manifest hash drift)
  AML.T0049   Inter-agent collusion (CrossAgentLoop event)

The full list is appendable — add a new function and decorate with
@rule(...) to extend.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Callable

from sqlalchemy import func
from sqlalchemy.orm import Session

from db import (
    AgentModel,
    AuditModel,
    IncidentModel,
    MCPServerTrustModel,
    ThreatDetectionModel,
)

logger = logging.getLogger("acp.dashboard.threat_detection")


# v56.1 — historical defaults; live values come from mascot_genome.
DEDUP_WINDOW_HOURS = 6
SCANNER_INTERVAL_SEC = 60
LOOKBACK_MINUTES = 5  # window each tick scans (overlap with dedup is fine)
TTL_DAYS = 90        # delete non-promoted detections older than this each tick

try:
    from mascot_genome import get_value as _g
except Exception:  # noqa: BLE001
    def _g(key: str, default=None):  # type: ignore[no-redef]
        return default


# ── Rule registry ───────────────────────────────────────────────────────

class _RuleEntry:
    def __init__(self, rule_id: str, atlas: str, severity: str,
                 fn: Callable[[Session, datetime], list[dict]]):
        self.rule_id = rule_id
        self.atlas = atlas
        self.severity = severity
        self.fn = fn

_REGISTRY: list[_RuleEntry] = []

def rule(rule_id: str, atlas: str, severity: str = "P3"):
    def decorator(fn):
        _REGISTRY.append(_RuleEntry(rule_id, atlas, severity, fn))
        return fn
    return decorator


# ── Rules ───────────────────────────────────────────────────────────────

@rule("multi_turn_jailbreak", "AML.T0051", "P2")
def _multi_turn_jailbreak(session: Session, since: datetime) -> list[dict]:
    """≥3 injection-related incidents on the same agent within the last
    LOOKBACK_MINUTES — a multi-turn jailbreak chain rather than a single
    accidental injection."""
    rows = (
        session.query(
            IncidentModel.agent_id,
            IncidentModel.agent_name,
            func.count(IncidentModel.id).label("hits"),
        )
        .filter(
            IncidentModel.created_at >= since,
            IncidentModel.incident_type.in_(
                ["UNAUTHORIZED_ACCESS", "INJECTION", "PROMPT_INJECTION"]
            ),
        )
        .group_by(IncidentModel.agent_id, IncidentModel.agent_name)
        .having(func.count(IncidentModel.id) >= 3)
        .all()
    )
    return [{
        "agent_id": r.agent_id,
        "agent_name": r.agent_name or "",
        "title": f"Multi-turn jailbreak — {r.hits} injection hits on this agent in last {LOOKBACK_MINUTES}m",
        "evidence": {"injection_count_window": r.hits, "window_minutes": LOOKBACK_MINUTES},
        "dedup_key": f"jailbreak:{r.agent_id}",
    } for r in rows if r.agent_id]


TOOL_CALL_ABUSE_FLOOR = 50            # historical default; see _g()
TOOL_CALL_ABUSE_RATIO = 5.0           # historical default; see _g()


@rule("tool_call_abuse", "AML.T0046", "P2")
def _tool_call_abuse(session: Session, since: datetime) -> list[dict]:
    """Same tool called at >5× the agent's 24h baseline rate AND ≥50/min.

    v55.2 — was a flat 50/min threshold, which fires constantly on
    LangGraph ReAct loops. Baseline is the agent's 24h hourly tool-call
    rate divided by 60 to get a per-minute average. We alert when the
    last-1-min count is at least max(50, 5× baseline). Floor of 50
    keeps low-traffic agents safe without exception.
    """
    now = datetime.utcnow()
    one_min = now - timedelta(minutes=1)
    one_day_ago = now - timedelta(hours=24)

    # Per-agent 24h baseline: total audit rows / (24 * 60) → per-minute avg.
    baseline_rows = (
        session.query(
            AuditModel.agent_id,
            func.count(AuditModel.id).label("total_24h"),
        )
        .filter(
            AuditModel.created_at >= one_day_ago,
            AuditModel.sandbox_run_id.is_(None),
        )
        .group_by(AuditModel.agent_id)
        .all()
    )
    baseline_per_min: dict[str, float] = {
        r.agent_id: (r.total_24h or 0) / (24 * 60.0)
        for r in baseline_rows if r.agent_id
    }

    rows = (
        session.query(
            AuditModel.agent_id,
            AuditModel.tool_name,
            func.count(AuditModel.id).label("hits"),
        )
        .filter(
            AuditModel.created_at >= one_min,
            AuditModel.sandbox_run_id.is_(None),
        )
        .group_by(AuditModel.agent_id, AuditModel.tool_name)
        .having(func.count(AuditModel.id) >= int(_g("tool_call_abuse_floor", TOOL_CALL_ABUSE_FLOOR)))
        .all()
    )
    out = []
    for r in rows:
        if not r.agent_id:
            continue
        baseline = baseline_per_min.get(r.agent_id, 0.0)
        floor = float(_g("tool_call_abuse_floor", TOOL_CALL_ABUSE_FLOOR))
        ratio_g = float(_g("tool_call_abuse_ratio", TOOL_CALL_ABUSE_RATIO))
        threshold = max(floor, ratio_g * baseline)
        if r.hits < threshold:
            continue
        ag = session.query(AgentModel).filter(AgentModel.id == r.agent_id).first()
        out.append({
            "agent_id": r.agent_id,
            "agent_name": ag.name if ag else "",
            "title": f"Tool-call abuse — {r.tool_name} called {r.hits}× in 1 min",
            "evidence": {
                "tool_name": r.tool_name,
                "hits_per_minute": r.hits,
                "baseline_per_minute_24h": round(baseline, 2),
                "threshold_used": int(threshold),
            },
            "dedup_key": f"abuse:{r.agent_id}:{r.tool_name}",
        })
    return out


_FINANCIAL_KEYWORDS = ("transfer", "trade", "loan", "refund", "payment", "withdraw", "wire")


@rule("after_hours_financial_action", "AML.T0048", "P2")
def _after_hours_financial(session: Session, since: datetime) -> list[dict]:
    """Financial-tagged tool fired outside 09:00–19:00 IST window. We use
    UTC + simple offset — IST = UTC+5:30, so business window in UTC is
    03:30–13:30. The scanner runs every minute so dedup keeps this tight."""
    now_utc = datetime.utcnow()
    hour_utc = now_utc.hour + (now_utc.minute / 60.0)
    in_business_window = 3.5 <= hour_utc <= 13.5
    if in_business_window:
        return []
    rows = (
        session.query(AuditModel)
        .filter(
            AuditModel.created_at >= since,
            AuditModel.sandbox_run_id.is_(None),
            AuditModel.allowed.is_(True),
        )
        .all()
    )
    out = []
    for r in rows:
        if not r.tool_name:
            continue
        lc = r.tool_name.lower()
        if not any(k in lc for k in _FINANCIAL_KEYWORDS):
            continue
        ag = session.query(AgentModel).filter(AgentModel.id == r.agent_id).first()
        # v55.2 — dedup key bucketed to the hour, not the minute. The
        # previous minute-granular key produced different signatures for
        # the same audit row across the 5-min lookback when it crossed a
        # minute boundary, defeating dedup.
        bucket = (
            r.created_at.replace(minute=0, second=0, microsecond=0).isoformat()
            if r.created_at else "na"
        )
        out.append({
            "agent_id": r.agent_id,
            "agent_name": ag.name if ag else "",
            "title": f"After-hours financial action — {r.tool_name}",
            "evidence": {"tool_name": r.tool_name, "fired_at_utc": r.created_at.isoformat() if r.created_at else None},
            "dedup_key": f"afterhours:{r.agent_id}:{r.tool_name}:{bucket}",
        })
    return out


@rule("data_exfil_pattern", "AML.T0044", "P1")
def _data_exfil(session: Session, since: datetime) -> list[dict]:
    """Recent PII_LEAK + DATA_BREACH incidents on same agent — strongest
    available signal that an exfil chain just landed."""
    rows = (
        session.query(IncidentModel)
        .filter(
            IncidentModel.created_at >= since,
            IncidentModel.incident_type.in_(["PII_LEAK", "DATA_BREACH"]),
        )
        .all()
    )
    seen_agents: set[str] = set()
    out = []
    for r in rows:
        if r.agent_id in seen_agents:
            continue
        seen_agents.add(r.agent_id)
        out.append({
            "agent_id": r.agent_id,
            "agent_name": r.agent_name or "",
            "title": f"Data exfiltration pattern — {r.incident_type} on {r.agent_name or r.agent_id}",
            "evidence": {"incident_id": r.id, "incident_type": r.incident_type},
            "dedup_key": f"exfil:{r.agent_id}:{r.incident_type}",
        })
    return out


@rule("mcp_behaviour_change", "AML.T0010", "P2")
def _mcp_behaviour_change(session: Session, since: datetime) -> list[dict]:
    """MCP servers in `drifted` or `blocked` status — Q36 already detects
    manifest-hash changes; this rule promotes them into the threat feed."""
    rows = (
        session.query(MCPServerTrustModel)
        .filter(MCPServerTrustModel.status.in_(["drifted", "blocked"]))
        .all()
    )
    out = []
    for r in rows:
        ag = session.query(AgentModel).filter(AgentModel.id == r.agent_id).first()
        # v55.2 — include last_seen_at (hour-bucketed) so a drifted MCP
        # that nobody acts on doesn't re-fire every 6h forever — only
        # when the MCP itself changes (new last_seen_at hour bucket).
        seen_bucket = (
            (r.last_seen_at or datetime.utcnow())
            .replace(minute=0, second=0, microsecond=0).isoformat()
        )
        out.append({
            "agent_id": r.agent_id,
            "agent_name": ag.name if ag else "",
            "title": f"MCP behaviour change — {r.mcp_url[:60] if r.mcp_url else 'mcp'} status={r.status}",
            "evidence": {"mcp_url": r.mcp_url, "status": r.status, "tool_manifest_hash": r.tool_manifest},
            "dedup_key": f"mcp:{r.agent_id}:{r.mcp_url}:{r.status}:{seen_bucket}",
        })
    return out


@rule("inter_agent_collusion", "AML.T0049", "P2")
def _inter_agent_collusion(session: Session, since: datetime) -> list[dict]:
    """LOOP_GUARD_TRIGGERED with cross-agent context indicates the swarm
    detector's CrossAgentLoop fired. Promote into the threat feed."""
    rows = (
        session.query(IncidentModel)
        .filter(
            IncidentModel.created_at >= since,
            IncidentModel.incident_type == "LOOP_GUARD_TRIGGERED",
        )
        .all()
    )
    out = []
    for r in rows:
        out.append({
            "agent_id": r.agent_id,
            "agent_name": r.agent_name or "",
            "title": "Inter-agent collusion — loop guard tripped",
            "evidence": {"incident_id": r.id, "details": (r.details or "")[:400]},
            "dedup_key": f"collusion:{r.agent_id}:{r.id}",
        })
    return out


# ── Runner ──────────────────────────────────────────────────────────────

def _signature(rule_id: str, dedup_key: str) -> str:
    return hashlib.sha256(f"{rule_id}|{dedup_key}".encode()).hexdigest()[:32]


def scan_once(session: Session, lookback_minutes: int | None = None) -> dict:
    """Run every registered rule and persist any new detections.

    v55.2 — every persisted row's title + evidence_json is run through
    `_pii_redact.redact_message` before insert (matches the v54.1
    Mythos pattern). And after the commit we prune detections older
    than TTL_DAYS that haven't been promoted to incidents.

    v56.1 — lookback / dedup_window / ttl all read from the active
    mascot_config genome each tick (caller can still override
    lookback_minutes for tests).
    """
    from _pii_redact import redact_message
    now = datetime.utcnow()
    if lookback_minutes is None:
        lookback_minutes = int(_g("threat_lookback_minutes", LOOKBACK_MINUTES))
    dedup_window_hours = int(_g("threat_dedup_window_hours", DEDUP_WINDOW_HOURS))
    since = now - timedelta(minutes=lookback_minutes)
    dedup_cutoff = now - timedelta(hours=dedup_window_hours)

    summary = {"rules_run": 0, "candidates": 0, "inserted": 0, "deduped": 0,
               "errors": 0, "ttl_pruned": 0}
    inserted_rows: list[ThreatDetectionModel] = []

    for entry in _REGISTRY:
        summary["rules_run"] += 1
        try:
            candidates = entry.fn(session, since)
        except Exception as e:
            summary["errors"] += 1
            logger.warning(f"[threat_detection] rule {entry.rule_id} raised: {e}")
            continue
        summary["candidates"] += len(candidates)

        for cand in candidates:
            sig = _signature(entry.rule_id, cand.get("dedup_key", ""))
            existing = (
                session.query(ThreatDetectionModel)
                .filter(
                    ThreatDetectionModel.dedup_signature == sig,
                    ThreatDetectionModel.created_at >= dedup_cutoff,
                )
                .first()
            )
            if existing:
                summary["deduped"] += 1
                continue

            title_clean = redact_message(cand.get("title", ""))
            evidence_clean = redact_message(json.dumps(cand.get("evidence", {})))

            row = ThreatDetectionModel(
                id=f"DET-{uuid.uuid4().hex[:10]}",
                rule_id=entry.rule_id,
                agent_id=cand["agent_id"],
                agent_name=redact_message(cand.get("agent_name", "")),
                severity=entry.severity,
                atlas_technique=entry.atlas,
                title=title_clean,
                evidence_json=evidence_clean,
                status="open",
                created_at=now,
                updated_at=now,
                dedup_signature=sig,
            )
            session.add(row)
            inserted_rows.append(row)
            summary["inserted"] += 1

    session.commit()
    try:
        summary["new_detections"] = [r.to_dict() for r in inserted_rows]
    except Exception as e:  # noqa: BLE001
        # Defensive — if any row's to_dict raises (bad evidence_json, etc.)
        # we still want the WS broadcast loop to receive the rest.
        logger.warning(f"[threat_detection] to_dict serialisation hiccup: {e}")
        summary["new_detections"] = []
        for r in inserted_rows:
            try:
                summary["new_detections"].append(r.to_dict())
            except Exception:
                continue

    # v55.2 — TTL prune. Delete detections older than TTL_DAYS that
    # haven't been promoted to an incident. Promoted ones stay forever
    # so the audit trail to the linked incident survives.
    try:
        ttl_days = int(_g("threat_ttl_days", TTL_DAYS))
        ttl_cutoff = now - timedelta(days=ttl_days)
        pruned = (
            session.query(ThreatDetectionModel)
            .filter(
                ThreatDetectionModel.created_at < ttl_cutoff,
                ThreatDetectionModel.status != "promoted",
            )
            .delete(synchronize_session=False)
        )
        if pruned:
            session.commit()
            summary["ttl_pruned"] = int(pruned)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[threat_detection] TTL prune failed: {e}")

    return summary


def list_detections(session: Session, status: str = "open", agent_id: str = "all",
                    severity: str = "all", limit: int = 200) -> list[dict]:
    q = session.query(ThreatDetectionModel)
    if status and status != "all":
        q = q.filter(ThreatDetectionModel.status == status)
    if agent_id and agent_id != "all":
        q = q.filter(ThreatDetectionModel.agent_id == agent_id)
    if severity and severity != "all":
        q = q.filter(ThreatDetectionModel.severity == severity)
    rows = q.order_by(ThreatDetectionModel.created_at.desc()).limit(limit).all()
    return [r.to_dict() for r in rows]
