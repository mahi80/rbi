"""AEGIS Activity Logger — Comprehensive audit trail for every dashboard action.

Every state-changing operation is logged to PostgreSQL with:
  WHO: actor_email, actor_role, actor_ip
  WHAT: action, resource_type, resource_id
  WHEN: timestamp (UTC)
  CONTEXT: details_json, severity, bu

Also outputs structured JSON to stdout for SIEM/ELK/CloudWatch ingestion.

Usage:
    from activity_logger import log_activity
    log_activity(request, "DELETE", "agent", agent_id, severity="CRITICAL")
"""

import json
import logging
import time
from datetime import datetime

logger = logging.getLogger("acp.activity")


def log_activity(
    request=None,
    action: str = "",
    resource_type: str = "",
    resource_id: str = "",
    details: dict | None = None,
    severity: str = "INFO",
    bu: str = "",
    actor_email: str = "",
    actor_role: str = "",
    _db_session=None,
    _ActivityLogModel=None,
):
    """Log an activity to PostgreSQL + structured stdout.

    Args:
        request: FastAPI Request (extracts user session + client IP)
        action: CREATE, UPDATE, DELETE, LOGIN, LOGOUT, KILL, APPROVE, EXPORT, etc.
        resource_type: agent, policy, template, process, approval, license, etc.
        resource_id: The ID of the affected resource
        details: Dict with context (before/after, params)
        severity: INFO, WARNING, CRITICAL
        bu: Business unit context
        actor_email: Override email (if no request)
        actor_role: Override role (if no request)
    """
    # Extract actor from request session
    ip = ""
    if request:
        try:
            user = request.session.get("user", {}) if hasattr(request, "session") else {}
            if not actor_email:
                actor_email = user.get("email", "")
            if not actor_role:
                actor_role = user.get("role", "user")
            ip = request.client.host if request.client else ""
        except Exception:
            pass

    details_str = json.dumps(details or {}, default=str)
    ts = datetime.utcnow()

    # 1. Write to PostgreSQL
    try:
        if _db_session and _ActivityLogModel:
            with _db_session() as s:
                entry = _ActivityLogModel(
                    timestamp=ts,
                    action=action,
                    resource_type=resource_type,
                    resource_id=str(resource_id),
                    actor_email=actor_email,
                    actor_role=actor_role,
                    actor_ip=ip,
                    details_json=details_str,
                    severity=severity,
                    bu=bu,
                )
                s.add(entry)
                s.commit()
    except Exception as e:
        logger.error(f"[ActivityLog] DB write failed: {e}")

    # 2. Structured JSON to stdout (for SIEM/ELK/CloudWatch)
    log_entry = {
        "ts": ts.isoformat() + "Z",
        "svc": "acp-dashboard",
        "action": action,
        "resource": resource_type,
        "resource_id": resource_id,
        "actor": actor_email,
        "role": actor_role,
        "ip": ip,
        "severity": severity,
        "bu": bu,
        "details": details or {},
    }

    level = {"CRITICAL": logging.ERROR, "WARNING": logging.WARNING}.get(severity, logging.INFO)
    logger.log(level, json.dumps(log_entry, default=str))
