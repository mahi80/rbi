"""Q21: Disaster Recovery — State checkpoints, failover, RTO/RPO."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.disaster_recovery")


@dataclass
class Checkpoint:
    """A state checkpoint for recovery."""

    checkpoint_id: str
    step: int
    state: dict[str, Any]
    timestamp: float = field(default_factory=time.time)


class StateManager:
    """Manages agent state checkpoints for disaster recovery.

    Usage:
        sm = StateManager(checkpoint_interval=5)
        sm.save_checkpoint("cp1", step=1, state={"messages": [...]})
        sm.save_checkpoint("cp2", step=5, state={"messages": [...], "result": ...})

        # After failure, restore last checkpoint
        state = sm.restore_latest()
    """

    def __init__(self, checkpoint_interval: int = 5):
        self.checkpoint_interval = checkpoint_interval
        self._checkpoints: list[Checkpoint] = []

    def save_checkpoint(self, checkpoint_id: str, step: int, state: dict[str, Any]) -> Checkpoint:
        """Save a state checkpoint."""
        cp = Checkpoint(checkpoint_id=checkpoint_id, step=step, state=state)
        self._checkpoints.append(cp)
        logger.info(
            f"[Q21] Checkpoint saved: {checkpoint_id} at step {step}",
            extra={"event": "control_action", "acp_control_q": "Q21",
                   "acp_checkpoint_id": checkpoint_id, "acp_step": step,
                   "acp_action": "checkpoint_saved"},
        )
        return cp

    def should_checkpoint(self, step: int) -> bool:
        """Check if a checkpoint should be taken at this step."""
        return step % self.checkpoint_interval == 0

    def restore_latest(self) -> dict[str, Any] | None:
        """Restore the most recent checkpoint."""
        if not self._checkpoints:
            return None
        latest = self._checkpoints[-1]
        logger.info(
            f"[Q21] Restoring checkpoint: {latest.checkpoint_id} (step {latest.step})",
            extra={"event": "control_action", "acp_control_q": "Q21",
                   "acp_checkpoint_id": latest.checkpoint_id, "acp_step": latest.step,
                   "acp_action": "checkpoint_restored"},
        )
        return latest.state

    def restore_by_id(self, checkpoint_id: str) -> dict[str, Any] | None:
        """Restore a specific checkpoint."""
        for cp in self._checkpoints:
            if cp.checkpoint_id == checkpoint_id:
                return cp.state
        return None

    def list_checkpoints(self) -> list[dict[str, Any]]:
        return [
            {"id": cp.checkpoint_id, "step": cp.step, "timestamp": cp.timestamp}
            for cp in self._checkpoints
        ]

    def clear_old(self, keep_last: int = 5) -> int:
        """Clear old checkpoints, keeping the last N."""
        if len(self._checkpoints) <= keep_last:
            return 0
        removed = len(self._checkpoints) - keep_last
        self._checkpoints = self._checkpoints[-keep_last:]
        return removed
