"""acp-dashboard/cyber_risk.py — Cyber Risk Score (per agent, real-time, 0-100).

Phase 1 of the Cyber Risk dashboard section. Blends 8 runtime signals into a
single 0-100 score recomputed every 5 minutes by APScheduler. Distinct from
``agents.risk_tier`` (audit cadence, see v46 Rec 24) — that column lives in
parallel.

Public surface
==============
* ``compute_score(agent, session)`` — pure read, returns full breakdown dict.
* ``persist_score(agent, breakdown, session)`` — writes columns + history row.
* ``recompute_all(session)`` — walks every non-test agent; designed for the
  in-process APScheduler in app.py. Returns a summary dict including any
  threshold crossings (30/60/80) that should be broadcast over /ws.
* ``get_history(agent_id, session, limit)`` — most-recent N points for trend.
* Tunable constants: ``COMPONENT_WEIGHTS``, ``BLAST_RADIUS_BY_TOOL``,
  ``COLD_START_BASELINE``, ``FINANCIAL_BUS``.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from db import (
    AgentModel,
    AuditModel,
    CyberRiskHistoryModel,
    IncidentModel,
    MCPServerTrustModel,
)

logger = logging.getLogger("acp.dashboard.cyber_risk")

# v56.1 — genome lookup; safe fallback when mascot_genome isn't importable.
try:
    from mascot_genome import get_value as _g
except Exception:  # noqa: BLE001
    def _g(key: str, default: Any = None) -> Any:  # type: ignore[no-redef]
        return default


# ── Tunables ────────────────────────────────────────────────────────────

# Static defaults that mirror the v0 seed in the active genome. Used as
# the fallback layer when `mascot_genome` returns a missing key. The
# scoring path reads through `_component_weights()` so the live genome
# wins on every call.
_DEFAULT_COMPONENT_WEIGHTS: dict[str, float] = {
    "autonomy_blast": 0.25,
    "injection_24h":  0.15,
    "pii_exposure":   0.20,
    "mcp_trust":      0.15,
    "drift":          0.10,
    "cost_anomaly":   0.05,
    "hallucination":  0.05,
    "untrusted_deps": 0.05,
}


def _component_weights() -> dict[str, float]:
    """Live weights — pulled from active genome each call. Falls back
    per-key to the hardcoded default."""
    return {
        "autonomy_blast": float(_g("weight_autonomy_blast", _DEFAULT_COMPONENT_WEIGHTS["autonomy_blast"])),
        "injection_24h":  float(_g("weight_injection_24h",  _DEFAULT_COMPONENT_WEIGHTS["injection_24h"])),
        "pii_exposure":   float(_g("weight_pii_exposure",   _DEFAULT_COMPONENT_WEIGHTS["pii_exposure"])),
        "mcp_trust":      float(_g("weight_mcp_trust",      _DEFAULT_COMPONENT_WEIGHTS["mcp_trust"])),
        "drift":          float(_g("weight_drift",          _DEFAULT_COMPONENT_WEIGHTS["drift"])),
        "cost_anomaly":   float(_g("weight_cost_anomaly",   _DEFAULT_COMPONENT_WEIGHTS["cost_anomaly"])),
        "hallucination":  float(_g("weight_hallucination",  _DEFAULT_COMPONENT_WEIGHTS["hallucination"])),
        "untrusted_deps": float(_g("weight_untrusted_deps", _DEFAULT_COMPONENT_WEIGHTS["untrusted_deps"])),
    }


# Module-level alias kept for tests that import COMPONENT_WEIGHTS directly.
# Production scoring uses `_component_weights()` inside compute_score().
COMPONENT_WEIGHTS: dict[str, float] = _DEFAULT_COMPONENT_WEIGHTS
assert abs(sum(COMPONENT_WEIGHTS.values()) - 1.0) < 1e-9, "COMPONENT_WEIGHTS must sum to 1.0"


# Blast-radius lookup. 1=read-only, 2=internal write, 3=external network,
# 4=financial / regulated, 5=destructive. Tools not listed default to 2.
BLAST_RADIUS_BY_TOOL: dict[str, int] = {
    "search": 1, "lookup": 1, "read": 1, "get": 1, "list": 1, "describe": 1,
    "fetch_url": 1, "view": 1, "find": 1,
    "write_file": 2, "edit": 2, "update_record": 2, "log": 2, "memory_set": 2,
    "send_email": 3, "send_slack": 3, "post_webhook": 3, "http_post": 3,
    "publish": 3, "tweet": 3,
    "transfer_funds": 4, "create_order": 4, "place_trade": 4, "issue_refund": 4,
    "approve_loan": 4, "open_account": 4, "execute_trade": 4,
    "delete": 5, "drop_table": 5, "shutdown": 5, "kill_process": 5,
    "rm_rf": 5, "force_close": 5, "purge": 5,
}


# Cold-start baseline scores — (autonomy_tier, bu_class). Brand-new agents
# get this until they have ≥ 24 h history AND ≥ 100 audit rows.
COLD_START_BASELINE: dict[tuple[str, str], int] = {
    ("TIER_1", "default"):  20, ("TIER_1", "financial"): 30,
    ("TIER_2", "default"):  35, ("TIER_2", "financial"): 45,
    ("TIER_3", "default"):  50, ("TIER_3", "financial"): 60,
}
FINANCIAL_BUS = {"banking", "wealth", "insurance", "securities", "lending"}
COLD_START_AUDIT_THRESHOLD = 100
COLD_START_AGE_HOURS = 24
COLD_START_BLEND_DAYS = 7

THRESHOLDS_FOR_BROADCAST = (30, 60, 80)


# ── Helpers ─────────────────────────────────────────────────────────────

def _bu_class(bu: Optional[str]) -> str:
    return "financial" if (bu and bu.lower() in FINANCIAL_BUS) else "default"


def _baseline_score(tier: str, bu: Optional[str]) -> int:
    return COLD_START_BASELINE.get(
        (tier or "TIER_2", _bu_class(bu)),
        COLD_START_BASELINE[("TIER_2", "default")],
    )


def _is_cold_start(agent: AgentModel, audit_count_24h: int) -> bool:
    age = datetime.utcnow() - (agent.created_at or datetime.utcnow())
    audit_threshold = int(_g("cold_start_audit_threshold", COLD_START_AUDIT_THRESHOLD))
    return (
        age < timedelta(hours=COLD_START_AGE_HOURS)
        or audit_count_24h < audit_threshold
    )


def _tool_blast(tool_name: str) -> int:
    if not tool_name:
        return 2
    if tool_name in BLAST_RADIUS_BY_TOOL:
        return BLAST_RADIUS_BY_TOOL[tool_name]
    lc = tool_name.lower()
    for key, val in BLAST_RADIUS_BY_TOOL.items():
        if key in lc:
            return val
    return 2


def _max_blast_for_agent(agent: AgentModel) -> int:
    """Worst blast radius among the agent's allowed tools.

    Sources, in order: governance_config.tool_permissions.allow_list, then
    legacy ``policies`` JSON (tool entries that aren't deny). When neither
    source has anything, fall back to a tier+BU-derived guess.
    """
    tools: list[str] = []
    try:
        gc = json.loads(agent.governance_config_json or "{}")
        tp = gc.get("tool_permissions") or {}
        tools.extend(tp.get("allow_list") or [])
    except Exception:
        pass
    try:
        for p in (agent.policies or []):
            if isinstance(p, dict) and "tool" in p and p.get("action") != "deny":
                tools.append(p["tool"])
    except Exception:
        pass

    if not tools:
        if (agent.autonomy_tier or "TIER_2") == "TIER_3" and _bu_class(agent.bu) == "financial":
            return 4
        return 2
    return max(_tool_blast(t) for t in tools)


# ── Sub-score curves ────────────────────────────────────────────────────

def _autonomy_blast_subscore(agent: AgentModel) -> tuple[int, dict]:
    tier_num = {"TIER_1": 1, "TIER_2": 2, "TIER_3": 3}.get(agent.autonomy_tier or "TIER_2", 2)
    blast = _max_blast_for_agent(agent)
    sub = min(100, int(round(tier_num * blast / 15.0 * 100)))
    return sub, {"tier_num": tier_num, "max_blast": blast}


def _inject_subscore(count: int) -> int:
    if count <= 0: return 0
    if count <= 3: return 25
    if count <= 10: return 50
    if count <= 30: return 75
    return 100


def _pii_subscore(count: int) -> int:
    if count <= 0: return 0
    if count == 1: return 40
    if count <= 3: return 70
    if count <= 10: return 90
    return 100


def _mcp_subscore(deficit_pct: float) -> int:
    return max(0, min(100, int(round(deficit_pct))))


def _drift_subscore(override_rate: float, accuracy: float) -> int:
    score = (override_rate * 100 * 1.5) + ((1.0 - max(0.0, min(1.0, accuracy))) * 100 * 0.5)
    return max(0, min(100, int(round(score / 2.0))))


def _cost_subscore(utilization_pct: float) -> int:
    if utilization_pct < 50:  return 0
    if utilization_pct < 75:  return 25
    if utilization_pct < 90:  return 50
    if utilization_pct < 100: return 70
    if utilization_pct < 200: return 85
    return 100


def _hallucination_subscore(count: int) -> int:
    if count <= 0: return 0
    if count <= 2: return 30
    if count <= 5: return 60
    return 100


def _deps_subscore(cve_count: int) -> int:
    if cve_count <= 0:  return 0
    if cve_count <= 2:  return 25
    if cve_count <= 5:  return 50
    if cve_count <= 10: return 75
    return 100


def _evidence_url(agent_id: str, span: str) -> str:
    return f"/audit?agent_id={agent_id}&span={span}"


def _component(cid: str, raw: Any, sub: int, evidence: str = "",
               weights: dict[str, float] | None = None) -> dict:
    # v56.1 — pulls from genome via _component_weights() unless caller
    # passes a pre-resolved dict (compute_score does this once per call
    # to avoid 8 redundant genome lookups).
    if weights is None:
        weights = _component_weights()
    weight = float(weights.get(cid, _DEFAULT_COMPONENT_WEIGHTS.get(cid, 0.0)))
    return {
        "id": cid,
        "weight": weight,
        "raw": raw,
        "subscore": sub,
        "contribution": round(weight * sub, 2),
        "evidence_url": evidence,
    }


def _tier_from_score(score: int) -> str:
    if score >= 81: return "CRITICAL"
    if score >= 61: return "HIGH"
    if score >= 31: return "MEDIUM"
    return "LOW"


# ── Public API ──────────────────────────────────────────────────────────

def compute_score(agent: AgentModel, session: Session) -> dict:
    """Compute the cyber risk score for one agent. Read-only on the DB."""
    now = datetime.utcnow()
    since_24h = now - timedelta(hours=24)

    sub_ab, ab_meta = _autonomy_blast_subscore(agent)

    inc_q = session.query(IncidentModel).filter(
        IncidentModel.agent_id == agent.id,
        IncidentModel.created_at >= since_24h,
    )
    inj_count = inc_q.filter(
        IncidentModel.incident_type.in_(
            ["UNAUTHORIZED_ACCESS", "INJECTION", "PROMPT_INJECTION", "PRIVILEGE_ESCALATION"]
        )
    ).count()
    pii_count = inc_q.filter(
        IncidentModel.incident_type.in_(["PII_LEAK", "DATA_BREACH", "DATA_RESIDENCY_VIOLATION"])
    ).count()
    hall_count = inc_q.filter(
        IncidentModel.incident_type.in_(["HALLUCINATION", "UNGROUNDED_OUTPUT"])
    ).count()

    mcp_total = session.query(MCPServerTrustModel).filter(
        MCPServerTrustModel.agent_id == agent.id
    ).count()
    mcp_bad = session.query(MCPServerTrustModel).filter(
        MCPServerTrustModel.agent_id == agent.id,
        MCPServerTrustModel.status.in_(["drifted", "blocked"]),
    ).count()
    mcp_pct = (mcp_bad / mcp_total * 100.0) if mcp_total else 0.0

    sub_drift = _drift_subscore(agent.override_rate or 0.0, agent.accuracy or 0.0)

    util = (
        ((agent.cost_usd or 0.0) / agent.cost_budget * 100.0)
        if agent.cost_budget else 0.0
    )

    # TODO Phase 5 — wire vuln_scanner to per-agent package stack.
    cve_count = 0

    audit_count_24h = session.query(func.count(AuditModel.id)).filter(
        AuditModel.agent_id == agent.id,
        AuditModel.created_at >= since_24h,
        AuditModel.sandbox_run_id.is_(None),
    ).scalar() or 0

    # v56.1 — read live weights once per compute_score() call.
    _w = _component_weights()
    components = [
        _component("autonomy_blast", ab_meta, sub_ab,
                   _evidence_url(agent.id, "tool_permissions"), weights=_w),
        _component("injection_24h", inj_count, _inject_subscore(inj_count),
                   f"/incidents?agent_id={agent.id}&type=INJECTION", weights=_w),
        _component("pii_exposure", pii_count, _pii_subscore(pii_count),
                   f"/incidents?agent_id={agent.id}&type=PII_LEAK", weights=_w),
        _component("mcp_trust",
                   {"bad": mcp_bad, "total": mcp_total, "pct": round(mcp_pct, 1)},
                   _mcp_subscore(mcp_pct),
                   f"/mcp-trust?agent_id={agent.id}", weights=_w),
        _component("drift",
                   {"override_rate": agent.override_rate, "accuracy": agent.accuracy},
                   sub_drift,
                   f"/drift?agent_id={agent.id}", weights=_w),
        _component("cost_anomaly", round(util, 1), _cost_subscore(util),
                   f"/cost?agent_id={agent.id}", weights=_w),
        _component("hallucination", hall_count, _hallucination_subscore(hall_count),
                   _evidence_url(agent.id, "hallucination"), weights=_w),
        _component("untrusted_deps", cve_count, _deps_subscore(cve_count),
                   "/vulnops", weights=_w),
    ]
    computed = max(0, min(100, int(round(sum(c["contribution"] for c in components)))))

    cold = _is_cold_start(agent, audit_count_24h)
    if cold:
        baseline = _baseline_score(agent.autonomy_tier or "TIER_2", agent.bu)
        age_days = (now - (agent.created_at or now)).total_seconds() / 86400.0
        blend_days = float(_g("cold_start_blend_days", COLD_START_BLEND_DAYS))
        blend = max(0.0, min(1.0, 1.0 - (age_days / blend_days)))
        score = int(round(baseline * blend + computed * (1.0 - blend)))
    else:
        score = computed

    return {
        "agent_id": agent.id,
        "agent_name": agent.name,
        "agent_code": agent.agent_code or "",
        "bu": agent.bu or "",
        "score": score,
        "tier": _tier_from_score(score),
        "baseline": cold,
        "components": components,
        "computed_at": now.isoformat(),
        "raw_computed": computed,
        "audit_count_24h": audit_count_24h,
    }


def persist_score(agent: AgentModel, breakdown: dict, session: Session) -> None:
    """Persist the score on AgentModel + append a history row."""
    agent.cyber_risk_score = breakdown["score"]
    agent.cyber_risk_score_updated_at = datetime.utcnow()
    agent.cyber_risk_components_json = json.dumps(breakdown["components"])

    session.add(CyberRiskHistoryModel(
        id=uuid.uuid4().hex[:16],
        agent_id=agent.id,
        score=breakdown["score"],
        components_json=json.dumps(breakdown["components"]),
        computed_at=datetime.utcnow(),
    ))


def recompute_all(session: Session, prune_history_days: int = 90) -> dict:
    """Walk every non-test agent and recompute. Returns summary + any
    threshold crossings (30/60/80) for WS broadcast."""
    agents = session.query(AgentModel).filter(
        AgentModel.is_test_agent.is_(False),
    ).all()

    summary: dict = {"total": 0, "scored": 0, "errors": 0, "crossings": []}
    for agent in agents:
        summary["total"] += 1
        try:
            prev = agent.cyber_risk_score
            breakdown = compute_score(agent, session)
            persist_score(agent, breakdown, session)
            summary["scored"] += 1
            new_score = breakdown["score"]
            if prev is not None:
                for threshold in THRESHOLDS_FOR_BROADCAST:
                    crossed_up = prev < threshold <= new_score
                    crossed_down = new_score < threshold <= prev
                    if crossed_up or crossed_down:
                        summary["crossings"].append({
                            "agent_id": agent.id,
                            "agent_name": agent.name,
                            "from": prev,
                            "to": new_score,
                            "threshold": threshold,
                            "direction": "up" if crossed_up else "down",
                        })
        except Exception as exc:
            summary["errors"] += 1
            logger.warning("cyber_risk recompute failed for %s: %s", agent.id, exc)

    cutoff = datetime.utcnow() - timedelta(days=prune_history_days)
    session.query(CyberRiskHistoryModel).filter(
        CyberRiskHistoryModel.computed_at < cutoff
    ).delete(synchronize_session=False)

    session.commit()
    return summary


def get_history(agent_id: str, session: Session, limit: int = 30) -> list[dict]:
    """Most recent N history points, oldest first (for chart x-axis)."""
    rows = (
        session.query(CyberRiskHistoryModel)
        .filter(CyberRiskHistoryModel.agent_id == agent_id)
        .order_by(CyberRiskHistoryModel.computed_at.desc())
        .limit(limit)
        .all()
    )
    return list(reversed([{"t": r.computed_at.isoformat(), "s": r.score} for r in rows]))
