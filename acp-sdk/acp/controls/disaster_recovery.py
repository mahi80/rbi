"""Q21: Disaster Recovery — State checkpoints, failover, RTO/RPO metrics.

v2 (2026-04-22): promoted from STUB to FUNCTIONAL.

Adds:
  - Pluggable backend — defaults to filesystem (`~/.acp/checkpoints/<agent>/`)
    with operator override via :class:`CheckpointBackend` subclass.
  - Actual persistence so a container restart can restore state.
  - RTO (recovery time objective) + RPO (recovery point objective) tracked
    on every save / restore cycle so operators can prove they meet
    Tier-1 business-continuity SLAs (typically RTO ≤ 1 hr, RPO ≤ 15 min
    for regulated financial workloads).
  - Audit emission on every save / restore / cleanup via
    emit_tool_audit() so regulators have a paper trail showing DR
    capability was exercised, not just claimed.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("acp.disaster_recovery")


@dataclass
class Checkpoint:
    """A state checkpoint for recovery."""

    checkpoint_id: str
    step: int
    state: dict[str, Any]
    agent_name: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class DRMetrics:
    """Aggregate RTO/RPO + checkpoint health for the last restore cycle.

    RTO (Recovery Time Objective) = wall-clock seconds from failure
    detected to state restored. We measure ``last_restore_duration_ms``.

    RPO (Recovery Point Objective) = wall-clock seconds between the last
    successful checkpoint and the failure. We measure
    ``rpo_seconds_at_last_restore`` = ``failure_time - checkpoint.timestamp``.
    """

    checkpoints_saved: int = 0
    checkpoints_restored: int = 0
    last_save_timestamp: float = 0.0
    last_restore_timestamp: float = 0.0
    last_save_duration_ms: float = 0.0
    last_restore_duration_ms: float = 0.0
    rpo_seconds_at_last_restore: float = 0.0
    backend_failures: int = 0


# ── Backends ──────────────────────────────────────────────────


class CheckpointBackend:
    """Contract for pluggable checkpoint storage.

    Subclass + pass to :class:`StateManager` to use Redis, S3, Azure Blob,
    or anything else with ``save / load / list / delete`` semantics.
    """

    def save(self, cp: Checkpoint) -> None: ...
    def load(self, checkpoint_id: str) -> Checkpoint | None: ...
    def list_ids(self, agent_name: str | None = None) -> list[str]: ...
    def delete(self, checkpoint_id: str) -> bool: ...


class InMemoryBackend(CheckpointBackend):
    """Default for tests. Not durable across process restarts."""

    def __init__(self) -> None:
        self._store: dict[str, Checkpoint] = {}

    def save(self, cp: Checkpoint) -> None:
        self._store[cp.checkpoint_id] = cp

    def load(self, checkpoint_id: str) -> Checkpoint | None:
        return self._store.get(checkpoint_id)

    def list_ids(self, agent_name: str | None = None) -> list[str]:
        ids = list(self._store.keys())
        if agent_name:
            ids = [cid for cid, cp in self._store.items() if cp.agent_name == agent_name]
        return sorted(ids, key=lambda cid: self._store[cid].timestamp)

    def delete(self, checkpoint_id: str) -> bool:
        return self._store.pop(checkpoint_id, None) is not None


class FilesystemBackend(CheckpointBackend):
    """Durable across restarts. Default for production deployments.

    Layout: ``<root>/<agent_name>/<checkpoint_id>.json`` — one JSON file
    per checkpoint. Works on any POSIX filesystem without needing a DB.
    """

    def __init__(self, root: str | Path | None = None) -> None:
        if root is None:
            root = os.environ.get("ACP_CHECKPOINT_ROOT") or str(Path.home() / ".acp" / "checkpoints")
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, agent: str, cid: str) -> Path:
        safe_agent = "".join(c if c.isalnum() or c in "-_." else "_" for c in (agent or "_default"))
        d = self.root / safe_agent
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{cid}.json"

    def save(self, cp: Checkpoint) -> None:
        path = self._path(cp.agent_name, cp.checkpoint_id)
        payload = {
            "checkpoint_id": cp.checkpoint_id,
            "step": cp.step,
            "state": cp.state,
            "agent_name": cp.agent_name,
            "timestamp": cp.timestamp,
        }
        # Atomic write: tmp file + rename so a crash mid-save doesn't
        # leave a truncated checkpoint on disk.
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)

    def load(self, checkpoint_id: str) -> Checkpoint | None:
        # Scan known agents' dirs; checkpoint_ids are unique (uuid hex or
        # caller-supplied), no collisions expected.
        for agent_dir in self.root.iterdir() if self.root.exists() else []:
            if not agent_dir.is_dir():
                continue
            path = agent_dir / f"{checkpoint_id}.json"
            if path.exists():
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    return Checkpoint(**payload)
                except Exception as e:
                    logger.warning(f"[Q21] corrupt checkpoint at {path}: {e}")
                    return None
        return None

    def list_ids(self, agent_name: str | None = None) -> list[str]:
        dirs = [self.root / agent_name] if agent_name else list(self.root.iterdir() if self.root.exists() else [])
        out: list[tuple[float, str]] = []
        for d in dirs:
            if not d.exists() or not d.is_dir():
                continue
            for f in d.glob("*.json"):
                try:
                    payload = json.loads(f.read_text(encoding="utf-8"))
                    out.append((payload.get("timestamp", 0.0), payload["checkpoint_id"]))
                except Exception:
                    continue
        out.sort(key=lambda t: t[0])
        return [cid for _ts, cid in out]

    def delete(self, checkpoint_id: str) -> bool:
        for agent_dir in self.root.iterdir() if self.root.exists() else []:
            path = agent_dir / f"{checkpoint_id}.json"
            if path.exists():
                path.unlink()
                return True
        return False


# ── StateManager ──────────────────────────────────────────────


class StateManager:
    """Manages agent state checkpoints for disaster recovery.

    New in v2:
      - ``backend`` param — defaults to FilesystemBackend so checkpoints
        survive process restarts. Pass :class:`InMemoryBackend` for tests.
      - ``agent_name`` — scopes checkpoints per agent so you can run
        multiple govern()-wrapped agents in one process without ID collision.
      - ``guard`` — attached so each save/restore emits an audit row.
      - ``metrics`` — tracked continuously; surfaced via
        :meth:`dr_metrics` for Q21 dashboard widget + regulatory reports.

    Usage::

        sm = StateManager(agent_name='loan-agent', guard=my_guard)
        sm.save_checkpoint('cp1', step=1, state={'messages': [...]})
        # later ...
        restored = sm.restore_latest()
        metrics = sm.dr_metrics()   # {'rto_ms': ..., 'rpo_seconds': ..., ...}
    """

    def __init__(
        self,
        checkpoint_interval: int = 5,
        *,
        agent_name: str = "",
        backend: CheckpointBackend | None = None,
        guard: Any | None = None,
        auto_checkpoint: Callable[[int], bool] | None = None,
    ):
        self.checkpoint_interval = checkpoint_interval
        self.agent_name = agent_name
        self.backend = backend or FilesystemBackend()
        self.guard = guard
        self.auto_checkpoint = auto_checkpoint
        self.metrics = DRMetrics()

    def _emit(self, action: str, cid: str, step: int, success: bool, error: str | None = None, extra: dict | None = None) -> None:
        try:
            from ..observability._audit_emit import emit_tool_audit
            emit_tool_audit(
                self.guard,
                tool_name=f"q21_dr.{action}",
                args={"checkpoint_id": cid, "step": step, "agent_name": self.agent_name},
                result=extra or {},
                success=success,
                span_type="control_decision",
                framework="",
                error=error,
                extra_metadata={"acp_control_q": "Q21"},
            )
        except Exception as e:
            logger.debug(f"[Q21] emit failed: {e}")

    def save_checkpoint(self, checkpoint_id: str, step: int, state: dict[str, Any]) -> Checkpoint:
        """Save a state checkpoint durably via the configured backend."""
        t0 = time.time()
        cp = Checkpoint(
            checkpoint_id=checkpoint_id, step=step,
            state=state, agent_name=self.agent_name,
        )
        err: str | None = None
        try:
            self.backend.save(cp)
        except Exception as e:
            err = f"backend.save failed: {e}"
            self.metrics.backend_failures += 1
            logger.error(f"[Q21] {err}")
            self._emit("checkpoint_save", checkpoint_id, step, False, err)
            raise

        duration_ms = (time.time() - t0) * 1000
        self.metrics.checkpoints_saved += 1
        self.metrics.last_save_timestamp = cp.timestamp
        self.metrics.last_save_duration_ms = duration_ms

        logger.info(
            f"[Q21] Checkpoint saved: {checkpoint_id} at step {step} ({duration_ms:.1f}ms)",
            extra={"event": "control_action", "acp_control_q": "Q21",
                   "acp_checkpoint_id": checkpoint_id, "acp_step": step,
                   "acp_action": "checkpoint_saved", "acp_duration_ms": round(duration_ms)},
        )
        self._emit(
            "checkpoint_save", checkpoint_id, step, True,
            extra={"duration_ms": round(duration_ms, 1)},
        )
        return cp

    def should_checkpoint(self, step: int) -> bool:
        """Decide whether to take a checkpoint at this step.

        Uses the caller-supplied ``auto_checkpoint`` predicate if given,
        else the default modulo-``checkpoint_interval`` rule.
        """
        if self.auto_checkpoint is not None:
            try:
                return bool(self.auto_checkpoint(step))
            except Exception:
                pass
        return step % self.checkpoint_interval == 0

    def restore_latest(self) -> dict[str, Any] | None:
        """Restore the most recent checkpoint for this agent."""
        t0 = time.time()
        ids = self.backend.list_ids(self.agent_name or None)
        if not ids:
            self._emit("checkpoint_restore", "", 0, False, "no_checkpoints_available")
            return None
        latest_id = ids[-1]
        cp = self.backend.load(latest_id)
        duration_ms = (time.time() - t0) * 1000
        if cp is None:
            self.metrics.backend_failures += 1
            self._emit("checkpoint_restore", latest_id, 0, False, "backend.load returned None")
            return None

        self.metrics.checkpoints_restored += 1
        self.metrics.last_restore_timestamp = time.time()
        self.metrics.last_restore_duration_ms = duration_ms
        # RPO: seconds between the checkpoint we're restoring and "now"
        # (approximates the window of data loss if a failure happened now).
        self.metrics.rpo_seconds_at_last_restore = self.metrics.last_restore_timestamp - cp.timestamp

        logger.info(
            f"[Q21] Restored {cp.checkpoint_id} (step {cp.step}), RTO={duration_ms:.0f}ms, "
            f"RPO={self.metrics.rpo_seconds_at_last_restore:.1f}s",
            extra={"event": "control_action", "acp_control_q": "Q21",
                   "acp_checkpoint_id": cp.checkpoint_id, "acp_step": cp.step,
                   "acp_action": "checkpoint_restored",
                   "acp_rto_ms": round(duration_ms),
                   "acp_rpo_seconds": round(self.metrics.rpo_seconds_at_last_restore, 1)},
        )
        self._emit(
            "checkpoint_restore", cp.checkpoint_id, cp.step, True,
            extra={
                "rto_ms": round(duration_ms, 1),
                "rpo_seconds": round(self.metrics.rpo_seconds_at_last_restore, 1),
            },
        )
        return cp.state

    def restore_by_id(self, checkpoint_id: str) -> dict[str, Any] | None:
        """Restore a specific checkpoint by id."""
        t0 = time.time()
        cp = self.backend.load(checkpoint_id)
        duration_ms = (time.time() - t0) * 1000
        if cp is None:
            self._emit("checkpoint_restore", checkpoint_id, 0, False, "not_found")
            return None
        self.metrics.checkpoints_restored += 1
        self.metrics.last_restore_timestamp = time.time()
        self.metrics.last_restore_duration_ms = duration_ms
        self.metrics.rpo_seconds_at_last_restore = self.metrics.last_restore_timestamp - cp.timestamp
        self._emit(
            "checkpoint_restore", cp.checkpoint_id, cp.step, True,
            extra={
                "rto_ms": round(duration_ms, 1),
                "rpo_seconds": round(self.metrics.rpo_seconds_at_last_restore, 1),
            },
        )
        return cp.state

    def list_checkpoints(self) -> list[dict[str, Any]]:
        out = []
        for cid in self.backend.list_ids(self.agent_name or None):
            cp = self.backend.load(cid)
            if cp:
                out.append({"id": cp.checkpoint_id, "step": cp.step, "timestamp": cp.timestamp})
        return out

    def clear_old(self, keep_last: int = 5) -> int:
        """Delete old checkpoints, keeping the last N (by timestamp)."""
        ids = self.backend.list_ids(self.agent_name or None)
        if len(ids) <= keep_last:
            return 0
        to_delete = ids[: len(ids) - keep_last]
        removed = 0
        for cid in to_delete:
            if self.backend.delete(cid):
                removed += 1
        self._emit(
            "checkpoint_cleanup", "", 0, True,
            extra={"removed": removed, "kept": min(keep_last, len(ids))},
        )
        return removed

    def dr_metrics(self) -> dict[str, Any]:
        """Snapshot of disaster-recovery health for dashboards / reports."""
        return {
            "checkpoints_saved": self.metrics.checkpoints_saved,
            "checkpoints_restored": self.metrics.checkpoints_restored,
            "last_save_timestamp": self.metrics.last_save_timestamp,
            "last_restore_timestamp": self.metrics.last_restore_timestamp,
            "last_save_duration_ms": round(self.metrics.last_save_duration_ms, 1),
            "last_restore_duration_ms_rto": round(self.metrics.last_restore_duration_ms, 1),
            "rpo_seconds_at_last_restore": round(self.metrics.rpo_seconds_at_last_restore, 1),
            "backend_failures": self.metrics.backend_failures,
            "backend_type": type(self.backend).__name__,
        }
