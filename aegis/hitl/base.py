"""The HITL transport contract — what the ResponseAgent needs from *any* approval channel.

    request(action, chain) -> approval_id | None     file the card (None → the stdout card fallback)
    sync(response_agent)   -> [Decision]              poll decisions; approved ones execute via response_agent.approve()
    attach_investigation(alert_id, card) -> int       async tier updates the card in place (optional)
    enabled, pending, decisions

``BaseHITL`` holds the bookkeeping (idempotency per (alert, action, target), pending queue,
settle); a transport implements ``_file(card) -> external id``, ``_poll(pending) -> (status,
decided_by, reason) | None`` and optionally ``_annotate(pending, card)``. Editions pick the
transport with ``AEGIS_HITL_TRANSPORT=dashboard|servicenow|file|stdout`` (``aegis.edition``).

**Pending approvals survive a restart.** Every filed-but-undecided approval (the action, the
sealed chain it came from, the ticket / row id on the other side) is written to a small JSON
state file on each change and restored when the transport is built, so a decision made while
the SOC process was down is still executed on the first cycle after it comes back. Without
this, a restart mid-incident silently orphaned every open card (found 2026-10-22).
``state_path`` picks the file; ``hitl_from_env`` always sets one (``AEGIS_HITL_STATE``, else
``AEGIS_HITL_DIR``, else ``ACP_HOME``, else ``~/.aegis/hitl``); a transport built directly
persists only when given a path.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("aegis.hitl")

_ARGS_TEXT_CAP = 2000
STATE_VERSION = 1


def default_state_path(transport_name: str) -> Path:
    """Where ``hitl_from_env`` keeps pending approvals for this transport."""
    explicit = os.environ.get("AEGIS_HITL_STATE", "").strip()
    if explicit:
        return Path(explicit)
    base = os.environ.get("AEGIS_HITL_DIR", "").strip()
    if not base:
        home = os.environ.get("ACP_HOME", "").strip()
        base = str(Path(home) / "aegis-hitl") if home else str(Path.home() / ".aegis" / "hitl")
    return Path(base) / f"pending-{transport_name}.json"


@dataclass
class PendingApproval:
    approval_id: str
    alert_id: str
    action: Any
    chain: Any
    requested_at: float = field(default_factory=time.time)
    external_id: str = ""              # ticket sys_id / row id on the other side
    _row: Optional[dict] = field(default=None, repr=False, compare=False)   # serialised once, reused by every save


@dataclass
class Decision:
    approval_id: str
    alert_id: str
    action_type: str
    target: str
    status: str                 # approved | rejected | expired
    decided_by: str = ""
    reason: str = ""
    executed: Optional[Any] = None   # ExecutedAction when approved


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in s)[:32].strip("-") or "x"


def card_args(action: Any, chain: Any) -> dict:
    """What the approver sees: enough to decide, no raw payload. Shared by every transport."""
    return {
        "source": "aegis",
        "alert_id": str(getattr(chain, "alert_id", "")),
        "action_type": str(action.action_type),
        "target": str(action.target)[:256],
        "action_confidence": round(float(getattr(action, "confidence", 0.0) or 0.0), 2),
        "reasoning": str(getattr(action, "reasoning", ""))[:_ARGS_TEXT_CAP],
        "verdict": str(getattr(chain, "verdict", "")),
        "chain_confidence": round(float(getattr(chain, "confidence", 0.0) or 0.0), 2),
        "investigated_by": str(getattr(chain, "investigated_by", "")),
        "specialists": list(getattr(chain, "specialist_invocations", []) or [])[:10],
        "evidence_count": len(getattr(chain, "evidence", []) or []),
        "integrity_hash": str(getattr(chain, "integrity_hash", "") or ""),
        "governance_block": (getattr(chain, "metadata", {}) or {}).get("governance_block"),
    }


class BaseHITL:
    name = "base"

    def __init__(self, *, state_path: Optional[str | Path] = None) -> None:
        self._pending: dict[str, PendingApproval] = {}
        self._by_key: dict[tuple[str, str, str], str] = {}
        self.decisions: list[Decision] = []
        self.state_path: Optional[Path] = Path(state_path) if state_path else None
        self._state_lock = threading.Lock()
        self.restored = 0
        if self.state_path is not None:
            self._restore()

    # ---- persistence
    def _restore(self) -> None:
        path = self.state_path
        if path is None or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data.get("pending") or []
        except Exception as e:  # noqa: BLE001 — a corrupt state file means a clean start, never a crash
            logger.warning("[hitl:%s] pending-approval state %s unreadable (%s); starting empty", self.name, path, e)
            return
        from ..agents.shared.evidence_chain import EvidenceChain, RecommendedAction
        for row in rows:
            try:
                action = RecommendedAction.model_validate(row["action"])
                chain = EvidenceChain.model_validate(row["chain"]) if row.get("chain") else None
                p = PendingApproval(approval_id=str(row["approval_id"]), alert_id=str(row["alert_id"]), action=action, chain=chain,
                                    requested_at=float(row.get("requested_at") or time.time()), external_id=str(row.get("external_id") or ""))
            except Exception as e:  # noqa: BLE001 — one bad row must not drop the others
                logger.warning("[hitl:%s] skipping unreadable pending approval %s: %s", self.name, str(row)[:80], str(e)[:120])
                continue
            self._pending[p.approval_id] = p
            self._by_key[(p.alert_id, str(action.action_type), str(action.target))] = p.approval_id
        self.restored = len(self._pending)
        if self.restored:
            logger.info("[hitl:%s] restored %d pending approval(s) from %s", self.name, self.restored, path)

    def _save(self) -> None:
        path = self.state_path
        if path is None:
            return
        rows = []
        for p in self._pending.values():
            if p._row is None:
                try:
                    p._row = {"approval_id": p.approval_id, "alert_id": p.alert_id, "external_id": p.external_id,
                              "requested_at": p.requested_at, "action": _dump(p.action), "chain": _dump(p.chain)}
                except Exception as e:  # noqa: BLE001
                    logger.warning("[hitl:%s] could not serialise pending approval %s: %s", self.name, p.approval_id, str(e)[:120])
                    continue
            rows.append(p._row)
        try:
            with self._state_lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_text(json.dumps({"version": STATE_VERSION, "transport": self.name, "saved_at": time.time(),
                                           "pending": rows}), encoding="utf-8")
                tmp.replace(path)
        except Exception as e:  # noqa: BLE001 — a full disk must not stop the approval from being filed
            logger.error("[hitl:%s] could not write pending-approval state %s: %s — open cards will NOT survive a restart",
                         self.name, path, str(e)[:160])

    # ---- contract
    @property
    def enabled(self) -> bool:
        return True

    @property
    def pending(self) -> list[PendingApproval]:
        return list(self._pending.values())

    def request(self, action: Any, chain: Any) -> Optional[str]:
        if not self.enabled:
            return None
        key = (str(getattr(chain, "alert_id", "")), str(action.action_type), str(action.target))
        if key in self._by_key and self._by_key[key] in self._pending:
            return self._by_key[key]
        approval_id = f"aegis_{_slug(key[0])}_{_slug(key[1])}_{uuid.uuid4().hex[:6]}"
        card = {"id": approval_id, "action": f"{action.action_type} -> {action.target}", "args": card_args(action, chain),
                "severity": str(getattr(chain, "verdict", "")), "alert_id": key[0]}
        try:
            external_id = self._file(card)
        except Exception as e:  # noqa: BLE001 — channel down is a runtime condition; the stdout card is the fallback
            logger.warning("[hitl:%s] could not file approval for %s (%s: %s); falling back to the stdout card",
                           self.name, key[0], type(e).__name__, str(e)[:160])
            return None
        if external_id is None:
            return None
        self._pending[approval_id] = PendingApproval(approval_id=approval_id, alert_id=key[0], action=action, chain=chain,
                                                     external_id=str(external_id))
        self._by_key[key] = approval_id
        self._save()
        logger.info("[hitl:%s] approval %s filed for %s on alert %s", self.name, approval_id, key[1], key[0])
        return approval_id

    def sync(self, response_agent: Any, *, max_age_sec: Optional[float] = None) -> list[Decision]:
        made: list[Decision] = []
        now = time.time()
        for approval_id, p in list(self._pending.items()):
            if max_age_sec is not None and now - p.requested_at > max_age_sec:
                made.append(self._settle(p, "expired", "", f"no decision within {int(max_age_sec)} s")); continue
            try:
                res = self._poll(p)
            except Exception as e:  # noqa: BLE001
                logger.debug("[hitl:%s] poll failed for %s: %s", self.name, approval_id, str(e)[:120]); continue
            if not res:
                continue
            status, decided_by, reason = res
            if status == "approved":
                executed = response_agent.approve(p.action, approver=decided_by or self.name, source_alert_id=p.alert_id)
                made.append(self._settle(p, "approved", decided_by or self.name, "", executed=executed))
            elif status == "rejected":
                made.append(self._settle(p, "rejected", decided_by or self.name, reason))
        return made

    def attach_investigation(self, alert_id: str, card: Optional[dict]) -> int:
        if not self.enabled or not card:
            return 0
        n = 0
        for p in [p for p in self._pending.values() if p.alert_id == str(alert_id)]:
            try:
                if self._annotate(p, card):
                    n += 1
            except Exception as e:  # noqa: BLE001 — the card keeps its verdict-time content
                logger.warning("[hitl:%s] could not update card %s: %s", self.name, p.approval_id, str(e)[:160])
        if n:
            logger.info("[hitl:%s] investigation attached to %d card(s) for alert %s", self.name, n, alert_id)
        return n

    # ---- transport hooks
    def _file(self, card: dict) -> Optional[str]:
        raise NotImplementedError

    def _poll(self, p: PendingApproval) -> Optional[tuple[str, str, str]]:
        raise NotImplementedError

    def _annotate(self, p: PendingApproval, card: dict) -> bool:
        return False

    # ---- helpers
    def _settle(self, p: PendingApproval, status: str, decided_by: str, reason: str, executed: Any = None) -> Decision:
        self._pending.pop(p.approval_id, None)
        self._by_key.pop((p.alert_id, str(p.action.action_type), str(p.action.target)), None)
        d = Decision(approval_id=p.approval_id, alert_id=p.alert_id, action_type=str(p.action.action_type), target=str(p.action.target),
                     status=status, decided_by=decided_by, reason=reason, executed=executed)
        self.decisions.append(d)
        self._save()
        logger.info("[hitl:%s] %s %s on alert %s by %s%s", self.name, status, d.action_type, d.alert_id, decided_by or "-",
                    f" ({reason})" if reason else "")
        return d


def _dump(obj: Any) -> Any:
    if obj is None:
        return None
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return obj
    return json.loads(json.dumps(obj, default=str))


__all__ = ["BaseHITL", "Decision", "PendingApproval", "card_args", "default_state_path"]
