"""Evidence collection — pulls per-agent data from existing tables.

Single function ``gather_evidence(agent_id, since_days=365) -> dict`` returns
a snapshot every article generator can read. Keeping this in one place means
each article module reads from a stable shape and we don't N+1 the DB.

Returned dict shape::

    {
        "agent": dict,                         # AgentModel.to_dict()
        "governance_config": dict,             # parsed from agent.governance_config_json
        "enabled_controls": set[str],          # {"Q4", "Q5", "Q14", ...}
        "classification": dict,                # parsed eu_ai_act_classification_json
        "latest_assessment": dict | None,      # last EuAiActAssessmentModel.to_dict()
        "audit_log_rows": list[dict],          # AuditModel rows in window
        "trace_rows": list[dict],              # TraceSpanModel rows in window
        "incident_rows": list[dict],           # IncidentModel rows in window
        "cyber_risk_score": int | None,
        "cyber_risk_components": list[dict],
        "since": str,                          # ISO8601 — start of evidence window
    }
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any


def gather_evidence(session, agent_id: str, since_days: int = 365) -> dict[str, Any]:
    """Pull per-agent evidence from the live DB session. Pure read, no writes.

    Caller is responsible for the session context (so we can be called from
    inside an existing ``_db_session()`` block or a test fixture).
    """
    # Imports deferred to avoid a circular import at module load time
    # (db.py is large + alembic env.py imports Base from there).
    from db import (  # type: ignore
        AgentModel,
        AuditModel,
        EuAiActAssessmentModel,
        IncidentModel,
        TraceSpanModel,
    )

    since = datetime.utcnow() - timedelta(days=since_days)
    since_iso = since.isoformat()

    agent = session.query(AgentModel).filter(AgentModel.id == agent_id).first()
    if not agent:
        raise ValueError(f"agent_not_found: {agent_id}")

    agent_dict = agent.to_dict() if hasattr(agent, "to_dict") else {
        "id": agent.id,
        "agent_code": agent.agent_code,
        "name": agent.name,
        "bu": agent.bu,
        "framework": getattr(agent, "framework", None),
        "criticality": getattr(agent, "criticality", None),
    }

    governance_config: dict = {}
    try:
        if agent.governance_config_json:
            governance_config = json.loads(agent.governance_config_json)
    except Exception:
        governance_config = {}

    enabled = governance_config.get("enabled_controls") or governance_config.get("controls") or []
    enabled_controls = {str(c) for c in enabled} if isinstance(enabled, (list, tuple)) else set()

    classification: dict = {}
    try:
        if agent.eu_ai_act_classification_json:
            classification = json.loads(agent.eu_ai_act_classification_json)
    except Exception:
        classification = {}

    latest_assess = (
        session.query(EuAiActAssessmentModel)
        .filter(EuAiActAssessmentModel.agent_id == agent_id)
        .order_by(EuAiActAssessmentModel.assessed_at.desc())
        .first()
    )
    latest_assessment = latest_assess.to_dict() if latest_assess else None

    audit_rows = _safe_query(
        session, AuditModel,
        lambda q: q.filter(AuditModel.agent_id == agent_id)
                   .filter(AuditModel.created_at >= since)
                   .order_by(AuditModel.created_at.desc())
                   .limit(5000),
    )

    trace_rows = _safe_query(
        session, TraceSpanModel,
        lambda q: q.filter(TraceSpanModel.agent_id == agent_id)
                   .filter(TraceSpanModel.created_at >= since)
                   .order_by(TraceSpanModel.created_at.desc())
                   .limit(5000),
    )

    incident_rows = _safe_query(
        session, IncidentModel,
        lambda q: q.filter(IncidentModel.agent_id == agent_id)
                   .filter(IncidentModel.created_at >= since)
                   .order_by(IncidentModel.created_at.desc()),
    )

    cyber_components: list = []
    try:
        if getattr(agent, "cyber_risk_components_json", None):
            cyber_components = json.loads(agent.cyber_risk_components_json) or []
    except Exception:
        cyber_components = []

    return {
        "agent": agent_dict,
        "governance_config": governance_config,
        "enabled_controls": enabled_controls,
        "classification": classification,
        "latest_assessment": latest_assessment,
        "audit_log_rows": audit_rows,
        "trace_rows": trace_rows,
        "incident_rows": incident_rows,
        "cyber_risk_score": getattr(agent, "cyber_risk_score", None),
        "cyber_risk_components": cyber_components,
        "since": since_iso,
    }


def _safe_query(session, model, query_fn) -> list[dict]:
    """Run a query, convert each row via .to_dict() if available, swallow errors.

    Some tables may not exist on a freshly-migrated DB if their migrations
    haven't run yet — we degrade to an empty list rather than crash the
    whole pack generation.
    """
    try:
        rows = query_fn(session.query(model)).all()
    except Exception:
        return []
    out = []
    for r in rows:
        if hasattr(r, "to_dict"):
            try:
                out.append(r.to_dict())
                continue
            except Exception:
                pass
        # Fallback: shallow dict from common columns
        out.append({c.name: getattr(r, c.name, None) for c in model.__table__.columns})
    return out
