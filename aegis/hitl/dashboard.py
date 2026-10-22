"""HITL cards → ACP dashboard approvals, decisions → ResponseAgent (Phase 0.2).

Until now a high-impact action (``block``, ``isolate``, ``lock_account``,
...) printed an ``[HITL APPROVAL REQUEST]`` card to stdout and waited for
someone to call ``ResponseAgent.approve()`` by hand. This module routes the
card to the ACP dashboard's approvals queue — the same queue, page and
audit path the governed business agents use — and brings the human's
decision back:

    request()  POST /api/approvals/create   one card = one approval request
    sync()     GET  /api/approvals/{id}/status
    attach_investigation()  POST /api/approvals/{id}/context   async tier updates the card in place
               approved → ResponseAgent.approve(action, approver=<decider>)
               rejected → recorded, never executed

Every decision lands in the ACP audit chain on the dashboard side
(``HITL_APPROVAL_GRANTED`` / ``_REJECTED`` with the decider's email, role and
rationale — rbi #100). The evidence chain's integrity hash travels with
the request so the approver can tie the card to the exact chain.

Fail-safe: no dashboard (or an unreachable one) means ``request()`` returns
``None`` and the ResponseAgent falls back to the stdout card. A request is
never executed on a transport error, a malformed status, or an unknown
decision string.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger("aegis.hitl")

AGENT_NAME_DEFAULT = "aegis-soc-orchestrator"
BU_DEFAULT = "Security"
TIER_DEFAULT = "TIER_2"
_ARGS_TEXT_CAP = 600

#: transport(method, url, json_body, headers, timeout) -> dict (parsed JSON)
Transport = Callable[[str, str, Optional[dict], dict, float], dict]


@dataclass
class PendingApproval:
    approval_id: str
    alert_id: str
    action: Any
    chain: Any
    requested_at: float = field(default_factory=time.time)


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


def _httpx_transport(method: str, url: str, json_body: Optional[dict], headers: dict, timeout: float) -> dict:
    import httpx  # anthropic already depends on httpx, so it is always present

    resp = httpx.request(method, url, json=json_body, headers=headers, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, dict) else {"_raw": data}


def hitl_from_env(**overrides: Any) -> Optional["DashboardHITL"]:
    """A DashboardHITL when ACP_DASHBOARD_URL is set, else None."""
    url = os.environ.get("ACP_DASHBOARD_URL", "").strip()
    if not url:
        return None
    return DashboardHITL(dashboard_url=url, **overrides)


class DashboardHITL:
    def __init__(
        self,
        dashboard_url: Optional[str] = None,
        api_key: Optional[str] = None,
        *,
        agent_name: Optional[str] = None,
        bu: Optional[str] = None,
        tier: str = TIER_DEFAULT,
        timeout: float = 5.0,
        transport: Optional[Transport] = None,
    ):
        self.dashboard_url = (dashboard_url or os.environ.get("ACP_DASHBOARD_URL", "")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("ACP_API_KEY", "")
        self.agent_name = agent_name or os.environ.get("ACP_AGENT_NAME", AGENT_NAME_DEFAULT)
        self.bu = bu or os.environ.get("ACP_BU", BU_DEFAULT)
        self.tier = tier
        self.timeout = timeout
        self._transport: Transport = transport or _httpx_transport
        self._pending: dict[str, PendingApproval] = {}
        self._by_key: dict[tuple[str, str, str], str] = {}
        self.decisions: list[Decision] = []

    # ---------------------------------------------------------------- api --

    @property
    def enabled(self) -> bool:
        return bool(self.dashboard_url)

    @property
    def pending(self) -> list[PendingApproval]:
        return list(self._pending.values())

    def request(self, action: Any, chain: Any) -> Optional[str]:
        """File the HITL card as a dashboard approval. Returns the approval id,
        or None when there is no dashboard / it could not be reached (caller
        falls back to the stdout card). Idempotent per (alert, action, target)."""
        if not self.enabled:
            return None
        key = (str(getattr(chain, "alert_id", "")), str(action.action_type), str(action.target))
        if key in self._by_key and self._by_key[key] in self._pending:
            return self._by_key[key]
        approval_id = f"aegis_{_slug(key[0])}_{_slug(key[1])}_{uuid.uuid4().hex[:6]}"
        payload = {
            "id": approval_id,
            "agent": self.agent_name,
            "bu": self.bu,
            "action": f"{action.action_type} -> {action.target}",
            "tier": self.tier,
            "args": self._args(action, chain),
        }
        try:
            data = self._transport("POST", f"{self.dashboard_url}/api/approvals/create",
                                   payload, self._headers(), self.timeout)
        except Exception as e:  # noqa: BLE001 — dashboard down is a runtime condition, not a crash
            logger.warning("[hitl] dashboard unreachable, falling back to stdout card: %s", str(e)[:200])
            return None
        if data.get("error"):
            logger.warning("[hitl] dashboard refused approval request: %s", str(data["error"])[:200])
            return None
        approval_id = str(data.get("approval_id") or approval_id)
        self._pending[approval_id] = PendingApproval(
            approval_id=approval_id, alert_id=key[0], action=action, chain=chain,
        )
        self._by_key[key] = approval_id
        logger.info("[hitl] approval %s filed for %s on alert %s", approval_id, key[1], key[0])
        return approval_id

    def status(self, approval_id: str) -> dict:
        return self._transport("GET", f"{self.dashboard_url}/api/approvals/{approval_id}/status",
                               None, self._headers(), self.timeout)

    def attach_investigation(self, alert_id: str, card: Optional[dict]) -> int:
        """Update every pending card for ``alert_id`` in place with the async tier's result
        (blast radius, plan, twin, containment). Returns how many cards were updated; the
        dashboard merges it into ``args.investigation`` and pushes ``approval_updated``."""
        if not self.enabled or not card:
            return 0
        ids = [aid for aid, p in self._pending.items() if p.alert_id == str(alert_id)]
        n = 0
        for aid in ids:
            try:
                data = self._transport("POST", f"{self.dashboard_url}/api/approvals/{aid}/context",
                                       {"investigation": card}, self._headers(), self.timeout)
            except Exception as e:  # noqa: BLE001 — the card keeps its verdict-time content
                logger.warning("[hitl] could not update card %s: %s", aid, str(e)[:160]); continue
            if data.get("error"):
                logger.warning("[hitl] card update refused for %s: %s", aid, str(data["error"])[:160]); continue
            n += 1
        if n:
            logger.info("[hitl] investigation attached to %d card(s) for alert %s", n, alert_id)
        return n

    def sync(self, response_agent: Any, *, max_age_sec: Optional[float] = None) -> list[Decision]:
        """Poll every pending approval once; execute the approved ones through
        ``response_agent.approve()``; record rejections. Returns the decisions
        made during this call."""
        made: list[Decision] = []
        now = time.time()
        for approval_id, p in list(self._pending.items()):
            if max_age_sec is not None and now - p.requested_at > max_age_sec:
                made.append(self._settle(p, "expired", "", f"no decision within {int(max_age_sec)} s"))
                continue
            try:
                data = self.status(approval_id)
            except Exception as e:  # noqa: BLE001
                logger.debug("[hitl] status poll failed for %s: %s", approval_id, str(e)[:120])
                continue
            st = str(data.get("status", "")).lower()
            if st == "approved":
                decided_by = str(data.get("decided_by") or "dashboard")
                executed = response_agent.approve(p.action, approver=decided_by, source_alert_id=p.alert_id)
                d = self._settle(p, "approved", decided_by, "", executed=executed)
                made.append(d)
            elif st == "rejected":
                made.append(self._settle(p, "rejected", str(data.get("decided_by") or "dashboard"),
                                         str(data.get("reject_reason") or "")))
            # pending / unknown → leave it in the queue
        return made

    # ----------------------------------------------------------- helpers --

    def _settle(self, p: PendingApproval, status: str, decided_by: str, reason: str,
                executed: Any = None) -> Decision:
        self._pending.pop(p.approval_id, None)
        self._by_key.pop((p.alert_id, str(p.action.action_type), str(p.action.target)), None)
        d = Decision(
            approval_id=p.approval_id, alert_id=p.alert_id,
            action_type=str(p.action.action_type), target=str(p.action.target),
            status=status, decided_by=decided_by, reason=reason, executed=executed,
        )
        self.decisions.append(d)
        logger.info("[hitl] approval %s %s by %s", p.approval_id, status, decided_by or "-")
        return d

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["X-API-Key"] = self.api_key
        return h

    def _args(self, action: Any, chain: Any) -> dict:
        """What the approver sees on the card: enough to decide, no raw payload."""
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


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in s)[:32].strip("-") or "x"
