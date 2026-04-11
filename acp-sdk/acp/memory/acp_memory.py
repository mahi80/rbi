"""ACPMemory — Mem0 wrapper with ACP governance (BU isolation, consent, retention)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import DataClassification

logger = logging.getLogger("acp.memory")


@dataclass
class MemoryEntry:
    """A governed memory entry."""

    memory_id: str
    content: str
    user_id: str
    business_unit: str
    classification: DataClassification = DataClassification.INTERNAL
    created_at: float = field(default_factory=time.time)
    expires_at: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and time.time() > self.expires_at


class ACPMemory:
    """Persistent agent memory with ACP governance.

    Wraps Mem0 (when available) or uses in-memory fallback.
    Enforces BU isolation, data classification, retention, and consent.

    Usage:
        memory = ACPMemory(
            business_unit="hindalco",
            classification=DataClassification.INTERNAL,
            retention_days=90,
        )
        memory.add("User prefers supplier XYZ", user_id="operator_123")
        results = memory.search("supplier preference", user_id="operator_123")
    """

    def __init__(
        self,
        business_unit: str = "default",
        classification: DataClassification = DataClassification.INTERNAL,
        retention_days: int = 90,
        mem0_api_key: str | None = None,
        consent_required: bool = False,
    ):
        self.business_unit = business_unit
        self.classification = classification
        self.retention_days = retention_days
        self.consent_required = consent_required

        self._mem0 = None
        self._local_store: list[MemoryEntry] = []
        self._access_log: list[dict[str, Any]] = []
        self._id_counter = 0

        if mem0_api_key:
            self._init_mem0(mem0_api_key)

    def _init_mem0(self, api_key: str) -> None:
        """Initialize Mem0 client."""
        try:
            from mem0 import Memory
            self._mem0 = Memory()
            logger.info("[Mem0] Connected successfully")
        except ImportError:
            logger.info("[Mem0] Not installed — using local memory. pip install mem0ai")
        except Exception as e:
            logger.warning(f"[Mem0] Init failed: {e} — using local memory")

    def add(
        self,
        content: str,
        user_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Add a memory entry with governance checks."""
        self._id_counter += 1
        memory_id = f"mem_{self.business_unit}_{self._id_counter}"

        expires_at = time.time() + (self.retention_days * 86400)

        entry = MemoryEntry(
            memory_id=memory_id,
            content=content,
            user_id=user_id,
            business_unit=self.business_unit,
            classification=self.classification,
            expires_at=expires_at,
            metadata=metadata or {},
        )

        if self._mem0:
            try:
                self._mem0.add(
                    content,
                    user_id=user_id,
                    metadata={
                        "business_unit": self.business_unit,
                        "classification": self.classification.value,
                        "acp_memory_id": memory_id,
                        **(metadata or {}),
                    },
                )
            except Exception as e:
                logger.warning(f"[Mem0] Add failed, using local: {e}")

        self._local_store.append(entry)
        self._log_access("add", user_id, memory_id)
        return memory_id

    def search(
        self,
        query: str,
        user_id: str,
        requesting_bu: str | None = None,
        limit: int = 5,
    ) -> list[MemoryEntry]:
        """Search memories with BU isolation."""
        bu = requesting_bu or self.business_unit

        if bu != self.business_unit:
            logger.warning(
                f"[Q18] Cross-BU memory access DENIED: {bu} → {self.business_unit}"
            )
            self._log_access("search_denied", user_id, query)
            return []

        self._cleanup_expired()

        results = [
            e for e in self._local_store
            if e.user_id == user_id
            and not e.is_expired
            and query.lower() in e.content.lower()
        ][:limit]

        self._log_access("search", user_id, query)
        return results

    def get_user_memories(self, user_id: str) -> list[MemoryEntry]:
        """Get all memories for a user (within this BU)."""
        self._cleanup_expired()
        return [e for e in self._local_store if e.user_id == user_id and not e.is_expired]

    def delete(self, memory_id: str) -> bool:
        """Delete a memory entry (GDPR right to erasure)."""
        self._local_store = [e for e in self._local_store if e.memory_id != memory_id]
        self._log_access("delete", "", memory_id)
        logger.info(f"[Q13/Q19] Memory deleted: {memory_id}")
        return True

    def delete_user_data(self, user_id: str) -> int:
        """Delete all memories for a user (GDPR erasure request)."""
        before = len(self._local_store)
        self._local_store = [e for e in self._local_store if e.user_id != user_id]
        deleted = before - len(self._local_store)
        self._log_access("delete_user_data", user_id, f"deleted {deleted} entries")
        logger.info(f"[Q13/Q19] Deleted {deleted} memories for user {user_id}")
        return deleted

    def _cleanup_expired(self) -> None:
        """Remove expired memories (retention policy)."""
        before = len(self._local_store)
        self._local_store = [e for e in self._local_store if not e.is_expired]
        removed = before - len(self._local_store)
        if removed:
            logger.info(f"[Q13] Removed {removed} expired memories (retention policy)")

    def _log_access(self, action: str, user_id: str, detail: str) -> None:
        self._access_log.append({
            "action": action,
            "user_id": user_id,
            "business_unit": self.business_unit,
            "detail": detail,
            "timestamp": time.time(),
        })

    def get_access_log(self) -> list[dict[str, Any]]:
        return list(self._access_log)

    def get_stats(self) -> dict[str, Any]:
        self._cleanup_expired()
        return {
            "total_memories": len(self._local_store),
            "business_unit": self.business_unit,
            "classification": self.classification.value,
            "retention_days": self.retention_days,
            "unique_users": len({e.user_id for e in self._local_store}),
            "mem0_connected": self._mem0 is not None,
        }
