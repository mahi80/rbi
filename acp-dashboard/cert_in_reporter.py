"""CERT-In auto-reporting hook — Day 2 of the FM Sitharaman work stream.

Closes the "act" half of the FM's "identify and act" by dispatching
material incidents (P1/P2) to a configurable regulator webhook URL.
RBI Rec 19 requires 6-hour reporting on material incidents; this
module makes that automatic.

Design choices:

  1. **Webhook URL is configurable, not hard-coded**. Indian banks
     integrate with CERT-In via their own internal gateway / SIEM /
     SOAR — we don't know what each one looks like. ``ACP_CERT_IN_WEBHOOK_URL``
     env var holds the destination. When empty, dispatch is recorded
     as ``skipped_no_webhook`` and the operator knows manual reporting
     is required.

  2. **Severity threshold is configurable**. ``ACP_CERT_IN_SEVERITY_THRESHOLD``
     defaults to "P2" — both P1 and P2 incidents dispatch. Operators
     who want to dispatch on P3 too can set the env to "P3".

  3. **URL is hashed in the audit row**, not stored raw. Webhook URLs
     may carry secret tokens; we audit the destination identity
     without leaking the credential. Audit row carries
     ``webhook_hash = sha256(url)[:32]``.

  4. **No retries on failure** — the audit row records the failure;
     operator decides whether to retry via the manual endpoint
     ``POST /api/incidents/{id}/report-cert-in``. Retries via
     scheduler are a future enhancement (would deduplicate against
     existing successful rows).

  5. **Sync, with a tight timeout**. We block the incident-creation
     response by ~3-5s in the worst case — acceptable trade for
     deterministic ordering (operator sees "incident created + report
     dispatched" or "incident created + dispatch failed" atomically).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime
from typing import Any

logger = logging.getLogger("acp.cert_in_reporter")


# ── Severity ladder (matches IncidentModel.severity) ──
_SEVERITY_RANK = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}


def _severity_threshold() -> int:
    """Resolve env-configured threshold to a rank int. Defaults to P2."""
    raw = (os.environ.get("ACP_CERT_IN_SEVERITY_THRESHOLD") or "P2").upper()
    return _SEVERITY_RANK.get(raw, 2)


def _webhook_url() -> str | None:
    """Returns None when not configured. Whitespace-stripped."""
    url = (os.environ.get("ACP_CERT_IN_WEBHOOK_URL") or "").strip()
    return url or None


def _hash_url(url: str) -> str:
    """SHA-256 truncated for the audit row."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]


def format_payload(
    incident: dict[str, Any],
    *,
    organization_name: str = "Organisation",
) -> dict[str, Any]:
    """Format an IncidentModel.to_dict() as a CERT-In structured submission.

    Schema is regulator-agnostic — banks point ACP at their own gateway,
    and that gateway maps these fields to CERT-In's incident-reporting
    form. The shape is documented so operators can build one mapper and
    reuse it across banks.
    """
    return {
        "schema_version": "1.0",
        "submitted_by": "ACP Governance Platform",
        "organization_name": organization_name,
        "incident_id": incident.get("id"),
        "incident_type": incident.get("incident_type"),
        "severity": incident.get("severity"),
        "title": incident.get("title", "")[:512],
        "details": incident.get("details", "")[:4096],
        "agent_id": incident.get("agent_id"),
        "agent_name": incident.get("agent_name"),
        "business_unit": incident.get("bu"),
        "status": incident.get("status"),
        "occurred_at": incident.get("created_at"),
        "submitted_at": datetime.utcnow().isoformat() + "Z",
        # Regulator hints — receiving gateway can fan out to the right
        # destination forms based on these.
        "regulatory_context": {
            "rbi_free_ai_rec": "19",          # cybersecurity
            "rbi_incident_reporting_rec": "22",
            "cert_in_directive": "2022-04-28-CERT-In-Directions",
            "expected_dispatch_within_hours": 6,
        },
    }


def dispatch_to_webhook(
    payload: dict[str, Any],
    webhook_url: str,
    *,
    timeout_seconds: float = 5.0,
) -> tuple[int | None, str, str | None]:
    """POST the payload to the webhook. Returns (http_status, body_excerpt, error_excerpt).

    On network error, http_status is None and error_excerpt holds the
    exception class + message. Body is truncated to 1024 chars to keep
    the audit row small.
    """
    try:
        import requests  # type: ignore
    except ImportError:
        return None, "", "requests_not_installed"

    try:
        resp = requests.post(
            webhook_url,
            json=payload,
            timeout=timeout_seconds,
            headers={"Content-Type": "application/json",
                     "User-Agent": "ACP-Governance-Platform/1.0"},
        )
        body_excerpt = (resp.text or "")[:1024]
        return resp.status_code, body_excerpt, None
    except Exception as exc:  # noqa: BLE001 — defensive
        return None, "", f"{type(exc).__name__}: {str(exc)[:512]}"


def report_incident(
    session,
    incident_id: str,
    *,
    dispatched_by: str = "system",
    organization_name: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Dispatch one incident to CERT-In (or the configured regulator).

    Records an audit row in ``incident_reports`` for every attempt.

    Args:
      session: SQLAlchemy session (caller manages lifecycle).
      incident_id: IncidentModel.id to dispatch.
      dispatched_by: actor email or "system" (auto-trigger).
      organization_name: included in the payload; falls back to
                         enterprise config or "[Organisation]".
      force: when True, dispatch even if severity is below threshold
             (useful for the manual ``POST .../report-cert-in`` endpoint
             so an operator can over-ride the threshold).

    Returns:
      dict with keys: status, http_status, audit_row_id, regulator.

    The function never raises — failures are recorded as audit rows
    with status="failed" and the exception in error_excerpt. Caller
    can read the return dict to decide on UI feedback.
    """
    # Resolve organisation name from enterprise config if not passed
    if organization_name is None:
        organization_name = _resolve_org_name(session)

    # Fetch the incident
    from db import IncidentModel, IncidentReportModel
    inc = session.query(IncidentModel).filter_by(id=incident_id).first()
    if inc is None:
        return {
            "status": "incident_not_found",
            "http_status": None,
            "audit_row_id": None,
            "regulator": "cert_in",
        }

    inc_dict = inc.to_dict() if hasattr(inc, "to_dict") else {
        "id": inc.id,
        "incident_type": inc.incident_type,
        "severity": inc.severity,
        "title": inc.title,
        "details": inc.details,
        "agent_id": inc.agent_id,
        "agent_name": inc.agent_name,
        "bu": inc.bu,
        "status": inc.status,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
    }

    payload = format_payload(inc_dict, organization_name=organization_name)
    payload_json = json.dumps(payload, default=str)[:8192]

    # ── Threshold check ──
    sev_rank = _SEVERITY_RANK.get(inc.severity or "P4", 4)
    if not force and sev_rank > _severity_threshold():
        row = IncidentReportModel(
            incident_id=incident_id,
            regulator="cert_in",
            webhook_hash=None,
            status="skipped_below_threshold",
            payload_json=payload_json,
            dispatched_by=dispatched_by,
        )
        session.add(row)
        session.commit()
        return {
            "status": "skipped_below_threshold",
            "http_status": None,
            "audit_row_id": row.id,
            "regulator": "cert_in",
        }

    # ── Webhook configured? ──
    url = _webhook_url()
    if not url:
        row = IncidentReportModel(
            incident_id=incident_id,
            regulator="cert_in",
            webhook_hash=None,
            status="skipped_no_webhook",
            payload_json=payload_json,
            error_excerpt="ACP_CERT_IN_WEBHOOK_URL not configured. Manual "
                          "reporting required.",
            dispatched_by=dispatched_by,
        )
        session.add(row)
        session.commit()
        return {
            "status": "skipped_no_webhook",
            "http_status": None,
            "audit_row_id": row.id,
            "regulator": "cert_in",
        }

    # ── Dispatch ──
    http_status, body_excerpt, error_excerpt = dispatch_to_webhook(payload, url)
    success = http_status is not None and 200 <= http_status < 300

    row = IncidentReportModel(
        incident_id=incident_id,
        regulator="cert_in",
        webhook_hash=_hash_url(url),
        status="success" if success else "failed",
        http_status=http_status,
        response_excerpt=body_excerpt or None,
        payload_json=payload_json,
        error_excerpt=error_excerpt,
        dispatched_by=dispatched_by,
    )
    session.add(row)
    session.commit()
    return {
        "status": "success" if success else "failed",
        "http_status": http_status,
        "audit_row_id": row.id,
        "regulator": "cert_in",
    }


def _resolve_org_name(session) -> str:
    """Pull organization_name from enterprise config — same source as
    the RBI pack uses, for consistency."""
    try:
        from db import NotificationConfigModel
        cfg = (
            session.query(NotificationConfigModel)
            .filter_by(id="enterprise_config")
            .first()
        )
        if cfg and cfg.slack_webhook_url:
            data = json.loads(cfg.slack_webhook_url)
            name = data.get("organization_name")
            if name:
                return str(name)
    except Exception:
        pass
    return "[Organisation]"


def report_history_for_incident(session, incident_id: str) -> list[dict[str, Any]]:
    """Return the dispatch history for one incident — all attempts."""
    from db import IncidentReportModel
    rows = (
        session.query(IncidentReportModel)
        .filter(IncidentReportModel.incident_id == incident_id)
        .order_by(IncidentReportModel.dispatched_at.desc())
        .limit(50)
        .all()
    )
    return [r.to_dict() for r in rows]
