"""CSV exports for the RBI pack.

Three CSVs land in `evidence/` inside the zip:
    audit_log.csv    — org-wide for the quarter (Rec 24 audit framework)
    incidents.csv    — org-wide for the quarter (Rec 22)
    ai_registry.csv  — full fleet snapshot (Rec 23)

CSV writes use `csv.writer` with a single-quote prefix on user-supplied
fields starting with `=`/`+`/`-`/`@` to defend against CSV-injection
in Excel — same pattern the eu_ai_act_pack uses.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime


_INJECT_PREFIXES = ("=", "+", "-", "@")


def _sanitise(value) -> str:
    """Defang strings that Excel would interpret as a formula."""
    if value is None:
        return ""
    s = str(value)
    if s and s[0] in _INJECT_PREFIXES:
        return "'" + s
    return s


def audit_log_csv(session, start: datetime, end: datetime) -> bytes:
    """Org-wide audit log for the quarter window."""
    from db import AuditModel  # type: ignore
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "id", "agent_id", "tool_name", "user_role",
        "bu", "trigger", "args_keys",
        "span_type", "created_at",
    ])
    try:
        rows = (
            session.query(AuditModel)
            .filter(AuditModel.created_at >= start)
            .filter(AuditModel.created_at < end)
            .order_by(AuditModel.created_at.desc())
            .limit(50_000)
            .all()
        )
    except Exception:
        rows = []
    for r in rows:
        try:
            args_dict = json.loads(getattr(r, "args_json", "{}") or "{}")
            arg_keys = ",".join(sorted(args_dict.keys()))[:512]
        except Exception:
            arg_keys = ""
        w.writerow([
            _sanitise(getattr(r, "id", "")),
            _sanitise(getattr(r, "agent_id", "")),
            _sanitise(getattr(r, "tool_name", "")),
            _sanitise(getattr(r, "user_role", "")),
            _sanitise(getattr(r, "bu", "")),
            _sanitise(getattr(r, "trigger", "")),
            _sanitise(arg_keys),
            _sanitise(getattr(r, "span_type", "")),
            _sanitise(r.created_at.isoformat() if getattr(r, "created_at", None) else ""),
        ])
    return buf.getvalue().encode("utf-8")


def incidents_csv(session, start: datetime, end: datetime) -> bytes:
    """Org-wide incidents in the quarter — Rec 22 evidence."""
    from db import IncidentModel  # type: ignore
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "id", "agent_id", "severity", "title",
        "category", "status", "reported_to",
        "created_at",
    ])
    try:
        rows = (
            session.query(IncidentModel)
            .filter(IncidentModel.created_at >= start)
            .filter(IncidentModel.created_at < end)
            .order_by(IncidentModel.created_at.desc())
            .all()
        )
    except Exception:
        rows = []
    for r in rows:
        w.writerow([
            _sanitise(getattr(r, "id", "")),
            _sanitise(getattr(r, "agent_id", "")),
            _sanitise(getattr(r, "severity", "")),
            _sanitise(getattr(r, "title", "")),
            _sanitise(getattr(r, "category", "")),
            _sanitise(getattr(r, "status", "")),
            _sanitise(getattr(r, "reported_to", "")),
            _sanitise(r.created_at.isoformat() if getattr(r, "created_at", None) else ""),
        ])
    return buf.getvalue().encode("utf-8")


def ai_registry_csv(session) -> bytes:
    """Full fleet snapshot — every governed agent. Rec 23."""
    from db import AgentModel  # type: ignore
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "agent_code", "name", "bu", "framework", "endpoint",
        "autonomy_tier", "risk_tier", "eu_ai_act_risk_tier",
        "criticality", "status", "cyber_risk_score",
        "paused_at", "created_at",
    ])
    try:
        rows = (
            session.query(AgentModel)
            .filter(AgentModel.status != "deleted")
            .filter(AgentModel.is_test_agent.is_(False))
            .order_by(AgentModel.created_at.desc())
            .all()
        )
    except Exception:
        rows = []
    for a in rows:
        w.writerow([
            _sanitise(getattr(a, "agent_code", "") or ""),
            _sanitise(getattr(a, "name", "") or ""),
            _sanitise(getattr(a, "bu", "") or ""),
            _sanitise(getattr(a, "framework", "") or ""),
            _sanitise(getattr(a, "endpoint", "") or ""),
            _sanitise(getattr(a, "autonomy_tier", "") or ""),
            _sanitise(getattr(a, "risk_tier", "") or ""),
            _sanitise(getattr(a, "eu_ai_act_risk_tier", "") or ""),
            _sanitise(getattr(a, "criticality", "") or ""),
            _sanitise(getattr(a, "status", "") or ""),
            _sanitise(getattr(a, "cyber_risk_score", "") if getattr(a, "cyber_risk_score", None) is not None else ""),
            _sanitise(a.paused_at.isoformat() if getattr(a, "paused_at", None) else ""),
            _sanitise(a.created_at.isoformat() if getattr(a, "created_at", None) else ""),
        ])
    return buf.getvalue().encode("utf-8")
