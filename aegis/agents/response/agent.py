"""Response Agent — the actuator + HITL gate.

Receives an EvidenceChain with recommended_actions and either:
  - executes auto-applicable actions through bounded action APIs, or
  - queues HITL-gated actions for human approval (printed in this
    walking skeleton; production: Slack/ServiceNow approval card).

High-impact actions (block CIDR, isolate host, lock executive account,
trigger self-heal) ALWAYS require HITL even if confidence is high.
A multi-agent vote (already done at orchestrator/specialist level) and
the HITL gate are independent layers.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Optional

from ..shared.evidence_chain import EvidenceChain, RecommendedAction


_AUTO_SAFE_ACTIONS = {
    "allow", "monitor", "challenge", "throttle", "notify_user",
    "redact",                # DLP: deterministic redaction is safe
    "force_logout",          # Mobile: forcing re-auth is recoverable
    "quarantine_message",    # Email: standard ESG behavior, recoverable
}
_ALWAYS_HITL_ACTIONS = {
    "block", "isolate", "lock_account", "revoke_sessions",
    "trigger_self_heal", "kill_process", "quarantine_file",
    "escalate_to_fraud_team", "hold",
    "block_export",          # DLP: irreversible-ish, queue for HITL
    "recall_message",        # Email: visible to recipients, queue
    "rotate_credential",
    "escalate_to_hr",        # DLP/insider: HR + legal involvement
    "snapshot_forensic",     # Self-healing forensic snapshot — auditable
}


@dataclass
class ExecutedAction:
    action: RecommendedAction
    status: str   # "executed" | "queued_for_hitl" | "skipped"
    note: str = ""


@dataclass
class ResponseSummary:
    alert_id: str
    executed: list[ExecutedAction] = field(default_factory=list)
    hitl_queue: list[ExecutedAction] = field(default_factory=list)


class ResponseAgent:
    name = "response"

    def __init__(self, *, mtd=None, self_healing=None, hitl_stream=sys.stdout, hitl=None):
        self._mtd = mtd
        self._self_healing = self_healing
        self._hitl_stream = hitl_stream
        # Phase 0.2 — optional HITL transport (aegis.hitl.DashboardHITL): the
        # card is filed as an ACP dashboard approval and the decision comes
        # back through sync_hitl(). None → the stdout card, as before.
        self._hitl = hitl
        # Per-minute rate limit for high-impact actions; bounds blast radius
        # if the agent is itself compromised. Counters reset by external scheduler in prod.
        self._high_impact_counter = 0
        self._high_impact_max = 10

    def execute(self, chain: EvidenceChain) -> ResponseSummary:
        from ..shared import observability as obs

        with obs.span("aegis.response.execute",
                      alert_id=chain.alert_id,
                      actions_count=len(chain.recommended_actions)):
            summary = ResponseSummary(alert_id=chain.alert_id)
            for action in chain.recommended_actions:
                obs.record_action_proposed(action.action_type, action.requires_hitl)
                decision = self._dispatch(action, chain)
                if decision.status == "executed":
                    summary.executed.append(decision)
                    obs.record_action_executed()
                elif decision.status == "queued_for_hitl":
                    summary.hitl_queue.append(decision)
                    obs.record_action_hitl_queued()
                    self._file_hitl(action, chain, decision)
        return summary

    def _file_hitl(self, action: RecommendedAction, chain: EvidenceChain,
                   decision: ExecutedAction) -> None:
        """Dashboard approval when a transport is configured and reachable,
        else the stdout card. Never raises — HITL routing must not lose the
        decision record already in ``summary.hitl_queue``."""
        approval_id = None
        if self._hitl is not None:
            try:
                approval_id = self._hitl.request(action, chain)
            except Exception as e:  # noqa: BLE001
                approval_id = None
                print(f"[HITL] dashboard transport failed ({type(e).__name__}); using stdout card",
                      file=self._hitl_stream)
        if approval_id:
            decision.note = f"{decision.note} | dashboard approval {approval_id}"
            return
        self._print_hitl_card(action, chain)

    def sync_hitl(self, **kwargs) -> list:
        """Pull decisions from the dashboard: approved actions run through
        ``approve()``, rejections are recorded. Returns the decisions made."""
        if self._hitl is None:
            return []
        return self._hitl.sync(self, **kwargs)

    # ---- decision logic ------------------------------------------------

    def _dispatch(self, action: RecommendedAction, chain: EvidenceChain) -> ExecutedAction:
        # Always-HITL list takes precedence
        if action.action_type in _ALWAYS_HITL_ACTIONS:
            return ExecutedAction(action=action, status="queued_for_hitl",
                                  note=f"Action {action.action_type} requires HITL by policy")

        if action.requires_hitl:
            return ExecutedAction(action=action, status="queued_for_hitl",
                                  note="Action explicitly flagged HITL by upstream agent")

        if action.action_type in _AUTO_SAFE_ACTIONS:
            return self._execute_auto(action)

        # Unknown action class → safe-by-default
        return ExecutedAction(action=action, status="queued_for_hitl",
                              note=f"Unknown action class {action.action_type}; routing to HITL")

    def _execute_auto(self, action: RecommendedAction) -> ExecutedAction:
        # Walking-skeleton mock: log only. Production: call firewall / IAM /
        # EDR APIs with workload-identity creds + audit log.
        return ExecutedAction(
            action=action,
            status="executed",
            note=f"[mock-auto] {action.action_type} on {action.target}",
        )

    # ---- HITL card -----------------------------------------------------

    def _print_hitl_card(self, action: RecommendedAction, chain: EvidenceChain) -> None:
        print(
            f"\n[HITL APPROVAL REQUEST]  alert={chain.alert_id}\n"
            f"  Action:     {action.action_type} -> {action.target}\n"
            f"  Confidence: {action.confidence:.2f}  Verdict: {chain.verdict}  Conf: {chain.confidence:.2f}\n"
            f"  Reason:     {action.reasoning}\n"
            f"  Evidence:   {len(chain.evidence)} items, {len(chain.specialist_invocations)} specialists\n"
            f"  --> approve via: pomerium/servicenow/aegis-respond ({chain.alert_id})\n",
            file=self._hitl_stream,
        )

    # ---- approval path (when human approves through ticket) ----------

    def approve(self, action: RecommendedAction, approver: str,
                source_alert_id: Optional[str] = None) -> ExecutedAction:
        if self._high_impact_counter >= self._high_impact_max:
            return ExecutedAction(
                action=action, status="skipped",
                note=f"Rate-limit reached ({self._high_impact_max} high-impact actions in window); "
                     "blast-radius cap activated",
            )
        self._high_impact_counter += 1
        # Route to the right back-end
        if action.action_type == "trigger_self_heal" and self._self_healing:
            self._self_healing.handle_compromise(action.target, source_alert=source_alert_id)
            return ExecutedAction(action=action, status="executed",
                                  note=f"Self-heal triggered (approved by {approver})")
        if action.action_type == "isolate" and self._self_healing:
            # Treat isolate as a precursor to heal: snapshot+sever, hold respawn for human
            self._self_healing.snapshot_and_sever(action.target, source_alert=source_alert_id)
            return ExecutedAction(action=action, status="executed",
                                  note=f"Host isolated (approved by {approver})")
        # Generic high-impact: log it (prod: real API call)
        return ExecutedAction(action=action, status="executed",
                              note=f"[mock] {action.action_type} on {action.target} approved by {approver}")
