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
    "AGENT_KILLED": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["bu_manager", "operator"]},
    "BUDGET_EXCEEDED_200PCT": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["bu_manager"]},
    "UNAUTHORIZED_ACCESS": {"severity": Severity.P2, "sla_minutes": 30, "notify": ["ciso"]},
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


class IncidentManager:
    """Centralized incident detection, classification, and escalation."""

    def __init__(
        self,
        dashboard_url: str = "",
        slack_webhook: str = "",
        teams_webhook: str = "",
        email_recipients: dict[str, list[str]] | None = None,
    ):
        self.dashboard_url = dashboard_url
        self.slack_webhook = slack_webhook
        self.teams_webhook = teams_webhook
        self.email_recipients = email_recipients or {}
        self._incidents: list[Incident] = []

    def report(
        self,
        incident_type: str,
        agent_id: str = "",
        agent_name: str = "",
        bu: str = "",
        details: str = "",
        title: str = "",
    ) -> Incident:
        """Report an incident. Auto-classifies severity and triggers notifications."""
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
            f"agent={agent_name or agent_id} | SLA={rule['sla_minutes']}min | {details[:100]}"
        )

        # Send to dashboard
        self._notify_dashboard(incident)

        # Escalate based on severity
        if incident.severity in ("P1", "P2"):
            self._send_webhook(incident)

        return incident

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

    def _send_webhook(self, incident: Incident):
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
        except Exception as e:
            logger.error(f"[INCIDENT] Webhook notification failed: {e}")
