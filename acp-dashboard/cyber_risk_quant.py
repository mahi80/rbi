"""acp-dashboard/cyber_risk_quant.py — Phase 6 of Cyber Risk section.

FAIR-style ₹ exposure per agent:
  SLE (Single Loss Expectancy)        = max_blast_radius × bu_loss_factor
  ARO (Annualized Rate of Occurrence) = (cyber_risk_score / 100) × baseline_per_year × coverage_gap
  ALE (Annualized Loss Expectancy)    = SLE × ARO

This is intentionally rough — every term is a rule-of-thumb, not a
prediction. The point is to give a CRO a defensible ₹ number for the
board deck, not to claim actuarial precision. The formula_json column
on every row records the inputs so the calc is auditable.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from cyber_risk import _max_blast_for_agent, FINANCIAL_BUS
from db import AgentModel

logger = logging.getLogger("acp.dashboard.cyber_risk_quant")


# Per-BU loss factor in INR (₹). Bigger BU + more regulated → bigger SLE.
# Tunable via ACP_BU_LOSS_FACTORS env (JSON) at app init.
BU_LOSS_FACTOR_INR: dict[str, int] = {
    "banking":   50_000_000,   # ₹5 crore
    "lending":   40_000_000,   # ₹4 crore
    "wealth":    20_000_000,   # ₹2 crore
    "insurance": 10_000_000,   # ₹1 crore
    "securities":15_000_000,
    "default":    5_000_000,   # ₹50 lakh — generic
}


# Industry-baseline events-per-year for a TIER_3 agent at score 100 with
# zero coverage. Tuned to the public 2024-2025 incident frequency rates
# from cybersecurity loss-data feeds. Conservative.
BASELINE_EVENTS_PER_YEAR = 0.6


def _bu_loss_factor(bu: str | None) -> int:
    if not bu:
        return BU_LOSS_FACTOR_INR["default"]
    lc = bu.lower()
    if lc in BU_LOSS_FACTOR_INR:
        return BU_LOSS_FACTOR_INR[lc]
    if lc in FINANCIAL_BUS:
        return BU_LOSS_FACTOR_INR.get(lc, BU_LOSS_FACTOR_INR["banking"])
    return BU_LOSS_FACTOR_INR["default"]


# v59.6 — total active ACP controls = 36 after wiring Q20/Q25/Q26/Q27/Q36
# wrappers into ACPGuard. Mirrors the count in
# `acp-sdk/acp/controls/_meta.py` (36 contiguous Q1-Q36 entries) and the
# `controls_enabled` field in `LicenseInfo`. Q26 (DataResidency) is region-
# gated (opt-in via ACP_AGENT_REGION) but counts as an active class for
# coverage purposes.
_TOTAL_CONTROLS = 36


def _coverage_gap(agent: AgentModel) -> float:
    """Estimate the fraction of governance the agent does NOT have on.

    Uses governance_config.disabled_controls / enabled_controls. With
    36 active ACP controls, all 36 enabled means coverage_gap = 0;
    halfway covered means 0.5; nothing on means 1.0.

    A conservative baseline of 0.2 is added — even fully-covered agents
    have residual risk from things ACP doesn't see (insider attack on
    underlying infra, etc.)."""
    try:
        gc = json.loads(agent.governance_config_json or "{}")
        enabled = gc.get("enabled_controls") or []
        disabled = gc.get("disabled_controls") or []
        if enabled:
            n_on = len(enabled)
        else:
            n_on = max(0, _TOTAL_CONTROLS - len(disabled))
        gap = max(0.0, min(1.0, 1.0 - (n_on / float(_TOTAL_CONTROLS))))
    except Exception:
        gap = 0.5
    return 0.2 + 0.8 * gap  # floor at 0.2, ceiling at 1.0


def compute_quant(agent: AgentModel, session: Session | None = None) -> dict:
    """Pure compute — no DB write. Returns a row dict ready for the UI.

    v55.2 — when ``agent.cyber_risk_score`` is NULL (cold-start agent
    that hasn't been recomputed yet by the 5-min scheduler) and a
    ``session`` is supplied, fall back to a fresh ``compute_score`` so
    the ALE doesn't silently report ₹0. The fresh score is NOT
    persisted; the scheduler does that on its own cadence.
    """
    score = agent.cyber_risk_score
    if score is None and session is not None:
        try:
            from cyber_risk import compute_score
            score = compute_score(agent, session).get("score", 0)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[cyber_risk_quant] fresh score compute failed for {agent.id}: {e}")
            score = 0
    score = score or 0
    blast = _max_blast_for_agent(agent)
    sle = blast * _bu_loss_factor(agent.bu)
    coverage_gap = _coverage_gap(agent)
    aro = (score / 100.0) * BASELINE_EVENTS_PER_YEAR * coverage_gap
    ale = int(sle * aro)
    return {
        "agent_id": agent.id,
        "agent_code": agent.agent_code or "",
        "agent_name": agent.name,
        "bu": agent.bu or "",
        "autonomy_tier": agent.autonomy_tier or "TIER_2",
        "cyber_risk_score": score,
        "max_blast_radius": blast,
        "bu_loss_factor_inr": _bu_loss_factor(agent.bu),
        "sle_inr": sle,
        "coverage_gap": round(coverage_gap, 3),
        "aro_per_year": round(aro, 4),
        "ale_inr_per_year": ale,
        "formula": {
            "sle": "max_blast × bu_loss_factor",
            "aro": "(score/100) × baseline_events_per_year × coverage_gap",
            "ale": "sle × aro",
            "baseline_events_per_year": BASELINE_EVENTS_PER_YEAR,
        },
        "computed_at": datetime.utcnow().isoformat(),
    }


def compute_all(session: Session, bu: str = "all") -> dict:
    q = session.query(AgentModel).filter(AgentModel.is_test_agent.is_(False))
    if bu and bu != "all":
        q = q.filter(AgentModel.bu == bu)
    agents = q.all()
    rows = [compute_quant(a, session=session) for a in agents]
    rows.sort(key=lambda r: r["ale_inr_per_year"], reverse=True)
    aggregate = {
        "total_agents": len(rows),
        "total_sle_inr": sum(r["sle_inr"] for r in rows),
        "total_ale_inr_per_year": sum(r["ale_inr_per_year"] for r in rows),
        "max_ale_inr": max((r["ale_inr_per_year"] for r in rows), default=0),
        "by_bu": {},
    }
    for r in rows:
        bu_key = r["bu"] or "other"
        aggregate["by_bu"].setdefault(bu_key, {"count": 0, "ale_inr": 0})
        aggregate["by_bu"][bu_key]["count"] += 1
        aggregate["by_bu"][bu_key]["ale_inr"] += r["ale_inr_per_year"]
    return {"agents": rows, "aggregate": aggregate, "currency": "INR"}
