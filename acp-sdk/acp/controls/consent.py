"""Q19: User Consent — Granular permissions, time-limited, audit trail."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.consent")


@dataclass
class ConsentRecord:
    """A user consent record."""

    user_id: str
    consent_type: str  # data_storage, decision_making, profiling
    granted: bool
    granted_at: float = field(default_factory=time.time)
    expires_at: float | None = None
    revoked_at: float | None = None

    @property
    def is_valid(self) -> bool:
        if not self.granted:
            return False
        if self.revoked_at:
            return False
        if self.expires_at and time.time() > self.expires_at:
            return False
        return True


class ConsentManager:
    """Manages user consent with granular permissions.

    Usage:
        manager = ConsentManager(expiry_days=365)
        manager.grant("user1", "data_storage")
        manager.check("user1", "data_storage")  # True
        manager.revoke("user1", "data_storage")
    """

    def __init__(self, expiry_days: int = 365):
        self.expiry_days = expiry_days
        self._records: list[ConsentRecord] = []

    def grant(self, user_id: str, consent_type: str, expiry_days: int | None = None) -> ConsentRecord:
        """Grant consent for a user."""
        days = expiry_days or self.expiry_days
        record = ConsentRecord(
            user_id=user_id,
            consent_type=consent_type,
            granted=True,
            expires_at=time.time() + (days * 86400),
        )
        self._records.append(record)
        logger.info(
            f"[Q19] Consent granted: {user_id} / {consent_type}",
            extra={"event": "control_action", "acp_control_q": "Q19",
                   "acp_action": "grant", "acp_user_id": user_id,
                   "acp_consent_type": consent_type},
        )
        return record

    def revoke(self, user_id: str, consent_type: str) -> None:
        """Revoke consent for a user."""
        for r in self._records:
            if r.user_id == user_id and r.consent_type == consent_type and r.is_valid:
                r.revoked_at = time.time()
                logger.info(
                    f"[Q19] Consent revoked: {user_id} / {consent_type}",
                    extra={"event": "control_action", "acp_control_q": "Q19",
                           "acp_action": "revoke", "acp_user_id": user_id,
                           "acp_consent_type": consent_type},
                )

    def check(self, user_id: str, consent_type: str) -> bool:
        """Check if user has valid consent."""
        for r in reversed(self._records):
            if r.user_id == user_id and r.consent_type == consent_type:
                return r.is_valid
        return False

    def require(self, user_id: str, consent_type: str) -> None:
        """Require consent — raises if not granted."""
        if not self.check(user_id, consent_type):
            raise ConsentRequired(
                f"User '{user_id}' has not consented to '{consent_type}'"
            )

    def get_user_consents(self, user_id: str) -> list[dict[str, Any]]:
        return [
            {"type": r.consent_type, "valid": r.is_valid, "granted_at": r.granted_at}
            for r in self._records if r.user_id == user_id
        ]


class ConsentRequired(Exception):
    """Raised when required consent is missing."""


# ── RBI Consumer Protection Extensions (Rec 18) ──────────


@dataclass
class ConsumerComplaint:
    """A consumer complaint about an AI-driven decision."""

    complaint_id: str
    customer_id: str
    agent_id: str
    decision_id: str
    complaint_type: str  # ai_decision_dispute, data_privacy, bias, service_disruption, opt_out
    description: str
    status: str = "open"  # open, investigating, resolved, escalated
    submitted_at: float = field(default_factory=time.time)
    resolved_at: float | None = None
    resolution: str = ""


class ConsumerProtection:
    """RBI Rec 18 — AI interaction disclosure, complaint tracking, opt-out.

    Usage:
        cp = ConsumerProtection(organization="SBI", service_name="NiveshJAI")
        disclosure = cp.generate_ai_disclosure()
        cp.track_complaint("cust_123", "agent_xyz", "decision_001", "bias", "I was unfairly denied")
        cp.opt_out("cust_123", "credit_scoring")
    """

    def __init__(self, organization: str = "", service_name: str = ""):
        self.organization = organization
        self.service_name = service_name
        self._complaints: list[ConsumerComplaint] = []
        self._opt_outs: dict[str, list[str]] = {}  # customer_id → [service1, service2]
        self._disclosure_acks: dict[str, float] = {}  # customer_id → ack_timestamp

    def generate_ai_disclosure(self) -> dict[str, str]:
        """Generate customer-facing AI disclosure notice (Rec 18.1)."""
        return {
            "title": "AI System Disclosure Notice",
            "organization": self.organization,
            "service": self.service_name,
            "message": (
                f"This service uses artificial intelligence to assist in processing your request. "
                f"AI-driven recommendations are subject to human review. You have the right to: "
                f"(1) request a human review of any AI-driven decision, "
                f"(2) opt out of AI-driven processing, "
                f"(3) file a complaint about AI decisions. "
                f"For grievances, contact our designated Nodal Officer or the Banking Ombudsman."
            ),
            "opt_out_available": "true",
            "grievance_contact": f"nodal.officer@{self.organization.lower().replace(' ', '')}.com",
        }

    def acknowledge_disclosure(self, customer_id: str) -> None:
        """Record customer acknowledgement of AI disclosure (Rec 18.1)."""
        self._disclosure_acks[customer_id] = time.time()
        logger.info(f"[Rec18] Disclosure acknowledged: {customer_id}")

    def track_complaint(
        self, customer_id: str, agent_id: str, decision_id: str,
        complaint_type: str, description: str,
    ) -> ConsumerComplaint:
        """Log a consumer complaint about an AI decision (Rec 18.2)."""
        complaint = ConsumerComplaint(
            complaint_id=f"comp_{len(self._complaints)+1:04d}",
            customer_id=customer_id,
            agent_id=agent_id,
            decision_id=decision_id,
            complaint_type=complaint_type,
            description=description,
        )
        self._complaints.append(complaint)
        logger.warning(f"[Rec18] Complaint filed: {complaint.complaint_id} by {customer_id} re {agent_id}")
        return complaint

    def resolve_complaint(self, complaint_id: str, resolution: str) -> None:
        """Resolve a consumer complaint (Rec 18.3)."""
        for c in self._complaints:
            if c.complaint_id == complaint_id:
                c.status = "resolved"
                c.resolved_at = time.time()
                c.resolution = resolution
                logger.info(f"[Rec18] Complaint resolved: {complaint_id}")
                return

    def opt_out(self, customer_id: str, service: str) -> None:
        """Record customer opt-out from AI-driven service (Rec 25.5)."""
        if customer_id not in self._opt_outs:
            self._opt_outs[customer_id] = []
        if service not in self._opt_outs[customer_id]:
            self._opt_outs[customer_id].append(service)
        logger.info(f"[Rec18] Opt-out recorded: {customer_id} from {service}")

    def is_opted_out(self, customer_id: str, service: str) -> bool:
        """Check if customer has opted out of a service."""
        return service in self._opt_outs.get(customer_id, [])

    def get_complaints(self, customer_id: str | None = None) -> list[dict[str, Any]]:
        """Get complaints, optionally filtered by customer."""
        complaints = self._complaints
        if customer_id:
            complaints = [c for c in complaints if c.customer_id == customer_id]
        return [
            {
                "complaint_id": c.complaint_id, "customer_id": c.customer_id,
                "agent_id": c.agent_id, "type": c.complaint_type,
                "status": c.status, "submitted_at": c.submitted_at,
            }
            for c in complaints
        ]
