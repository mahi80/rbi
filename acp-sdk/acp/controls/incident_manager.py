"""Q27 Incident Escalation Engine — Auto-detect, classify, and escalate AI incidents.

Severity levels:
    P1 (CRITICAL): CISO + DPO notified within 5 minutes (PII leak, data breach)
    P2 (HIGH): BU Manager notified within 30 minutes (budget exceeded, agent killed)
    P3 (MEDIUM): Operator notified within 4 hours (SLA breach, policy violation)
    P4 (LOW): Dashboard only (informational, logged)

Usage:
    from acp.controls.incident_manager import IncidentManager
    mgr = IncidentManager(webhook_url="https://hooks.slack.com/...")
    mgr.report("PII_LEAK", agent_id="agent_123", details="Aadhaar detected in output")
"""

import time
import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Literal
from enum import Enum

logger = logging.getLogger("acp.incident")


class Severity(str, Enum):
    P1 = "P1"  # CRITICAL — CISO + DPO, 5min SLA
    P2 = "P2"  # HIGH — BU Manager, 30min SLA
    P3 = "P3"  # MEDIUM — Operator, 4hr SLA
    P4 = "P4"  # LOW — Dashboard only


# Incident type → auto-classification
INCIDENT_RULES = {
    "PII_LEAK": {"severity": Severity.P1, "sla_minutes": 5, "notify": ["ciso", "dpo"]},
    "DATA_BREACH": {"severity": Severity.P1, "sla_minutes": 5, "notify": ["ciso", "dpo", "legal"]},
    "DATA_RESIDENCY_VIOLATION": {"severity": Severity.P1, "sla_minutes": 5, "notify": ["ciso", "dpo"]},
    # Q37 (acp-sdk 0.8.1)
    "AGENT_INFRA_ATTACK": {"severity": Severity.P1, "sla_minutes": 5, "notify": ["ciso", "security_team"]},
    "AGENT_KILLED": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["bu_manager", "operator"]},
    "BUDGET_EXCEEDED_200PCT": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["bu_manager"]},
    "UNAUTHORIZED_ACCESS": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["ciso"]},
    "MCP_SERVER_UNTRUSTED": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["ciso", "security_team"]},
    "MCP_MANIFEST_DRIFT": {"severity": Severity.P3, "sla_minutes": 240, "notify": ["security_team", "operator"]},
    "SLA_BREACH_5X": {"severity": Severity.P3, "sla_minutes": 240, "notify": ["operator"]},
    "CONTENT_POLICY_VIOLATION": {"severity": Severity.P3, "sla_minutes": 240, "notify": ["compliance"]},
    "BIAS_DETECTED": {"severity": Severity.P3, "sla_minutes": 240, "notify": ["compliance", "dpo"]},
    "LOOP_GUARD_TRIGGERED": {"severity": Severity.P3, "sla_minutes": 240, "notify": ["operator"]},
    "MODEL_DRIFT": {"severity": Severity.P4, "sla_minutes": 1440, "notify": []},
    "EVALUATION_FAILED": {"severity": Severity.P4, "sla_minutes": 1440, "notify": []},
}


@dataclass
class Incident:
    id: str = ""
    incident_type: str = ""
    severity: str = "P4"
    agent_id: str = ""
    agent_name: str = ""
    bu: str = ""
    title: str = ""
    details: str = ""
    status: str = "OPEN"  # OPEN, ACKNOWLEDGED, INVESTIGATING, RESOLVED, CLOSED
    assigned_to: str = ""
    sla_target_minutes: int = 1440
    created_at: float = 0.0
    acknowledged_at: float = 0.0
    resolved_at: float = 0.0
    resolution_notes: str = ""
    notify_channels: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def sla_remaining_seconds(self) -> float:
        if self.status in ("RESOLVED", "CLOSED"):
            return 0
        elapsed = time.time() - self.created_at
        return max(0, (self.sla_target_minutes * 60) - elapsed)

    @property
    def sla_breached(self) -> bool:
        return self.sla_remaining_seconds <= 0 and self.status not in ("RESOLVED", "CLOSED")

    @property
    def mttr_seconds(self) -> float | None:
        if self.resolved_at and self.created_at:
            return self.resolved_at - self.created_at
        return None


# CERT-In (India Computer Emergency Response Team) broad categorisation
# for the April 2022 incident-reporting directive. Maps ACP's internal
# incident_type strings to the nearest CERT-In reporting category so the
# outbound webhook payload lands in the right bucket on the regulator side.
_CERTIN_CATEGORY_MAP = {
    "PII_LEAK": "unauthorised_data_disclosure",
    "DATA_BREACH": "data_breach",
    "DATA_RESIDENCY_VIOLATION": "data_breach",
    "UNAUTHORIZED_ACCESS": "unauthorised_access",
    "INJECTION": "unauthorised_access",
    "PRIVILEGE_ESCALATION": "unauthorised_access",
    "MCP_SERVER_UNTRUSTED": "unauthorised_access",
    "MCP_MANIFEST_DRIFT": "advisory",
    "MALWARE_DETECTED": "malicious_code",
    "RANSOMWARE": "malicious_code",
    "BUDGET_EXCEEDED_200PCT": "system_abuse",
    "ABNORMAL_TRAFFIC": "system_abuse",
    "SLA_VIOLATION": "service_degradation",
    "DRIFT_DETECTED": "advisory",
}


def _certin_category(incident_type: str) -> str:
    """Map an ACP incident_type to a CERT-In reporting category string."""
    return _CERTIN_CATEGORY_MAP.get(incident_type, "other")


class IncidentManager:
    """Centralized incident detection, classification, and escalation.

    v2 (2026-04-22): promoted from observer to enforcer.

    New behaviour:
      - Every report() emits a guard-bus audit row so the dashboard Audit
        page carries one entry per incident (previously only the
        IncidentModel table had it).
      - check_sla_and_reescalate() auto-pages a second time when a P1/P2
        incident stays Open past its SLA. Call on a timer (e.g. once a
        minute) from the host app or an APScheduler job.
      - report_from_exception() helper auto-creates incidents for the
        well-known control violations (PIIViolation, FairnessViolation,
        DataResidencyException, LoopViolation) — lets Q14/Q25/Q26/Q29
        create P1/P2 pages without every control knowing about
        IncidentManager.
    """

    def __init__(
        self,
        dashboard_url: str = "",
        slack_webhook: str = "",
        teams_webhook: str = "",
        email_recipients: dict[str, list[str]] | None = None,
        certin_webhook: str = "",
        *,
        guard: object | None = None,
    ):
        self.dashboard_url = dashboard_url
        self.slack_webhook = slack_webhook
        self.teams_webhook = teams_webhook
        self.email_recipients = email_recipients or {}
        # CERT-In 6-hour incident reporting endpoint (India-specific).
        # Customers typically set this to a webhook on their SOAR/SIEM or
        # an email-gateway that fans out to certin-incident@cert-in.org.in
        # per the April 2022 CERT-In directive. Reads from env var when
        # constructor arg is empty, so onboarding can toggle it per-agent.
        import os as _os
        self.certin_webhook = certin_webhook or _os.environ.get("ACP_CERTIN_WEBHOOK", "")
        self.guard = guard
        self._incidents: list[Incident] = []
        # Tracks which incidents have been re-escalated so we don't re-page
        # on every timer tick after the first breach.
        self._reescalated: set[str] = set()

    def _emit(self, incident: "Incident", action: str = "report") -> None:
        """Fire a guard-bus audit row so every incident lands in audit_log."""
        try:
            from ..observability._audit_emit import emit_tool_audit
            emit_tool_audit(
                self.guard,
                tool_name=f"q27_incident.{action}",
                args={
                    "incident_type": incident.incident_type,
                    "severity": incident.severity,
                    "agent_id": incident.agent_id,
                    "bu": incident.bu,
                    "sla_minutes": incident.sla_target_minutes,
                },
                result={
                    "id": incident.id,
                    "notify_channels": incident.notify_channels,
                    "status": incident.status,
                },
                success=(incident.severity not in ("P1", "P2")),
                span_type="control_decision",
                framework="",
                error=incident.details[:500] if incident.severity in ("P1", "P2") else None,
                extra_metadata={"acp_control_q": "Q27"},
            )
        except Exception:
            pass  # telemetry must never break the escalation path

    def report(
        self,
        incident_type: str,
        agent_id: str = "",
        agent_name: str = "",
        bu: str = "",
        details: str = "",
        title: str = "",
    ) -> Incident:
        """Report an incident. Auto-classifies severity, emits audit, pages P1/P2."""
        rule = INCIDENT_RULES.get(incident_type, {"severity": Severity.P4, "sla_minutes": 1440, "notify": []})

        incident = Incident(
            id=f"INC-{int(time.time())}-{len(self._incidents)}",
            incident_type=incident_type,
            severity=rule["severity"].value if isinstance(rule["severity"], Severity) else rule["severity"],
            agent_id=agent_id,
            agent_name=agent_name,
            bu=bu,
            title=title or f"{incident_type} on {agent_name or agent_id}",
            details=details,
            sla_target_minutes=rule["sla_minutes"],
            created_at=time.time(),
            notify_channels=rule["notify"],
        )

        self._incidents.append(incident)
        logger.warning(
            f"[INCIDENT] {incident.severity} | {incident.incident_type} | "
            f"agent={agent_name or agent_id} | SLA={rule['sla_minutes']}min | {details[:100]}",
            extra={"event": "control_fired", "acp_control_q": "Q27",
                   "acp_incident_severity": incident.severity,
                   "acp_incident_type": incident.incident_type},
        )

        # Standard event bus — gets the incident into audit_log via /api/audit/batch.
        self._emit(incident, action="report")
        # Dashboard's /api/incidents table for the Incidents page.
        self._notify_dashboard(incident)
        # Escalate based on severity.
        if incident.severity in ("P1", "P2"):
            self._send_webhook(incident)

        return incident

    # ── Auto-wiring helpers (new in v2) ────────────────────────

    # Map well-known exception class names to incident_type keys. Matching by
    # class-name string keeps this module decoupled from concrete exception
    # imports (which live in other control modules).
    _EXCEPTION_TO_INCIDENT = {
        "PIIViolation": "PII_LEAK",
        "FairnessViolation": "BIAS_DETECTED",
        "DataResidencyException": "DATA_RESIDENCY_VIOLATION",
        "InfraGuardException": "AGENT_INFRA_ATTACK",
        "LoopViolation": "LOOP_GUARD_TRIGGERED",
        "DeadManSwitchTriggered": "LOOP_GUARD_TRIGGERED",
        "ContentPolicyViolation": "CONTENT_POLICY_VIOLATION",
    }

    def report_from_exception(
        self,
        exc: BaseException,
        agent_id: str = "",
        agent_name: str = "",
        bu: str = "",
    ) -> Incident | None:
        """Auto-create an incident from a known control-violation exception.

        Returns None if the exception type isn't in the mapping — caller can
        then decide whether to report it as a generic UNKNOWN_VIOLATION.
        """
        cls = type(exc).__name__
        inc_type = self._EXCEPTION_TO_INCIDENT.get(cls)
        if not inc_type:
            return None
        return self.report(
            inc_type,
            agent_id=agent_id,
            agent_name=agent_name,
            bu=bu,
            details=str(exc)[:500],
            title=f"{cls}: {str(exc)[:80]}",
        )

    def check_sla_and_reescalate(self) -> int:
        """Scan open incidents, re-page any that have breached SLA.

        Designed to be called on a timer (every 1-5 minutes). Returns the
        number of re-escalations this tick. Prevents pager fatigue by only
        re-paging ONCE per incident — if it's still open after that, it's
        a human problem, not a notification problem.
        """
        reescalated = 0
        for i in self.get_open_incidents():
            if not i.sla_breached:
                continue
            if i.id in self._reescalated:
                continue
            if i.severity not in ("P1", "P2"):
                continue
            logger.error(
                f"[INCIDENT] SLA BREACHED — re-escalating {i.id} ({i.incident_type}, "
                f"{i.severity}, age={time.time() - i.created_at:.0f}s)",
                extra={"event": "control_fired", "acp_control_q": "Q27",
                       "acp_sla_breach": True,
                       "acp_incident_id": i.id,
                       "acp_incident_severity": i.severity},
            )
            self._send_webhook(i)
            self._emit(i, action="sla_breach_reescalate")
            self._reescalated.add(i.id)
            reescalated += 1
        return reescalated

    def get_open_incidents(self) -> list[Incident]:
        return [i for i in self._incidents if i.status in ("OPEN", "ACKNOWLEDGED", "INVESTIGATING")]

    def get_sla_breached(self) -> list[Incident]:
        return [i for i in self._incidents if i.sla_breached]

    def acknowledge(self, incident_id: str, by: str = "") -> bool:
        for i in self._incidents:
            if i.id == incident_id:
                i.status = "ACKNOWLEDGED"
                i.acknowledged_at = time.time()
                i.assigned_to = by
                return True
        return False

    def resolve(self, incident_id: str, notes: str = "") -> bool:
        for i in self._incidents:
            if i.id == incident_id:
                i.status = "RESOLVED"
                i.resolved_at = time.time()
                i.resolution_notes = notes
                return True
        return False

    def get_mttr_stats(self) -> dict:
        """Mean Time To Resolve by severity."""
        by_sev: dict[str, list[float]] = {}
        for i in self._incidents:
            if i.mttr_seconds is not None:
                by_sev.setdefault(i.severity, []).append(i.mttr_seconds)
        return {sev: sum(times) / len(times) for sev, times in by_sev.items()} if by_sev else {}

    def _notify_dashboard(self, incident: Incident):
        """Send incident to ACP dashboard via API."""
        if not self.dashboard_url:
            return
        try:
            import httpx
            httpx.post(
                f"{self.dashboard_url}/api/incidents",
                json=incident.to_dict(),
                timeout=5,
            )
        except Exception as e:
            logger.error(f"[INCIDENT] Dashboard notification failed: {e}")

    def _send_webhook(self, incident: Incident):  # noqa: C901
        """Send to Slack/Teams webhook for P1/P2 incidents."""
        emoji = {"P1": "🚨", "P2": "⚠️", "P3": "📋", "P4": "ℹ️"}.get(incident.severity, "")
        text = (
            f"{emoji} *{incident.severity} Incident: {incident.title}*\n"
            f"Type: {incident.incident_type}\n"
            f"Agent: {incident.agent_name or incident.agent_id}\n"
            f"BU: {incident.bu}\n"
            f"Details: {incident.details[:200]}\n"
            f"SLA: {incident.sla_target_minutes} minutes\n"
            f"Dashboard: {self.dashboard_url}/incidents"
        )

        try:
            import httpx
            if self.slack_webhook:
                httpx.post(self.slack_webhook, json={"text": text}, timeout=5)
            if self.teams_webhook:
                httpx.post(self.teams_webhook, json={"text": text}, timeout=5)
            # CERT-In 6-hour directive (India CERT-In April 2022): any P1 or
            # P2 cyber incident affecting a regulated entity must be reported
            # to CERT-In within 6 hours of awareness. We post a structured
            # payload; customer webhook is expected to route to their actual
            # CERT-In submission channel (SMTP gateway, SOAR, portal-bot).
            if self.certin_webhook:
                certin_payload = {
                    "report_type": "cert_in_cyber_incident",
                    "entity_type": "regulated_entity",
                    "incident_id": incident.id,
                    "severity": incident.severity,
                    "incident_category": _certin_category(incident.incident_type),
                    "incident_type": incident.incident_type,
                    "title": incident.title,
                    "description": incident.details,
                    "detected_at_utc": incident.created_at,
                    "sla_hours_to_report": 6,
                    "agent": {
                        "id": incident.agent_id,
                        "name": incident.agent_name,
                        "business_unit": incident.bu,
                    },
                    "dashboard_link": f"{self.dashboard_url}/incidents" if self.dashboard_url else "",
                    "notify_channels": incident.notify_channels,
                }
                httpx.post(self.certin_webhook, json=certin_payload, timeout=5)
                logger.info(
                    f"[INCIDENT] CERT-In webhook dispatched for {incident.id} "
                    f"({incident.severity}/{incident.incident_type})",
                    extra={"event": "certin_dispatched", "acp_control_q": "Q27",
                           "acp_incident_id": incident.id},
                )
        except Exception as e:
            logger.error(f"[INCIDENT] Webhook notification failed: {e}")
