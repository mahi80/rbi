"""Q31 Agent Memory Governance — GDPR Article 17 compliance for agent memory.

Tracks data entering agent memory, enforces retention periods, supports
"right to be forgotten" (GDPR Art. 17), and isolates memory per agent/BU.

Usage:
    from acp.controls.memory_governance import MemoryGovernor
    gov = MemoryGovernor(retention_days=90, pii_mode="redact")
    gov.track_store("user_prefs", "PREFERENCES", customer_id="C-1234", bu="wealth")
    expired = gov.check_retention()
    gov.forget("C-1234")  # Right to be forgotten
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Literal

logger = logging.getLogger("acp.memory_governance")


@dataclass
class MemoryEntry:
    """A tracked entry in agent memory."""

    key: str
    data_type: str  # PREFERENCES, CONVERSATION, PII, TRANSACTION, CONTEXT
    customer_id: str = ""
    bu: str = ""
    agent_name: str = ""
    stored_at: float = 0.0
    expires_at: float = 0.0
    classification: str = "INTERNAL"  # PUBLIC, INTERNAL, CONFIDENTIAL, RESTRICTED
    contains_pii: bool = False
    consent_id: str = ""
    size_bytes: int = 0


@dataclass
class MemoryAuditLog:
    """Audit log entry for memory operations."""

    action: str  # STORE, ACCESS, DELETE, FORGET, RETENTION_PURGE
    key: str
    customer_id: str = ""
    bu: str = ""
    agent_name: str = ""
    timestamp: float = 0.0
    reason: str = ""


class MemoryGovernor:
    """GDPR-compliant agent memory governance.

    Features:
        - Track all data entering agent memory with metadata
        - Enforce retention periods per data type
        - Right to be forgotten: purge all data for a customer
        - BU isolation: prevent cross-BU memory access
        - PII mode: block or redact PII before storage
    """

    # Default retention periods by data type (in days)
    DEFAULT_RETENTION = {
        "PREFERENCES": 365,
        "CONVERSATION": 30,
        "PII": 7,
        "TRANSACTION": 90,
        "CONTEXT": 1,
    }

    def __init__(
        self,
        retention_days: int | None = None,
        retention_by_type: dict[str, int] | None = None,
        pii_mode: Literal["block", "redact", "allow"] = "redact",
        isolation_level: Literal["none", "bu", "agent"] = "bu",
    ):
        self.retention_days = retention_days
        self.retention_by_type = retention_by_type or self.DEFAULT_RETENTION
        self.pii_mode = pii_mode
        self.isolation_level = isolation_level
        self._entries: dict[str, MemoryEntry] = {}
        self._audit_log: list[MemoryAuditLog] = []

    def track_store(
        self,
        key: str,
        data_type: str,
        customer_id: str = "",
        bu: str = "",
        agent_name: str = "",
        classification: str = "INTERNAL",
        contains_pii: bool = False,
        consent_id: str = "",
        size_bytes: int = 0,
    ) -> MemoryEntry:
        """Track data being stored in agent memory.

        Args:
            key: Unique key for the memory entry.
            data_type: Category of data (PREFERENCES, CONVERSATION, PII, etc.).
            customer_id: Customer identifier for GDPR compliance.
            bu: Business unit that owns this data.

        Returns:
            The tracked MemoryEntry.

        Raises:
            MemoryPIIBlocked: If PII is detected and pii_mode is "block".
        """
        if contains_pii and self.pii_mode == "block":
            raise MemoryPIIBlocked(
                f"[ACP-Q31] PII_BLOCKED: Cannot store PII in agent memory "
                f"(key={key}, customer={customer_id}). pii_mode=block"
            )

        now = time.time()
        retention = self.retention_days or self.retention_by_type.get(data_type, 30)
        expires_at = now + (retention * 86400)

        entry = MemoryEntry(
            key=key,
            data_type=data_type,
            customer_id=customer_id,
            bu=bu,
            agent_name=agent_name,
            stored_at=now,
            expires_at=expires_at,
            classification=classification,
            contains_pii=contains_pii,
            consent_id=consent_id,
            size_bytes=size_bytes,
        )
        self._entries[key] = entry

        self._audit_log.append(MemoryAuditLog(
            action="STORE", key=key, customer_id=customer_id,
            bu=bu, agent_name=agent_name, timestamp=now,
            reason=f"retention={retention}d, pii={contains_pii}",
        ))

        logger.info(
            f"[Q31] MEMORY_STORE: key={key} type={data_type} customer={customer_id} "
            f"bu={bu} expires_in={retention}d pii={contains_pii}"
        )
        return entry

    def check_retention(self) -> list[MemoryEntry]:
        """Check for expired entries that should be purged.

        Returns:
            List of expired MemoryEntry objects.
        """
        now = time.time()
        expired = [e for e in self._entries.values() if e.expires_at <= now]
        if expired:
            logger.warning(
                f"[Q31] RETENTION: {len(expired)} entries expired and due for purge",
                extra={"event": "control_fired", "acp_control_q": "Q31",
                       "acp_action": "retention_purge_pending",
                       "acp_expired_count": len(expired)},
            )
        return expired

    def purge_expired(self) -> int:
        """Purge all expired entries. Returns count of purged entries."""
        expired = self.check_retention()
        for entry in expired:
            self._audit_log.append(MemoryAuditLog(
                action="RETENTION_PURGE", key=entry.key,
                customer_id=entry.customer_id, bu=entry.bu,
                timestamp=time.time(), reason="Retention period expired",
            ))
            del self._entries[entry.key]
        return len(expired)

    def forget(self, customer_id: str) -> int:
        """GDPR Article 17 — Right to be forgotten.

        Purges ALL memory entries for a given customer across all agents/BUs.

        Returns:
            Count of entries purged.
        """
        keys_to_delete = [
            key for key, entry in self._entries.items()
            if entry.customer_id == customer_id
        ]

        for key in keys_to_delete:
            self._audit_log.append(MemoryAuditLog(
                action="FORGET", key=key, customer_id=customer_id,
                timestamp=time.time(), reason="GDPR Article 17 — Right to be forgotten",
            ))
            del self._entries[key]

        logger.info(
            f"[Q31] FORGET: Purged {len(keys_to_delete)} entries for customer={customer_id}",
            extra={"event": "control_action", "acp_control_q": "Q31",
                   "acp_action": "gdpr_forget",
                   "acp_customer_id": customer_id,
                   "acp_purged_count": len(keys_to_delete)},
        )
        return len(keys_to_delete)

    def check_isolation(self, source_bu: str, target_bu: str) -> bool:
        """Check if cross-BU memory access is allowed.

        Returns:
            True if access is allowed, False if blocked.
        """
        if self.isolation_level == "none":
            return True
        if self.isolation_level in ("bu", "agent"):
            if source_bu != target_bu:
                logger.warning(
                    f"[Q31] ISOLATION_BLOCKED: {source_bu} cannot access {target_bu} memory "
                    f"(isolation_level={self.isolation_level})"
                )
                return False
        return True

    def get_customer_entries(self, customer_id: str) -> list[MemoryEntry]:
        """GDPR Article 15 — Right of access. List all entries for a customer."""
        return [e for e in self._entries.values() if e.customer_id == customer_id]

    def get_audit_log(self, customer_id: str = "", limit: int = 100) -> list[MemoryAuditLog]:
        """Get audit trail for compliance reporting."""
        logs = self._audit_log
        if customer_id:
            logs = [l for l in logs if l.customer_id == customer_id]
        return logs[-limit:]

    @property
    def total_entries(self) -> int:
        return len(self._entries)

    @property
    def pii_entries(self) -> int:
        return sum(1 for e in self._entries.values() if e.contains_pii)


class MemoryPIIBlocked(Exception):
    """Raised when PII storage is blocked by memory governance policy."""
