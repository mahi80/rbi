"""Q12: Human Feedback — RLHF collection, reward model, active learning.

Captures human overrides and feedback to continuously improve agent behaviour.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import FeedbackConfig

logger = logging.getLogger("acp.feedback")


@dataclass
class FeedbackEntry:
    """A single feedback entry from a human reviewer."""

    feedback_id: str
    decision_id: str
    feedback_type: str  # rating, ranking, flag, override, comment
    value: Any = None  # numeric score, rank position, flag type, or text
    reviewer: str = ""
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)


class FeedbackCollector:
    """Collects and manages human feedback for RLHF.

    Usage:
        collector = FeedbackCollector(config)
        collector.record("f1", "d1", "rating", value=4, reviewer="operator_123")
        collector.record("f2", "d2", "override", value="wrong supplier", reviewer="manager")

        entries = collector.get_feedback(decision_id="d1")
        stats = collector.get_stats()
    """

    def __init__(self, config: FeedbackConfig):
        self.config = config
        self._entries: list[FeedbackEntry] = []

    def record(
        self,
        feedback_id: str,
        decision_id: str,
        feedback_type: str,
        value: Any = None,
        reviewer: str = "",
        **metadata: Any,
    ) -> FeedbackEntry:
        """Record a feedback entry."""
        if feedback_type not in self.config.feedback_types:
            logger.warning(
                f"[Q12] Unknown feedback type: {feedback_type}",
                extra={"event": "control_skipped", "acp_control_q": "Q12",
                       "acp_feedback_type": feedback_type,
                       "acp_reason": "unknown_feedback_type"},
            )

        entry = FeedbackEntry(
            feedback_id=feedback_id,
            decision_id=decision_id,
            feedback_type=feedback_type,
            value=value,
            reviewer=reviewer,
            metadata=metadata,
        )
        self._entries.append(entry)
        logger.info(
            f"[Q12] Feedback recorded: {feedback_type} for {decision_id}",
            extra={"event": "control_action", "acp_control_q": "Q12",
                   "acp_feedback_type": feedback_type, "acp_decision_id": decision_id,
                   "acp_reviewer": reviewer or None},
        )
        return entry

    def get_feedback(
        self,
        decision_id: str | None = None,
        feedback_type: str | None = None,
    ) -> list[FeedbackEntry]:
        """Get feedback entries, optionally filtered."""
        entries = self._entries
        if decision_id:
            entries = [e for e in entries if e.decision_id == decision_id]
        if feedback_type:
            entries = [e for e in entries if e.feedback_type == feedback_type]
        return entries

    def get_override_rate(self) -> float:
        """Calculate the override rate from feedback."""
        overrides = [e for e in self._entries if e.feedback_type == "override"]
        unique_decisions = {e.decision_id for e in self._entries}
        return len(overrides) / len(unique_decisions) if unique_decisions else 0.0

    def get_average_rating(self) -> float:
        """Calculate average rating from feedback."""
        ratings = [e.value for e in self._entries if e.feedback_type == "rating" and isinstance(e.value, (int, float))]
        return sum(ratings) / len(ratings) if ratings else 0.0

    def get_stats(self) -> dict[str, Any]:
        """Get feedback statistics."""
        by_type: dict[str, int] = {}
        for e in self._entries:
            by_type[e.feedback_type] = by_type.get(e.feedback_type, 0) + 1

        return {
            "total_entries": len(self._entries),
            "by_type": by_type,
            "override_rate": self.get_override_rate(),
            "average_rating": self.get_average_rating(),
            "unique_decisions": len({e.decision_id for e in self._entries}),
            "unique_reviewers": len({e.reviewer for e in self._entries}),
        }

    def export_for_training(self) -> list[dict[str, Any]]:
        """Export feedback in format suitable for reward model training."""
        return [
            {
                "decision_id": e.decision_id,
                "feedback_type": e.feedback_type,
                "value": e.value,
                "reviewer": e.reviewer,
                "timestamp": e.timestamp,
            }
            for e in self._entries
        ]
