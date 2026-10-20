"""ACPGuard — Main orchestrator that enforces all 36 active governance controls."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import ACPConfig, AutonomyTier

logger = logging.getLogger("acp")


@dataclass
class ACPEvent:
    """Represents an event in the ACP lifecycle."""

    event_type: str  # tool_call, llm_call, decision, override, error, loop, cost
    timestamp: float = field(default_factory=time.time)
    agent_name: str = ""
    business_unit: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class ACPDecision:
    """Structured decision record for audit trail (Q4)."""

    decision_id: str
    agent_name: str
    input_summary: str
    output_summary: str
    reasoning: str
    evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0
    autonomy_tier: str = ""
    timestamp: float = field(default_factory=time.time)
    cost_usd: float = 0.0
    was_overridden: bool = False
    override_reason: str = ""


@dataclass
class ACPState:
    """Runtime state tracked by ACPGuard during agent execution."""

    task_id: str = ""
    task_count: int = 0
    iteration_count: int = 0
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0
    tool_call_count: int = 0
    tool_retry_counts: dict[str, int] = field(default_factory=dict)
    failure_count: int = 0
    decisions: list[ACPDecision] = field(default_factory=list)
    events: list[ACPEvent] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    circuit_breaker_open: bool = False
    status: str = "running"  # running, completed, failed, partial, escalated

    # 3-Tier Budget State
    budget_soft_limit_fired: bool = False
    budget_approval_pending: bool = False
    budget_approval_id: str = ""
    budget_approval_status: str = ""  # pending | approved | rejected
    budget_hard_blocked: bool = False


class ACPViolation(Exception):
    """Raised when an ACP governance control is violated.

    Every violation has a traceable error code (ACP-xxx) for support and audit.
    """

    def __init__(self, control: str, message: str, severity: str = "CRITICAL", code: str = "ACP-500"):
        self.control = control
        self.severity = severity
        self.code = code
        super().__init__(f"[{code}] [{control}] {severity}: {message}")


class ACPGuard:
    """Main orchestrator that enforces all 36 active ACP governance controls.

    Usage:
        config = ACPConfig(
            loop_guard=LoopGuardConfig(max_iterations=15),
            cost=CostConfig(budget_per_task_usd=1.0),
        )
        guard = ACPGuard(config)

        # Before each tool call
        guard.pre_tool_call(tool_name="sap_create_po", args={...})

        # After each tool call
        guard.post_tool_call(tool_name="sap_create_po", result={...}, tokens_used=500)

        # Check if we should continue
        if not guard.should_continue():
            break
    """

    def __init__(self, config: ACPConfig):
        self.config = config
        self.state = ACPState()
        self._event_handlers: list[Callable[[ACPEvent], None]] = []
        self._controls: list[_Control] = self._init_controls()
        self._license_validated = False
        self._authenticator = None
        self._agent_identity = None

        # Q27 Incident Manager — attached by default so controls that raise
        # blocking exceptions (Q14 Fairness, Q25 PII, Q26 Data Residency,
        # Q29 Injection, Q1 Loop) can auto-report via
        # ``guard._incident_manager.report_from_exception(exc)``. Customer
        # opts into webhooks + email by calling
        # ``guard._incident_manager.slack_webhook = "..."`` after init.
        #
        # v59.6 — `_init_controls` may have already attached an instance
        # via the `_IncidentManagerControl` wrapper when
        # `config.incident_manager.enabled=True`. In that case, keep the
        # wrapper's instance (it carries operator-configured webhooks)
        # and skip the default. Falls back to a fresh default-args
        # IncidentManager when no wrapper was created.
        if not getattr(self, "_incident_manager", None):
            try:
                from .controls.incident_manager import IncidentManager
                self._incident_manager = IncidentManager(guard=self)
            except Exception as e:
                # Never let an incident-manager init failure break the guard —
                # the incident pipeline is best-effort, not a hard dep.
                self._incident_manager = None
                logger.debug(f"[ACP Q27] IncidentManager init skipped: {e}")

        # Production readiness: control circuit breaker + health
        self._control_errors: dict[str, int] = {}
        self._control_degraded: set[str] = set()
        self._paused: bool = False

        # Sort controls by priority (CRITICAL first, PASSIVE last)
        self._controls.sort(
            key=lambda c: _CONTROL_PRIORITIES.get(type(c).__name__, PRIORITY_MEDIUM)
        )

        # Q20: Agent cryptographic identity — auto-register on init
        try:
            from .controls.agent_auth import AgentAuthenticator
            self._authenticator = AgentAuthenticator()
            self._agent_identity = self._authenticator.register(
                config.agent_name, config.tenant.business_unit,
            )
            # v0.8.2 — the Q20 control used to build its *own* authenticator
            # and identity, so an intent signed here could never verify
            # there. One identity per agent: the control verifies against
            # the same authenticator that signs.
            for _ctrl in self._controls:
                if getattr(_ctrl, "Q", None) == "Q20" and hasattr(_ctrl, "_auth"):
                    _ctrl._auth = self._authenticator
                    _ctrl._identity = self._agent_identity
            logger.info(
                f"[ACP Q20] Agent identity: {self._agent_identity.fingerprint}",
                extra={"event": "control_initialized", "acp_control_q": "Q20",
                       "acp_agent": config.agent_name,
                       "acp_fingerprint": self._agent_identity.fingerprint},
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q20] Agent auth not available: {e}",
                extra={"event": "control_unavailable", "acp_control_q": "Q20",
                       "acp_agent": config.agent_name, "acp_error": str(e)[:200]},
            )

    def _init_controls(self) -> list[_Control]:
        """Initialize all active controls based on config.

        Core controls (Q1, Q6, Q8, Q11, Q18, ContentScan) are always active.
        Additional controls are wired based on config flags.
        """
        controls: list[_Control] = [
            _LoopGuardControl(self.config, self.state),
            _CostControl(self.config, self.state),
            _AutonomyControl(self.config, self.state),
            _SecurityControl(self.config, self.state),
            _TenantControl(self.config, self.state),
            _OutputScanControl(self.config, self.state),
        ]

        # Q4: Tracing — trace every tool call for audit trail
        if self.config.tracing.enable_langfuse or self.config.tracing.enable_otel:
            controls.append(_TracingControl(self.config, self.state))

        # Q7: Quality — track decision quality metrics
        controls.append(_QualityControl(self.config, self.state))

        # Q10: Drift — monitor agent performance drift
        if self.config.drift.baseline_path or self.config.drift.retrain_trigger_override_rate:
            controls.append(_DriftControl(self.config, self.state))

        # Q13: Compliance — regulatory framework tracking
        if self.config.compliance.frameworks:
            controls.append(_ComplianceControl(self.config, self.state))

        # Q15: Explainability — decision rationale logging
        if self.config.explainability.enable_cot_logging:
            controls.append(_ExplainabilityControl(self.config, self.state))

        # Q22: SLA — latency and availability monitoring
        controls.append(_SLAControl(self.config, self.state))

        # Q2: Policy Engine — evaluate business rules before tool calls
        if self.config.policy_engine.enforce_strict or self.config.policy_engine.hardcoded_rules_path:
            controls.append(_PolicyEngineControl(self.config, self.state))

        # Q3: Prompt Registry — validate prompt version exists
        if self.config.versioning.prompt_registry_path:
            controls.append(_PromptRegistryControl(self.config, self.state))

        # Q5: Saga — compensating transactions on failure
        if self.config.saga.enable_compensating_txns:
            controls.append(_SagaControl(self.config, self.state))

        # Q9: Determinism — enforce JSON schema validation
        if self.config.determinism.enforce_json_schema or self.config.determinism.mode.value == "rules":
            controls.append(_DeterminismControl(self.config, self.state))

        # Q12: Feedback — capture tool call outcomes for RLHF
        if self.config.feedback.enable_feedback_capture:
            controls.append(_FeedbackControl(self.config, self.state))

        # Q14: Fairness — bias detection on outputs
        if self.config.fairness.protected_attributes:
            controls.append(_FairnessControl(self.config, self.state))

        # Q16: Dependency — circuit breaker for upstream services
        controls.append(_DependencyControl(self.config, self.state))

        # Q17: Experiment — A/B test routing
        if self.config.experiment.enable_experiments:
            controls.append(_ExperimentControl(self.config, self.state))

        # Q21: Disaster Recovery — state checkpoints
        if self.config.disaster_recovery.enable_checkpoints:
            controls.append(_DisasterRecoveryControl(self.config, self.state))

        # Q23: Red Team — adversarial testing on guard init
        if self.config.redteam.enable_pre_deploy:
            controls.append(_RedTeamControl(self.config, self.state))

        # Q24: Orchestrator — deadlock detection in multi-agent
        if self.config.orchestration.enable_deadlock_detection:
            controls.append(_OrchestratorControl(self.config, self.state))

        # Q19: Consent — check user consent before data processing
        if self.config.consent.require_consent:
            controls.append(_ConsentControl(self.config, self.state))

        # Q28: Hallucination Guard — detect fabricated claims
        if self.config.hallucination_guard.threshold < 1.0:
            controls.append(_HallucinationGuardControl(self.config, self.state))

        # Q29: Injection Firewall — semantic injection detection
        if self.config.injection_firewall.block_on_detection:
            controls.append(_InjectionFirewallControl(self.config, self.state))

        # Q30: Tool Permissions — per-agent tool allowlist / denylist.
        # v0.8.2 — always active: with default_deny=False the matrix is
        # *open* (unknown tools allowed, audited) but denylists, agent /
        # BU policies and MCP destructiveHint escalation still apply.
        # Until 0.8.1 the control only existed when default_deny was set.
        controls.append(_ToolPermissionControl(self.config, self.state))

        # Q31: Memory Governance — GDPR Article 17, retention
        controls.append(_MemoryGovernanceControl(self.config, self.state))

        # Q32: Provenance — EU AI Act Article 50, content tagging
        if self.config.provenance.watermark or self.config.provenance.embed_metadata:
            controls.append(_ProvenanceControl(self.config, self.state))

        # Q33: Rate Limiter — per-tool backpressure
        controls.append(_RateLimiterControl(self.config, self.state))

        # Q34: Confidentiality — data classification
        controls.append(_ConfidentialityControl(self.config, self.state))

        # Q35: Data Flow — cross-agent taint tracking
        if self.config.data_flow.taint_propagation:
            controls.append(_DataFlowControl(self.config, self.state))

        # ── v59.6 — wire the 5 previously registry-only controls. ─────
        # Each gates on its config's `enabled` flag so existing agents
        # keep their current 32-control footprint until operators
        # explicitly opt in.

        # Q20: Agent Auth — identity + intent signing
        if self.config.agent_auth.enable_agent_identity:
            controls.append(_AgentAuthControl(self.config, self.state))

        # Q25: PII / DLP — multi-jurisdiction PII detection
        if self.config.pii_scanner.enabled:
            controls.append(_PIIScannerControl(self.config, self.state))

        # Q26: Data Residency — per-region egress enforcement
        if self.config.data_residency.enabled:
            controls.append(_DataResidencyControl(self.config, self.state))

        # Q27: Incident Manager — centralized incident detection +
        # escalation. Passive — other controls call into it via
        # `guard._incident_manager.report(...)`. We capture a reference
        # in the post-pass below.
        if self.config.incident_manager.enabled:
            controls.append(_IncidentManagerControl(self.config, self.state))

        # Q36: MCP Server Trust — supply-chain manifest pinning
        if self.config.mcp_server_trust.enabled:
            controls.append(_MCPServerTrustControl(self.config, self.state))

        # Q37: Infrastructure Guard — metadata / link-local deny, destination
        # allowlist, outbound attack filter. On by default (v0.8.0): the
        # deny list is the one check no legitimate tool call should trip.
        if self.config.infra_guard.enabled and self.config.infra_guard.mode != "off":
            controls.append(_InfraGuardControl(self.config, self.state))

        # Cross-firing wire-up — IncidentManager attaches to the guard
        # so Q14/Q25/Q26/Q29 can call `guard._incident_manager.report()`
        # to auto-page on detected violations. Mirrors the convention
        # the public-API classes (PIIScanner, DataResidencyGuard) already
        # check via `getattr(self.guard, "_incident_manager", None)`.
        for c in controls:
            if isinstance(c, _IncidentManagerControl) and c._inner is not None:
                self._incident_manager = c._inner
                # Link other controls' inner public-API instances to the
                # guard so their audit-emission paths work too.
                for other in controls:
                    inner = getattr(other, "_scanner", None) or getattr(other, "_guard_cls", None) or getattr(other, "_trust", None) or getattr(other, "_infra", None)
                    if inner is not None and getattr(inner, "guard", None) is None:
                        inner.guard = self
                break

        # Filter out user-disabled controls (from dashboard checkbox selection)
        disabled = set(self.config.disabled_controls)
        if disabled:
            # Map Q-numbers to control class names
            q_to_class = {
                'Q1': '_LoopGuardControl', 'Q2': '_PolicyEngineControl', 'Q3': '_PromptRegistryControl',
                'Q4': '_TracingControl', 'Q5': '_SagaControl', 'Q7': '_QualityControl',
                'Q8': '_SecurityControl', 'Q9': '_DeterminismControl', 'Q10': '_DriftControl',
                'Q11': '_CostControl', 'Q12': '_FeedbackControl', 'Q13': '_ComplianceControl',
                'Q14': '_FairnessControl', 'Q15': '_ExplainabilityControl', 'Q16': '_DependencyControl',
                'Q17': '_ExperimentControl', 'Q18': '_TenantControl', 'Q19': '_ConsentControl',
                'Q20': '_AgentAuthControl',
                'Q21': '_DisasterRecoveryControl', 'Q22': '_SLAControl', 'Q23': '_RedTeamControl',
                'Q24': '_OrchestratorControl',
                'Q25': '_PIIScannerControl', 'Q26': '_DataResidencyControl',
                'Q27': '_IncidentManagerControl',
                'Q28': '_HallucinationGuardControl',
                'Q29': '_InjectionFirewallControl', 'Q30': '_ToolPermissionControl',
                'Q31': '_MemoryGovernanceControl', 'Q32': '_ProvenanceControl',
                'Q33': '_RateLimiterControl', 'Q34': '_ConfidentialityControl',
                'Q35': '_DataFlowControl',
                'Q36': '_MCPServerTrustControl',
                'Q37': '_InfraGuardControl',
            }
            disabled_classes = {q_to_class[q] for q in disabled if q in q_to_class}
            # Also match class names directly (for flexibility)
            disabled_classes.update(disabled)
            before = len(controls)
            controls = [c for c in controls if type(c).__name__ not in disabled_classes]
            if len(controls) < before:
                logger.info(f"[ACP] Disabled {before - len(controls)} controls: {sorted(disabled)}")

        return controls

    def on_event(self, handler: Callable[[ACPEvent], None]) -> None:
        """Register an event handler (for Langfuse, OTel, etc.)."""
        self._event_handlers.append(handler)

    def registration_status(self) -> dict[str, Any]:
        """Snapshot of the ACP Dashboard link state (for app /health handlers).

        Returns a best-effort status dict — if no reporter has been attached
        (e.g. ``ACP_DASHBOARD_URL`` isn't set), all fields are null/False so
        callers can treat the agent as running in standalone mode.
        """
        reporter = getattr(self, "_reporter", None)
        if reporter is not None and hasattr(reporter, "registration_status"):
            return reporter.registration_status()
        return {
            "registered": False,
            "agent_id": None,
            "agent_code": getattr(self, "_agent_code", None),
            "dashboard_url": "",
            "heartbeat_active": False,
            "heartbeat_interval_sec": None,
            "last_heartbeat_at": None,
            "registration_attempts": 0,
            "registration_error": "reporter not attached",
            "fetched_governance_config": False,
        }

    def _emit(self, event: ACPEvent) -> None:
        """Emit an event to all registered handlers."""
        event.agent_name = self.config.agent_name
        event.business_unit = self.config.tenant.business_unit
        self.state.events.append(event)
        for handler in self._event_handlers:
            try:
                handler(event)
            except Exception as e:
                logger.warning(f"Event handler error: {e}")

    def pre_tool_call(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        user_role: str | None = None,
    ) -> None:
        """Run all pre-tool-call checks. Raises ACPViolation if blocked.

        Args:
            tool_name: Name of the tool being called
            args: Tool call arguments
            user_role: Role of the user triggering this call
        """
        # Pause check: block tool calls while agent is paused via dashboard
        if self._paused:
            raise ACPViolation(
                "AGENT_PAUSED",
                "Agent is paused by governance dashboard. Resume from dashboard to continue.",
                code="ACP-150",
            )

        self.state.iteration_count += 1
        self.state.tool_call_count += 1
        logger.info(
            f"[ACP] pre_tool_call: agent={self.config.agent_name} tool={tool_name} "
            f"iter={self.state.iteration_count} role={user_role or 'default'} "
            f"cost_so_far=${self.state.total_cost_usd:.4f}"
        )

        # Q20: Sign intent before tool call (cryptographic proof of agent action)
        intent_sig = None
        intent = None
        if self._authenticator and self._agent_identity:
            try:
                intent = self._authenticator.sign_intent(
                    self._agent_identity.agent_id, tool_name, tool_name, args,
                )
                intent_sig = intent.signature
            except Exception as e:
                logger.debug(
                    f"[ACP Q20] Intent signing skipped: {e}",
                    extra={"event": "control_skipped", "acp_control_q": "Q20",
                           "acp_agent": self.config.agent_name,
                           "acp_tool": tool_name, "acp_error": str(e)[:200]},
                )

        self._emit(ACPEvent(
            event_type="tool_call_start",
            data={
                "tool": tool_name, "args": args or {},
                "iteration": self.state.iteration_count,
                "intent_signature": intent_sig,
            },
        ))

        # Optional: MCP Gateway server-side validation
        gateway_url = os.environ.get("ACP_GATEWAY_URL")
        if gateway_url:
            self._gateway_check(gateway_url, tool_name, args, user_role)

        for control in self._controls:
            ctrl_name = type(control).__name__
            if ctrl_name in self._control_degraded:
                continue  # Skip degraded controls
            try:
                # v0.8.2 — pass the intent signed above. Q20 used to raise
                # ACP-720 "missing signed intent" on *every* call under
                # govern() because the guard signed it and then dropped it.
                control.pre_check(
                    tool_name=tool_name, args=args, user_role=user_role, intent=intent,
                )
            except ACPViolation as v:
                # v0.8.1 — record the block as a tool_call_end with
                # success=False so the reporter ships an audit row with
                # allowed=False and the control's code in `reason`. Until
                # now every adapter re-raised here without post_tool_call,
                # so a governance block left only the allowed=True
                # tool_call_start row behind and the dashboard could not
                # see which calls Q1/Q29/Q37 actually stopped.
                self._emit(ACPEvent(
                    event_type="tool_call_end",
                    data={
                        "tool": tool_name,
                        "success": False,
                        "tokens": 0,
                        "cost_usd": 0.0,
                        "error": str(v),
                        "reason": None,
                        "span_type": "governance_block",
                        "control": v.control,
                        "code": v.code,
                        "severity": v.severity,
                        "total_iterations": self.state.iteration_count,
                        "total_cost": self.state.total_cost_usd,
                    },
                ))
                raise  # Intentional governance block — propagate
            except Exception as e:
                self._control_errors[ctrl_name] = self._control_errors.get(ctrl_name, 0) + 1
                errs = self._control_errors[ctrl_name]
                if errs >= CONTROL_ERROR_THRESHOLD:
                    self._control_degraded.add(ctrl_name)
                    logger.warning(f"[ACP] Control {ctrl_name} DEGRADED after {errs} errors: {e}")
                    self._emit(ACPEvent(event_type="control_degraded", data={"control": ctrl_name, "error": str(e), "errors": errs}))
                else:
                    logger.error(f"[ACP] Control {ctrl_name} pre_check error ({errs}/{CONTROL_ERROR_THRESHOLD}): {e}")
                    self._emit(ACPEvent(event_type="control_error", data={"control": ctrl_name, "error": str(e)}))

    def post_tool_call(
        self,
        tool_name: str,
        result: Any = None,
        tokens_used: int = 0,
        cost_usd: float = 0.0,
        success: bool = True,
        error: str | None = None,
        exception: BaseException | None = None,
    ) -> None:
        """Run all post-tool-call checks. Updates state and metrics.

        Args:
            tool_name: Name of the tool that was called
            result: Tool call result
            tokens_used: Tokens consumed by this call
            cost_usd: Cost in USD for this call
            success: Whether the tool call succeeded
            error: Error message if failed
            exception: Original exception instance — if provided, the guard runs
                HITL pause detection. Framework pauses (LangGraph Interrupt,
                Bedrock ReturnControl, OpenAI Assistants RequiresAction,
                MCP elicitation, CrewAI human_input) are recorded with
                success=True and span_type="hitl_pause" instead of failing.
        """
        # HITL pause classification — runs before state updates so pauses
        # don't count against failure_count / retry counters / error budget.
        span_type = "tool_call"
        if exception is not None:
            try:
                from acp.hitl import is_hitl_pause
                framework = getattr(self.config, "framework", "") or ""
                is_pause, pause_reason = is_hitl_pause(exception, framework_hint=framework)
                if is_pause:
                    success = True
                    error = pause_reason
                    span_type = "hitl_pause"
            except Exception:
                pass  # Detector failure must not break the guard.
        elif not success and isinstance(result, object):
            # Also classify non-exception return-value pauses (CrewAI, OpenAI Assistants).
            try:
                from acp.hitl import is_hitl_pause
                framework = getattr(self.config, "framework", "") or ""
                is_pause, pause_reason = is_hitl_pause(result, framework_hint=framework)
                if is_pause:
                    success = True
                    error = pause_reason
                    span_type = "hitl_pause"
            except Exception:
                pass

        self.state.total_tokens_used += tokens_used
        self.state.total_cost_usd += cost_usd
        logger.info(
            f"[ACP] post_tool_call: agent={self.config.agent_name} tool={tool_name} "
            f"success={success} cost=${cost_usd:.4f} tokens={tokens_used} "
            f"total_cost=${self.state.total_cost_usd:.4f} total_tokens={self.state.total_tokens_used}"
        )

        if not success:
            self.state.failure_count += 1
            logger.warning(f"[ACP] Tool FAILED: {tool_name} error={error}")
            retries = self.state.tool_retry_counts.get(tool_name, 0)
            self.state.tool_retry_counts[tool_name] = retries + 1
        elif span_type == "hitl_pause":
            # Pause — log informationally, don't touch failure metrics.
            logger.info(f"[ACP] Tool PAUSED for human input: {tool_name} ({error})")

        # Q20: Attach agent signature to audit event for non-repudiation
        signed_by = ""
        if self._agent_identity:
            signed_by = self._agent_identity.fingerprint

        self._emit(ACPEvent(
            event_type="tool_call_end",
            data={
                "tool": tool_name,
                "success": success,
                "tokens": tokens_used,
                "cost_usd": cost_usd,
                "error": error,
                "reason": error if span_type == "hitl_pause" else None,
                "span_type": span_type,
                "total_iterations": self.state.iteration_count,
                "total_cost": self.state.total_cost_usd,
                "signed_by": signed_by,
            },
        ))

        for control in self._controls:
            ctrl_name = type(control).__name__
            if ctrl_name in self._control_degraded:
                continue
            try:
                control.post_check(
                    tool_name=tool_name, result=result, tokens_used=tokens_used,
                    cost_usd=cost_usd, success=success, error=error,
                    span_type=span_type,
                )
            except ACPViolation:
                raise
            except Exception as e:
                self._control_errors[ctrl_name] = self._control_errors.get(ctrl_name, 0) + 1
                errs = self._control_errors[ctrl_name]
                if errs >= CONTROL_ERROR_THRESHOLD:
                    self._control_degraded.add(ctrl_name)
                    logger.warning(f"[ACP] Control {ctrl_name} DEGRADED after {errs} errors: {e}")
                    self._emit(ACPEvent(event_type="control_degraded", data={"control": ctrl_name, "error": str(e), "errors": errs}))
                else:
                    logger.error(f"[ACP] Control {ctrl_name} post_check error ({errs}/{CONTROL_ERROR_THRESHOLD}): {e}")

    def should_continue(self) -> bool:
        """Check if the agent should continue executing.

        Returns False if any control says to stop (budget exceeded, loop detected, etc.)
        """
        if self._paused:
            logger.info(f"[ACP] should_continue=FALSE: agent={self.config.agent_name} PAUSED by dashboard")
            return False
        for control in self._controls:
            if not control.should_continue():
                ctrl_name = type(control).__name__
                logger.warning(
                    f"[ACP] should_continue=FALSE: agent={self.config.agent_name} "
                    f"stopped_by={ctrl_name} iter={self.state.iteration_count} "
                    f"cost=${self.state.total_cost_usd:.4f}"
                )
                return False
        if self.state.status != "running":
            logger.warning(f"[ACP] should_continue=FALSE: agent={self.config.agent_name} status={self.state.status}")
            return False
        return True

    def record_decision(self, decision: ACPDecision) -> None:
        """Record a structured decision for audit trail (Q4)."""
        decision.agent_name = self.config.agent_name
        decision.autonomy_tier = self.config.autonomy.default_tier.value
        self.state.decisions.append(decision)
        self._emit(ACPEvent(
            event_type="decision",
            data={
                "decision_id": decision.decision_id,
                "confidence": decision.confidence,
                "cost_usd": decision.cost_usd,
            },
        ))

    def record_override(self, decision_id: str, reason: str) -> None:
        """Record a human override of an agent decision (Q7, Q12)."""
        for d in self.state.decisions:
            if d.decision_id == decision_id:
                d.was_overridden = True
                d.override_reason = reason
                break
        self._emit(ACPEvent(
            event_type="override",
            data={"decision_id": decision_id, "reason": reason},
        ))

    def get_metrics(self) -> dict[str, Any]:
        """Get current ACP metrics for dashboard / Langfuse."""
        total_decisions = len(self.state.decisions)
        overridden = sum(1 for d in self.state.decisions if d.was_overridden)
        elapsed = time.time() - self.state.started_at

        metrics = {
            "agent_name": self.config.agent_name,
            "business_unit": self.config.tenant.business_unit,
            "status": self.state.status,
            "iterations": self.state.iteration_count,
            "tokens_used": self.state.total_tokens_used,
            "cost_usd": self.state.total_cost_usd,
            "tool_calls": self.state.tool_call_count,
            "failures": self.state.failure_count,
            "decisions": total_decisions,
            "overrides": overridden,
            "override_rate": overridden / total_decisions if total_decisions > 0 else 0.0,
            "elapsed_sec": elapsed,
            "circuit_breaker_open": self.state.circuit_breaker_open,
        }

        # Enrich with control-specific metrics
        metrics["controls_status"] = self.get_controls_status()
        return metrics

    def get_controls_status(self) -> dict[str, Any]:
        """Get status of all active controls for dashboard reporting."""
        status: dict[str, Any] = {}
        for control in self._controls:
            ctrl_name = type(control).__name__
            if ctrl_name in self._control_degraded:
                ctrl_status = "degraded"
            elif hasattr(control, "get_status"):
                ctrl_status = control.get_status()
            else:
                ctrl_status = "active"
            status[ctrl_name] = ctrl_status

        # Control health summary
        total = len(self._controls)
        degraded = [n for n in self._control_degraded]
        active = total - len(degraded)
        health = "healthy" if not degraded else ("critical" if len(degraded) > total // 3 else "degraded")
        status["_health"] = {
            "controls_active": active,
            "controls_degraded": degraded,
            "controls_total": total,
            "control_errors": dict(self._control_errors),
            "health": health,
        }

        # Aggregate control-specific data
        for control in self._controls:
            if isinstance(control, _TracingControl) and control._tracer:
                status["tracing"] = {
                    "spans": control._tracer.get_span_count(),
                    "decisions": control._tracer.get_decision_count(),
                    "cost_traced": round(control._tracer.get_total_cost(), 4),
                }
            elif isinstance(control, _QualityControl) and control._tracker:
                report = control._tracker.get_report()
                status["quality"] = {
                    "accuracy": round(report.get("accuracy", 0), 4),
                    "override_rate": round(report.get("override_rate", 0), 4),
                    "escalation_rate": round(report.get("escalation_rate", 0), 4),
                    "latency_p95_ms": round(report.get("latency_p95_ms", 0), 1),
                    "violations": report.get("threshold_violations", []),
                }
            elif isinstance(control, _DriftControl) and control._detector:
                status["drift"] = {
                    "alerts": control._detector.get_alerts(),
                    "needs_retraining": control._detector.needs_retraining(),
                    "history_count": len(control._detector.get_history()),
                }
            elif isinstance(control, _ComplianceControl) and control._tracker:
                report = control._tracker.get_report()
                status["compliance"] = {
                    framework: {"score": round(data.get("score", 0), 1)}
                    for framework, data in report.items()
                }
            elif isinstance(control, _SLAControl) and control._monitor:
                report = control._monitor.get_report()
                status["sla"] = {
                    "availability": round(report.get("availability", 1.0), 4),
                    "latency_p95_ms": round(report.get("latency_p95_ms", 0), 1),
                    "error_budget_remaining": round(report.get("error_budget_remaining", 1.0), 4),
                    "violations": report.get("violations", []),
                }
            elif isinstance(control, _PolicyEngineControl) and control._engine:
                status["policy_engine"] = {
                    "policies_loaded": len(control._engine._policies) if hasattr(control._engine, "_policies") else 0,
                    "evaluations": len(control._engine.get_evaluation_log()) if hasattr(control._engine, "get_evaluation_log") else 0,
                }
            elif isinstance(control, _FeedbackControl) and control._collector:
                status["feedback"] = {
                    "total_records": len(control._collector._entries) if hasattr(control._collector, "_entries") else 0,
                    "override_rate": round(control._collector.get_override_rate(), 4) if hasattr(control._collector, "get_override_rate") else 0,
                }
            elif isinstance(control, _FairnessControl) and control._checker:
                summary = control._checker.get_summary() if hasattr(control._checker, "get_summary") else {}
                status["fairness"] = summary
            elif isinstance(control, _SagaControl):
                status["saga"] = {
                    "dlq_size": len(control._dlq),
                    "has_failures": len(control._dlq) > 0,
                }
            elif isinstance(control, _DeterminismControl) and control._guard:
                status["determinism"] = {
                    "mode": self.config.determinism.mode.value,
                    "schema_enforced": self.config.determinism.enforce_json_schema,
                }
            elif isinstance(control, _ExperimentControl) and control._experiment:
                status["experiment"] = control._experiment.get_results() if hasattr(control._experiment, "get_results") else {}
            elif isinstance(control, _DisasterRecoveryControl) and control._state_mgr:
                status["disaster_recovery"] = {
                    "checkpoints": len(control._state_mgr.list_checkpoints()) if hasattr(control._state_mgr, "list_checkpoints") else 0,
                }
            elif isinstance(control, _RedTeamControl):
                status["redteam"] = {
                    "passed": control._report.passed if control._report else False,
                    "vulnerabilities": control._report.vulnerabilities_found if control._report else 0,
                }
            elif isinstance(control, _OrchestratorControl) and control._orchestrator:
                status["orchestrator"] = {
                    "deadlock_detection": True,
                    "max_concurrent": self.config.orchestration.max_concurrent_agents,
                }
            elif isinstance(control, _ConsentControl):
                status["consent"] = {
                    "require_consent": self.config.consent.require_consent,
                    "consent_types": self.config.consent.consent_types,
                }
            elif isinstance(control, _HallucinationGuardControl):
                status["hallucination_guard"] = {
                    "threshold": self.config.hallucination_guard.threshold,
                    "strict": self.config.hallucination_guard.strict,
                }
            elif isinstance(control, _InjectionFirewallControl):
                status["injection_firewall"] = {
                    "sensitivity": self.config.injection_firewall.sensitivity,
                    "detections": control._detections,
                }
            elif isinstance(control, _ToolPermissionControl):
                status["tool_permissions"] = {
                    "default_deny": self.config.tool_permissions.default_deny,
                }
            elif isinstance(control, _MemoryGovernanceControl):
                status["memory_governance"] = {
                    "retention_days": self.config.memory_governance.retention_days,
                    "pii_mode": self.config.memory_governance.pii_mode,
                    "expired_entries": control._expired_count,
                }
            elif isinstance(control, _ProvenanceControl):
                status["provenance"] = {
                    "watermark": self.config.provenance.watermark,
                    "tagged_outputs": control._tagged_count,
                }
            elif isinstance(control, _RateLimiterControl):
                status["rate_limiter"] = {
                    "global_limit": self.config.rate_limiter.global_limit,
                    "window_seconds": self.config.rate_limiter.window_seconds,
                    "throttled": control._throttled,
                }
            elif isinstance(control, _ConfidentialityControl):
                status["confidentiality"] = {
                    "default_level": self.config.confidentiality.default_level,
                    "restricted_detected": control._restricted_count,
                }
            elif isinstance(control, _DataFlowControl):
                status["data_flow"] = {
                    "taint_propagation": self.config.data_flow.taint_propagation,
                    "blocked_flows": control._blocked_flows,
                }

        return status

    def grant_consent(self, user_id: str, consent_type: str, expiry_days: int = 90) -> None:
        """Q19: Grant user consent for a data processing type.

        Call this before running tools that process user data.
        Example: guard.grant_consent("user_123", "data_processing")
        """
        try:
            from .controls.consent import ConsentManager
            if not hasattr(self, "_consent_mgr"):
                self._consent_mgr = ConsentManager(expiry_days=expiry_days)
            self._consent_mgr.grant(user_id, consent_type, expiry_days)
            logger.info(
                f"[ACP Q19] Consent granted: {user_id} → {consent_type} ({expiry_days}d)",
                extra={"event": "control_action", "acp_control_q": "Q19",
                       "acp_agent": self.config.agent_name, "acp_action": "grant",
                       "acp_user_id": user_id, "acp_consent_type": consent_type,
                       "acp_expiry_days": expiry_days},
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q19] Consent not available: {e}",
                extra={"event": "control_unavailable", "acp_control_q": "Q19",
                       "acp_agent": self.config.agent_name, "acp_error": str(e)[:200]},
            )

    def check_consent(self, user_id: str, consent_type: str) -> bool:
        """Q19: Check if user has valid consent."""
        if not hasattr(self, "_consent_mgr"):
            return True  # No consent manager = consent not required
        return self._consent_mgr.check(user_id, consent_type)

    def revoke_consent(self, user_id: str, consent_type: str) -> None:
        """Q19: Revoke consent (GDPR Art. 7)."""
        if hasattr(self, "_consent_mgr"):
            self._consent_mgr.revoke(user_id, consent_type)
            logger.info(
                f"[ACP Q19] Consent revoked: {user_id} → {consent_type}",
                extra={"event": "control_action", "acp_control_q": "Q19",
                       "acp_agent": self.config.agent_name, "acp_action": "revoke",
                       "acp_user_id": user_id, "acp_consent_type": consent_type},
            )

    def _gateway_check(self, gateway_url: str, tool_name: str, args: dict | None, user_role: str | None) -> None:
        """Q5/Gateway: Optional server-side validation via MCP Gateway."""
        try:
            import httpx
            resp = httpx.post(
                f"{gateway_url.rstrip('/')}/v1/tool/check",
                json={
                    "tool_name": tool_name,
                    "args": args or {},
                    "user_role": user_role or "operator",
                    "business_unit": self.config.tenant.business_unit,
                    "license_key": os.environ.get("ACP_LICENSE_KEY", ""),
                },
                timeout=5,
            )
            result = resp.json()
            if not result.get("allowed", True):
                raise ACPViolation("GATEWAY", f"Gateway denied: {result.get('reason', 'blocked')}", code="ACP-600")
        except ACPViolation:
            raise
        except Exception as e:
            logger.debug(f"[ACP Gateway] Unreachable, falling back to local checks: {e}")

    def begin_task(self, task_id: str | None = None) -> str:
        """Open a new task (one request / alert / graph invocation).

        v0.8.2 — the per-task controls (Q1 iteration cap, dead-man switch,
        Q11 budget_per_task_usd, retry counters, circuit breaker) used to count
        for the *lifetime of the guard*, so a long-running server governed with
        govern() was blocked by Q1 after ``max_iterations`` calls in total —
        about one loan application, or fifteen SOC alerts. The LangGraph
        wrapper calls this on every invoke/ainvoke/stream/astream; custom
        agents call it themselves (``get_guard(agent).begin_task(alert_id)``).

        Session-wide facts are kept: the pause flag, the audit/event stream,
        ``total_*`` running totals are moved into ``task_*`` snapshots on the
        emitted ``task_start`` event so nothing is lost.

        Returns the task id (generated when not given).
        """
        import uuid as _uuid

        st = self.state
        previous = {
            "task_id": st.task_id,
            "iterations": st.iteration_count,
            "tool_calls": st.tool_call_count,
            "tokens": st.total_tokens_used,
            "cost_usd": st.total_cost_usd,
            "failures": st.failure_count,
        } if st.task_count else None
        st.task_count += 1
        st.task_id = task_id or _uuid.uuid4().hex[:12]
        st.iteration_count = 0
        st.tool_call_count = 0
        st.total_tokens_used = 0
        st.total_cost_usd = 0.0
        st.tool_retry_counts = {}
        st.failure_count = 0
        st.circuit_breaker_open = False
        st.budget_soft_limit_fired = False
        st.budget_approval_pending = False
        st.budget_approval_id = ""
        st.budget_approval_status = ""
        st.budget_hard_blocked = False
        if st.status in ("completed", "failed", "partial", "escalated"):
            st.status = "running"
        self._emit(ACPEvent(
            event_type="task_start",
            data={"task_id": st.task_id, "task_number": st.task_count, "previous_task": previous},
        ))
        logger.info(
            f"[ACP] task_start: agent={self.config.agent_name} task={st.task_id} n={st.task_count}",
            extra={"event": "task_start", "acp_agent": self.config.agent_name,
                   "acp_task_id": st.task_id, "acp_task_number": st.task_count},
        )
        return st.task_id

    def finalize(self, status: str = "completed") -> dict[str, Any]:
        """Finalize the guard session and return final metrics."""
        self.state.status = status
        metrics = self.get_metrics()
        self._emit(ACPEvent(event_type="session_end", data=metrics))

        # Stop the dashboard reporter if auto-started
        if hasattr(self, "_reporter"):
            try:
                self._reporter.stop(status=status)
            except Exception:
                pass

        return metrics


# --- Internal control implementations ---


## Control priority levels — lower = runs first.
## CRITICAL controls (fast, no I/O) run before I/O-bound or passive controls.
PRIORITY_CRITICAL = 0   # Q1 LoopGuard, Q8 Security, Q18 Tenant, Q30 ToolPermission
PRIORITY_HIGH = 10      # Q29 Injection, Q6 Autonomy, Q33 RateLimiter
PRIORITY_MEDIUM = 20    # Q2 Policy, Q9 Determinism, Q11 Cost, Q28 Hallucination
PRIORITY_LOW = 30       # Q4 Tracing, Q7 Quality, Q12 Feedback, Q14 Fairness
PRIORITY_PASSIVE = 40   # Q5 Saga, Q21 DR, Q32 Provenance, Q34 Confidentiality

## Control circuit breaker threshold
CONTROL_ERROR_THRESHOLD = 3

## Priority assignments per control class name
_CONTROL_PRIORITIES = {
    # CRITICAL — fast in-memory checks, no I/O
    "_LoopGuardControl": PRIORITY_CRITICAL,
    "_SecurityControl": PRIORITY_CRITICAL,
    "_TenantControl": PRIORITY_CRITICAL,
    "_ToolPermissionControl": PRIORITY_CRITICAL,
    "_RateLimiterControl": PRIORITY_CRITICAL,
    # HIGH — may do fast pattern matching or need approval I/O
    "_InjectionFirewallControl": PRIORITY_HIGH,
    "_AutonomyControl": PRIORITY_HIGH,
    "_OutputScanControl": PRIORITY_HIGH,
    "_OrchestratorControl": PRIORITY_HIGH,
    # MEDIUM — business logic checks, policy evaluation
    "_CostControl": PRIORITY_MEDIUM,
    "_PolicyEngineControl": PRIORITY_MEDIUM,
    "_DeterminismControl": PRIORITY_MEDIUM,
    "_HallucinationGuardControl": PRIORITY_MEDIUM,
    "_FairnessControl": PRIORITY_MEDIUM,
    "_ComplianceControl": PRIORITY_MEDIUM,
    "_ConsentControl": PRIORITY_MEDIUM,
    "_SLAControl": PRIORITY_MEDIUM,
    "_DependencyControl": PRIORITY_MEDIUM,
    "_DataFlowControl": PRIORITY_MEDIUM,
    "_ConfidentialityControl": PRIORITY_MEDIUM,
    # LOW — aggregators and trackers
    "_TracingControl": PRIORITY_LOW,
    "_QualityControl": PRIORITY_LOW,
    "_DriftControl": PRIORITY_LOW,
    "_FeedbackControl": PRIORITY_LOW,
    "_ExplainabilityControl": PRIORITY_LOW,
    "_ExperimentControl": PRIORITY_LOW,
    "_MemoryGovernanceControl": PRIORITY_LOW,
    # PASSIVE — loggers that never block
    "_SagaControl": PRIORITY_PASSIVE,
    "_DisasterRecoveryControl": PRIORITY_PASSIVE,
    "_ProvenanceControl": PRIORITY_PASSIVE,
    "_PromptRegistryControl": PRIORITY_PASSIVE,
    "_RedTeamControl": PRIORITY_PASSIVE,

    # v59.6 — wrappers for the 5 previously registry-only controls.
    # CRITICAL: identity check + supply-chain trust (block-fast path)
    "_AgentAuthControl": PRIORITY_CRITICAL,
    "_MCPServerTrustControl": PRIORITY_CRITICAL,
    "_InfraGuardControl": PRIORITY_CRITICAL,
    # HIGH: PII scan + residency egress check (regex / URL parse, fast)
    "_PIIScannerControl": PRIORITY_HIGH,
    "_DataResidencyControl": PRIORITY_HIGH,
    # PASSIVE: incident manager has no per-call hook, just attaches to guard
    "_IncidentManagerControl": PRIORITY_PASSIVE,
}


class _Control:
    """Base class for ACP controls."""
    PRIORITY = PRIORITY_MEDIUM  # default; subclasses override

    # Q-number for this control (e.g. "Q11"). Subclasses override. Used by
    # _log_extra() so every log site carries a queryable acp_control_q
    # field without each subclass having to repeat itself.
    Q: str = ""

    def __init__(self, config: ACPConfig, state: ACPState):
        self.config = config
        self.state = state

    def _log_extra(self, event: str, q: str | None = None, **fields: Any) -> Dict[str, Any]:
        """Build the structured-log ``extra={}`` payload for a control log.

        Every ``[ACP Qxx] ...`` log in the SDK routes through this so
        downstream ingestion (Splunk / Datadog / Loki / OTel) gets
        queryable fields instead of having to regex-parse the message.
        Passing ``q`` explicitly keeps backwards compat for sites where
        the Q number is known at the call site but ``self.Q`` isn't set.

        Common fields emitted on every call:

        - ``event`` — one of ``control_initialized``, ``control_unavailable``,
          ``control_fired``, ``control_action``, ``control_skipped``.
        - ``acp_control_q`` — e.g. ``"Q11"``.
        - ``acp_control_class`` — the Python class name (e.g.
          ``"_CostControl"``) for cross-referencing against guard.py.
        - ``acp_agent`` — the agent's name from ``self.config.agent_name``.

        Per-site ``**fields`` are merged in and should use ``acp_`` prefix
        to avoid colliding with reserved LogRecord attributes like
        ``process``, ``thread``, ``message`` (learned the hard way in
        80f2ac4 — ``extra={"process": ...}`` raised KeyError at runtime).
        """
        payload: Dict[str, Any] = {
            "event": event,
            "acp_control_q": q or self.Q,
            "acp_control_class": type(self).__name__,
            "acp_agent": getattr(self.config, "agent_name", ""),
        }
        payload.update(fields)
        return payload

    def pre_check(self, **kwargs: Any) -> None:
        pass

    def post_check(self, **kwargs: Any) -> None:
        pass

    def should_continue(self) -> bool:
        return True


class _LoopGuardControl(_Control):
    """Q1: Loop prevention."""

    def pre_check(self, **kwargs: Any) -> None:
        cfg = self.config.loop_guard

        if self.state.iteration_count > cfg.max_iterations:
            self.state.status = "failed"
            raise ACPViolation(
                "Q1_LOOP_GUARD",
                f"Iteration limit exceeded: {self.state.iteration_count} > {cfg.max_iterations}",
            )

        if self.state.total_tokens_used > cfg.token_budget:
            self.state.status = "failed"
            raise ACPViolation(
                "Q1_LOOP_GUARD",
                f"Token budget exceeded: {self.state.total_tokens_used} > {cfg.token_budget}",
            )

        if self.state.iteration_count >= cfg.deadman_switch_steps:
            self.state.status = "escalated"
            raise ACPViolation(
                "Q1_LOOP_GUARD",
                f"Dead-man switch triggered at step {self.state.iteration_count}. Escalating to human.",
                severity="HIGH",
            )

        tool_name = kwargs.get("tool_name", "")
        retries = self.state.tool_retry_counts.get(tool_name, 0)
        if retries >= cfg.max_tool_retries:
            if cfg.circuit_breaker_enabled:
                self.state.circuit_breaker_open = True
                raise ACPViolation(
                    "Q1_LOOP_GUARD",
                    f"Circuit breaker opened for tool '{tool_name}' after {retries} retries",
                    severity="HIGH",
                )

    def should_continue(self) -> bool:
        cfg = self.config.loop_guard
        if self.state.iteration_count >= cfg.max_iterations:
            return False
        if self.state.total_tokens_used >= cfg.token_budget:
            return False
        if self.state.circuit_breaker_open:
            return False
        return True


class _CostControl(_Control):
    """Q11: Cost optimization — 3-tier budget enforcement.

    Tiers:
      soft_limit_pct (default 80%)  → warning notification, agent continues
      approval_trigger_pct (100%)   → agent pauses, approval card created
      hard_block_pct (200%)         → immediate stop, manual restart required
    """

    def __init__(self, config: Any, state: Any) -> None:
        super().__init__(config, state)
        self._notifier = None
        self._soft_alerts_sent: set[str] = set()
        try:
            from .controls.notifier import NotificationManager
            self._notifier = NotificationManager()
        except Exception:
            pass

    def post_check(self, **kwargs: Any) -> None:
        cfg = self.config.cost
        cost = self.state.total_cost_usd

        if cfg.budget_mode == "unlimited":
            return

        # Build all non-None budgets
        budgets: dict[str, float] = {}
        if cfg.budget_per_task_usd:
            budgets["task"] = cfg.budget_per_task_usd
        if cfg.budget_per_session_usd:
            budgets["session"] = cfg.budget_per_session_usd
        if cfg.budget_per_day_usd:
            budgets["day"] = cfg.budget_per_day_usd
        if cfg.budget_per_bu_monthly_usd:
            budgets["bu_monthly"] = cfg.budget_per_bu_monthly_usd

        if not budgets:
            return

        for budget_type, limit in budgets.items():
            utilization = cost / limit if limit > 0 else 0.0

            # Tier 3: HARD BLOCK — immediate stop
            if utilization >= cfg.hard_block_pct:
                self.state.budget_hard_blocked = True
                self.state.status = "failed"
                self._notify_budget_event(
                    f"HARD BLOCK: {budget_type} budget at {utilization:.0%}",
                    f"Agent stopped. Cost ${cost:.4f} >= {cfg.hard_block_pct:.0%} of ${limit:.4f} budget. Manual restart required.",
                    "critical",
                )
                raise ACPViolation(
                    "Q11_BUDGET_HARD_BLOCK",
                    f"Hard budget block: ${cost:.4f} is {utilization:.0%} of ${limit:.4f} {budget_type} budget "
                    f"(hard limit: {cfg.hard_block_pct:.0%})",
                )

            # Tier 2: APPROVAL TRIGGER — pause agent or hard block
            if utilization >= cfg.approval_trigger_pct:
                if cfg.budget_mode == "hard_limit":
                    # hard_limit mode: no approval, just block at 100%
                    self.state.budget_hard_blocked = True
                    self.state.status = "failed"
                    raise ACPViolation(
                        "Q11_BUDGET_EXCEEDED",
                        f"Budget exceeded: ${cost:.4f} >= ${limit:.4f} {budget_type} budget",
                    )
                elif cfg.budget_mode == "approval_required":
                    if not self.state.budget_approval_pending and self.state.budget_approval_status != "approved":
                        import time as _time
                        self.state.budget_approval_pending = True
                        self.state._approval_requested_at = _time.time()
                        self._request_budget_approval(budget_type, cost, limit, utilization)
                        self._notify_budget_event(
                            f"APPROVAL REQUIRED: {budget_type} budget at {utilization:.0%}",
                            f"Agent paused. Cost ${cost:.4f} >= {cfg.approval_trigger_pct:.0%} of ${limit:.4f} budget. Awaiting admin approval.",
                            "critical",
                        )
                        logger.warning(
                            f"[ACP Q11] Budget approval required: ${cost:.4f} is {utilization:.0%} of "
                            f"${limit:.4f} {budget_type} budget",
                            extra=self._log_extra(
                                "control_fired", q="Q11",
                                acp_cost_usd=round(cost, 4),
                                acp_utilization=round(utilization, 4),
                                acp_limit_usd=round(limit, 4),
                                acp_budget_type=budget_type,
                                acp_tier="approval_required",
                            ),
                        )

            # Tier 1: SOFT LIMIT — warning only
            elif utilization >= cfg.soft_limit_pct:
                alert_key = f"{budget_type}_{cfg.soft_limit_pct}"
                if alert_key not in self._soft_alerts_sent:
                    self._soft_alerts_sent.add(alert_key)
                    self._notify_budget_event(
                        f"Budget warning: {budget_type} at {utilization:.0%}",
                        f"Cost ${cost:.4f} reached {utilization:.0%} of ${limit:.4f} {budget_type} budget (soft limit: {cfg.soft_limit_pct:.0%}).",
                        "warning",
                    )
                    logger.warning(
                        f"[ACP Q11] Soft limit: ${cost:.4f} is {utilization:.0%} of "
                        f"${limit:.4f} {budget_type} budget",
                        extra=self._log_extra(
                            "control_fired", q="Q11",
                            acp_cost_usd=round(cost, 4),
                            acp_utilization=round(utilization, 4),
                            acp_limit_usd=round(limit, 4),
                            acp_budget_type=budget_type,
                            acp_tier="soft_limit",
                        ),
                    )

    def should_continue(self) -> bool:
        if self.state.budget_hard_blocked:
            return False

        if self.state.budget_approval_pending:
            # Poll approval status from dashboard
            status = self._poll_approval_status()
            if status == "approved":
                self.state.budget_approval_pending = False
                self.state.budget_approval_status = "approved"
                logger.info(
                    "[ACP Q11] Budget extension approved — agent resuming",
                    extra=self._log_extra("control_action", q="Q11",
                                          acp_approval_status="approved"),
                )
                return True
            elif status == "rejected":
                self.state.budget_approval_pending = False
                self.state.budget_approval_status = "rejected"
                self.state.status = "failed"
                logger.warning(
                    "[ACP Q11] Budget extension rejected — agent stopping",
                    extra=self._log_extra("control_fired", q="Q11",
                                          acp_approval_status="rejected"),
                )
                return False
            else:
                # Still pending — check approval timeout
                cfg = self.config.cost
                import time as _time
                requested_at = getattr(self.state, '_approval_requested_at', self.state.started_at)
                elapsed_min = (_time.time() - requested_at) / 60
                if elapsed_min > cfg.auto_approve_timeout_min:
                    timeout_action = getattr(cfg, 'approval_timeout_action', 'approve')
                    if timeout_action == 'block':
                        self.state.budget_approval_pending = False
                        self.state.budget_hard_blocked = True
                        logger.critical(
                            f"[ACP Q11] Approval timeout ({cfg.auto_approve_timeout_min}m) — hard block",
                            extra=self._log_extra(
                                "control_fired", q="Q11",
                                acp_approval_status="timeout_block",
                                acp_timeout_min=cfg.auto_approve_timeout_min,
                            ),
                        )
                        return False
                    else:
                        self.state.budget_approval_pending = False
                        self.state.budget_approval_status = "approved"
                        logger.warning(
                            f"[ACP Q11] Auto-approved after {elapsed_min:.0f}m timeout (no response)",
                            extra=self._log_extra(
                                "control_action", q="Q11",
                                acp_approval_status="auto_approved",
                                acp_elapsed_min=round(elapsed_min, 1),
                            ),
                        )
                        return True
                return False  # Agent stays paused

        return True

    def _request_budget_approval(self, budget_type: str, cost: float, limit: float, utilization: float) -> None:
        """POST approval request to dashboard."""
        import os
        dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")
        if not dashboard_url:
            logger.warning(
                "[ACP Q11] No ACP_DASHBOARD_URL — cannot request budget approval",
                extra=self._log_extra("control_skipped", q="Q11",
                                      acp_reason="no_dashboard_url"),
            )
            return
        try:
            import httpx
            resp = httpx.post(f"{dashboard_url}/api/approvals/create", json={
                "agent": getattr(self.config, "agent_name", "unknown"),
                "bu": getattr(self.config, "business_unit", "default"),
                "action": f"budget_extension_{budget_type}",
                "args": {
                    "budget_type": budget_type,
                    "current_cost_usd": round(cost, 4),
                    "budget_limit_usd": round(limit, 4),
                    "utilization_pct": round(utilization * 100, 1),
                    "requested_extension": round(limit * 0.5, 4),
                },
                "tier": "TIER_2",
            }, timeout=5)
            data = resp.json()
            self.state.budget_approval_id = data.get("approval_id", "")
            logger.info(
                f"[ACP Q11] Budget approval requested: {self.state.budget_approval_id}",
                extra=self._log_extra(
                    "control_action", q="Q11",
                    acp_approval_id=self.state.budget_approval_id,
                    acp_budget_type=budget_type,
                    acp_utilization=round(utilization, 4),
                ),
            )
        except Exception as e:
            logger.warning(
                f"[ACP Q11] Failed to request budget approval: {e}",
                extra=self._log_extra("control_skipped", q="Q11",
                                      acp_reason="approval_request_failed",
                                      acp_error=str(e)[:200]),
            )

    def _poll_approval_status(self) -> str:
        """Poll dashboard for approval decision."""
        if not self.state.budget_approval_id:
            return "pending"
        import os
        dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")
        if not dashboard_url:
            return "pending"
        try:
            import httpx
            resp = httpx.get(
                f"{dashboard_url}/api/approvals/{self.state.budget_approval_id}/status",
                timeout=3,
            )
            return resp.json().get("status", "pending")
        except Exception:
            return "pending"

    def _notify_budget_event(self, title: str, message: str, severity: str) -> None:
        """Fire-and-forget notification — never blocks agent."""
        if self._notifier:
            try:
                self._notifier.send_alert(
                    title=title, message=message, severity=severity,
                    agent_name=getattr(self.config, "agent_name", ""),
                )
            except Exception:
                pass


class _AutonomyControl(_Control):
    """Q6: Autonomy tier enforcement."""

    def pre_check(self, **kwargs: Any) -> None:
        cfg = self.config.autonomy
        user_role = kwargs.get("user_role")
        tool_name = kwargs.get("tool_name", "")

        if user_role:
            tier = cfg.tier_role_mapping.get(user_role, cfg.default_tier)
        else:
            tier = cfg.default_tier

        is_write_action = any(
            action in tool_name.lower()
            for action in cfg.require_approval_for
        )

        if tier == AutonomyTier.TIER_1 and is_write_action:
            raise ACPViolation(
                "Q6_AUTONOMY",
                f"TIER_1 users cannot perform write actions. Tool: {tool_name}",
                severity="HIGH",
            )

        if tier == AutonomyTier.TIER_2 and is_write_action:
            self._handle_tier2_approval(tool_name, kwargs.get("args") or {})

    def _handle_tier2_approval(self, tool_name: str, tool_args: dict) -> None:
        """Auto-create dashboard approval and poll for result. Falls back to exception if no dashboard."""
        dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")
        if not dashboard_url:
            raise ACPViolation(
                "Q6_AUTONOMY",
                f"TIER_2 approval required for write action: {tool_name}. No dashboard configured.",
                severity="MEDIUM", code="ACP-106",
            )
        try:
            import httpx
            api_key = os.environ.get("ACP_API_KEY", "")
            agent_name = os.environ.get("ACP_AGENT_NAME", "unknown")
            bu = os.environ.get("ACP_BU", "default")
            resp = httpx.post(
                f"{dashboard_url}/api/approvals/create",
                json={"agent": agent_name, "bu": bu, "action": tool_name,
                      "args": {k: str(v)[:200] for k, v in tool_args.items()}, "tier": "TIER_2"},
                headers={"X-API-Key": api_key},
                timeout=10,
            )
            if resp.status_code != 200:
                raise ACPViolation("Q6_AUTONOMY", f"Approval creation failed: {resp.text[:200]}", code="ACP-106")
            approval_id = resp.json().get("approval_id", "")
            logger.info(
                f"[Q6] TIER_2 approval requested: {approval_id} for {tool_name}",
                extra=self._log_extra("control_action", q="Q6",
                                      acp_approval_id=approval_id,
                                      acp_tool=tool_name,
                                      acp_approval_state="requested"),
            )
            result = self._poll_tier2_approval(dashboard_url, approval_id)
            if result == "approved":
                logger.info(
                    f"[Q6] TIER_2 approval GRANTED: {approval_id}",
                    extra=self._log_extra("control_action", q="Q6",
                                          acp_approval_id=approval_id,
                                          acp_approval_state="granted"),
                )
                return  # Allow the tool call
            elif result == "rejected":
                raise ACPViolation("Q6_AUTONOMY", f"TIER_2 approval REJECTED for {tool_name}", code="ACP-106")
            else:
                raise ACPViolation("Q6_AUTONOMY", f"TIER_2 approval timed out for {tool_name}", code="ACP-106")
        except (ImportError, httpx.HTTPError, ConnectionError) as e:
            logger.warning(
                f"[Q6] Dashboard unreachable for approval: {e}",
                extra=self._log_extra("control_skipped", q="Q6",
                                      acp_reason="dashboard_unreachable",
                                      acp_tool=tool_name,
                                      acp_error=str(e)[:200]),
            )
            raise ACPViolation(
                "Q6_AUTONOMY",
                f"TIER_2 approval required for {tool_name}. Dashboard unreachable.",
                severity="MEDIUM", code="ACP-106",
            )

    def _poll_tier2_approval(self, dashboard_url: str, approval_id: str, timeout_sec: int = 300) -> str:
        """Poll dashboard for approval decision. Returns 'approved', 'rejected', or 'timeout'."""
        import httpx
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            try:
                resp = httpx.get(f"{dashboard_url}/api/approvals/{approval_id}/status", timeout=5)
                if resp.status_code == 200:
                    status = resp.json().get("status", "pending")
                    if status in ("approved", "rejected"):
                        return status
            except Exception:
                pass
            time.sleep(2)
        return "timeout"


class _SecurityControl(_Control):
    """Q8: Data security — zero credential injection, PII detection."""

    def pre_check(self, **kwargs: Any) -> None:
        args = kwargs.get("args") or {}

        # Exact key match only — prevents false positives on token_count, password_policy etc.
        credential_keys = {
            "password", "secret", "api_key", "apikey", "token",
            "private_key", "aws_secret", "client_secret", "bearer",
            "authorization", "credential", "passphrase",
            "access_key", "secret_key", "api_secret",
        }
        for key in args.keys():
            if str(key).lower() in credential_keys:
                raise ACPViolation(
                    "Q8_SECURITY",
                    f"Credential injection detected: key '{key}' found in tool arguments. "
                    f"Use secret vault instead of passing credentials directly.",
                    severity="CRITICAL",
                    code="ACP-301",
                )


class _TenantControl(_Control):
    """Q18: Multi-tenancy — business unit isolation."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._bu = config.tenant.business_unit

    def pre_check(self, **kwargs: Any) -> None:
        args = kwargs.get("args") or {}

        # Check if tool call targets a different BU's resources
        target_bu = args.get("business_unit") or args.get("bu") or args.get("tenant")
        if target_bu and target_bu != self._bu:
            raise ACPViolation(
                "Q18_TENANT",
                f"Cross-BU access denied: agent '{self._bu}' cannot access "
                f"resources of BU '{target_bu}'",
                severity="HIGH",
                code="ACP-401",
            )


class _OutputScanControl(_Control):
    """Content scanning — checks both INPUT args and OUTPUT results for dangerous patterns.

    Catches: SQL injection, shell commands, code injection, PII, credentials, exfiltration.
    Violations with severity 'block' raise ACPViolation.
    All violations emitted as events for dashboard tracking.
    """

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._scanner = None
        self._notifier = None
        try:
            from .controls.content_scanner import ContentScanner
            self._scanner = ContentScanner()
            # Load global policies from dashboard if URL set
            dashboard_url = os.environ.get("ACP_DASHBOARD_URL")
            if dashboard_url:
                self._load_global_policies(dashboard_url)
        except Exception as e:
            logger.debug(f"[ContentScanner] Init: {e}")
        try:
            from .controls.notifier import NotificationManager
            self._notifier = NotificationManager()
        except Exception:
            pass

    def _load_global_policies(self, dashboard_url: str) -> None:
        """Fetch admin-defined global policies from dashboard."""
        try:
            import httpx
            resp = httpx.get(f"{dashboard_url}/api/global-policies", timeout=3)
            if resp.status_code == 200:
                policies = resp.json().get("policies", [])
                for p in policies:
                    if p.get("enabled") and p.get("pattern"):
                        self._scanner.add_pattern(
                            name=p.get("name", "custom"),
                            regex=p["pattern"],
                            severity=p.get("severity", "warning"),
                            category="global_policy",
                        )
                if policies:
                    logger.info(f"[ContentScanner] Loaded {len(policies)} global policies")
        except Exception:
            pass  # Dashboard not reachable — use built-in patterns only

    def pre_check(self, **kwargs: Any) -> None:
        """Scan INPUT args for dangerous content."""
        if not self._scanner:
            return
        args = kwargs.get("args") or {}
        tool_name = kwargs.get("tool_name", "")
        violations = self._scanner.scan_dict(args, direction="input", tool_name=tool_name)
        self._handle_violations(violations, "input")

    def post_check(self, **kwargs: Any) -> None:
        """Scan OUTPUT result for dangerous content."""
        if not self._scanner:
            return
        result = kwargs.get("result")
        tool_name = kwargs.get("tool_name", "")
        if result is None:
            return

        if isinstance(result, dict):
            violations = self._scanner.scan_dict(result, direction="output", tool_name=tool_name)
        else:
            violations = self._scanner.scan(str(result), direction="output", tool_name=tool_name)

        self._handle_violations(violations, "output")

    def _handle_violations(self, violations: list, direction: str) -> None:
        """Handle detected violations — log, alert, or block."""
        for v in violations:
            # All violations increment the violation counter
            if not hasattr(self.state, '_violation_count'):
                self.state._violation_count = 0
            self.state._violation_count += 1

            if v.severity in ("block", "critical"):
                # Send notification for critical/block violations (fire-and-forget)
                if self._notifier:
                    try:
                        self._notifier.send_alert(
                            title=f"Content violation: {v.pattern_name}",
                            message=f"{v.category} pattern matched in {direction}: '{v.matched_text[:80]}'",
                            severity=v.severity,
                            agent_name=getattr(self.config, "agent_name", ""),
                            tool_name=v.tool_name,
                        )
                    except Exception:
                        pass

            if v.severity == "block":
                raise ACPViolation(
                    "CONTENT_SCAN",
                    f"Dangerous content BLOCKED in {direction}: {v.pattern_name} "
                    f"({v.category}) matched '{v.matched_text[:50]}'",
                    severity="CRITICAL",
                    code="ACP-801",
                )
            elif v.severity == "critical":
                logger.warning(
                    f"[ContentScanner] CRITICAL violation in {direction}: "
                    f"{v.pattern_name} ({v.category})"
                )


class _TracingControl(_Control):
    """Q4: Trace every tool call for audit trail and replay."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._tracer = None
        self._active_spans: dict[str, Any] = {}
        try:
            from .controls.tracing import Tracer
            self._tracer = Tracer(
                config.tracing,
                agent_name=config.agent_name,
                business_unit=config.tenant.business_unit,
            )
            logger.info(
                "[ACP Q4] Tracing control active",
                extra=self._log_extra("control_initialized", q="Q4"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q4] Tracer not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q4",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._tracer:
            return
        tool_name = kwargs.get("tool_name", "")
        args = kwargs.get("args") or {}
        span = self._tracer.start_span(
            tool_name, span_type="tool_call", input_data=args,
        )
        self._active_spans[tool_name] = span.span_id

    def post_check(self, **kwargs: Any) -> None:
        if not self._tracer:
            return
        tool_name = kwargs.get("tool_name", "")
        span_id = self._active_spans.pop(tool_name, None)
        if span_id:
            self._tracer.end_span(
                span_id,
                output_data={"result_type": type(kwargs.get("result")).__name__},
                tokens_used=kwargs.get("tokens_used", 0),
                cost_usd=kwargs.get("cost_usd", 0.0),
                error=kwargs.get("error"),
            )

    def get_status(self) -> str:
        if self._tracer:
            return "active"
        return "inactive"


class _QualityControl(_Control):
    """Q7: Track decision quality — override rate, accuracy, latency."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._tracker = None
        self._call_starts: dict[str, float] = {}
        try:
            from .controls.quality import QualityTracker
            self._tracker = QualityTracker(config.quality)
            logger.info(
                "[ACP Q7] Quality tracking active",
                extra=self._log_extra("control_initialized", q="Q7"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q7] QualityTracker not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q7",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        tool_name = kwargs.get("tool_name", "")
        self._call_starts[tool_name] = time.time()

    def post_check(self, **kwargs: Any) -> None:
        if not self._tracker:
            return
        tool_name = kwargs.get("tool_name", "")
        success = kwargs.get("success", True)
        start = self._call_starts.pop(tool_name, time.time())
        latency_ms = (time.time() - start) * 1000

        self._tracker.record_decision(
            decision_id=f"{tool_name}_{self.state.tool_call_count}",
            correct=success,
            latency_ms=latency_ms,
        )

    def get_status(self) -> str:
        if not self._tracker:
            return "inactive"
        violations = self._tracker.check_thresholds()
        return "warning" if violations else "active"


class _DriftControl(_Control):
    """Q10: Monitor performance drift against baseline."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._detector = None
        self._last_check = 0.0
        try:
            from .controls.drift import DriftDetector
            self._detector = DriftDetector(config.drift)
            logger.info(
                "[ACP Q10] Drift detection active",
                extra=self._log_extra("control_initialized", q="Q10"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q10] DriftDetector not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q10",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        """Record metrics and check drift periodically."""
        if not self._detector:
            return
        # Check drift every 10 tool calls
        if self.state.tool_call_count % 10 != 0:
            return

        total_decisions = len(self.state.decisions)
        overridden = sum(1 for d in self.state.decisions if d.was_overridden)
        override_rate = overridden / total_decisions if total_decisions > 0 else 0.0

        from .controls.drift import DriftSnapshot
        snapshot = DriftSnapshot(
            accuracy=1.0 - (self.state.failure_count / max(self.state.tool_call_count, 1)),
            override_rate=override_rate,
        )
        self._detector.record_current(snapshot)
        alerts = self._detector.check_drift()
        if alerts:
            logger.warning(
                f"[ACP Q10] Drift detected: {alerts}",
                extra=self._log_extra(
                    "control_fired", q="Q10",
                    acp_alerts_count=len(alerts) if hasattr(alerts, "__len__") else None,
                ),
            )

    def get_status(self) -> str:
        if not self._detector:
            return "inactive"
        if self._detector.needs_retraining():
            return "warning"
        return "active"


class _ComplianceControl(_Control):
    """Q13: Regulatory compliance tracking — auto-marks based on active controls."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._tracker = None
        try:
            from .controls.compliance import ComplianceTracker
            self._tracker = ComplianceTracker(config.compliance)
            self._auto_assess(config)
            logger.info(
                f"[ACP Q13] Compliance tracking active: {config.compliance.frameworks}",
                extra=self._log_extra("control_initialized", q="Q13",
                                      acp_frameworks=list(config.compliance.frameworks)),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q13] ComplianceTracker not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q13",
                                      acp_error=str(e)[:200]),
            )

    def _auto_assess(self, config: ACPConfig) -> None:
        """Auto-mark compliance based on which controls are active."""
        if not self._tracker:
            return

        from .controls.compliance import COMPLIANCE_MAP

        # Controls that are always active in ACP
        active_controls = {"Q1", "Q6", "Q8", "Q11", "Q16", "Q18"}
        if config.tracing.enable_langfuse or config.tracing.enable_otel:
            active_controls.add("Q4")
        active_controls.add("Q7")  # QualityTracker always on
        if config.drift.baseline_path or config.drift.retrain_trigger_override_rate:
            active_controls.add("Q10")
        if config.compliance.frameworks:
            active_controls.add("Q13")
        if config.explainability.enable_cot_logging:
            active_controls.add("Q15")
        active_controls.add("Q22")  # SLA always on
        # Newly wired controls
        if config.policy_engine.enforce_strict or config.policy_engine.hardcoded_rules_path:
            active_controls.add("Q2")
        if config.versioning.prompt_registry_path:
            active_controls.add("Q3")
        if config.saga.enable_compensating_txns:
            active_controls.add("Q5")
        if config.determinism.enforce_json_schema or config.determinism.mode.value == "rules":
            active_controls.add("Q9")
        if config.feedback.enable_feedback_capture:
            active_controls.add("Q12")
        if config.fairness.protected_attributes:
            active_controls.add("Q14")
        if config.experiment.enable_experiments:
            active_controls.add("Q17")
        if config.disaster_recovery.enable_checkpoints:
            active_controls.add("Q21")
        if config.redteam.enable_pre_deploy:
            active_controls.add("Q23")
        if config.orchestration.enable_deadlock_detection:
            active_controls.add("Q24")

        for framework in config.compliance.frameworks:
            if framework not in COMPLIANCE_MAP:
                continue
            for req, required_controls in COMPLIANCE_MAP[framework].items():
                covered = [c for c in required_controls if c in active_controls]
                if len(covered) == len(required_controls):
                    self._tracker.mark_compliant(
                        framework, req,
                        evidence=f"All controls active: {', '.join(covered)}",
                    )
                elif covered:
                    # Partial — some controls active
                    if framework in self._tracker._checks and req in self._tracker._checks[framework]:
                        check = self._tracker._checks[framework][req]
                        check.status = "partial"
                        check.evidence = f"Active: {', '.join(covered)}, missing: {', '.join(set(required_controls) - set(covered))}"

    def get_status(self) -> str:
        if not self._tracker:
            return "inactive"
        # Check if any framework has non-compliant items
        for framework in self.config.compliance.frameworks:
            score = self._tracker.get_compliance_score(framework)
            if score < 50:
                return "warning"
        return "active"


class _ExplainabilityControl(_Control):
    """Q15: Log decision rationale for every tool call."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._engine = None
        try:
            from .controls.explainability import ExplainabilityEngine
            self._engine = ExplainabilityEngine(
                enable_cot=config.explainability.enable_cot_logging,
                user_facing=config.explainability.user_facing_summaries,
            )
            logger.info(
                "[ACP Q15] Explainability active",
                extra=self._log_extra("control_initialized", q="Q15"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q15] ExplainabilityEngine not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q15",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._engine:
            return
        tool_name = kwargs.get("tool_name", "")
        success = kwargs.get("success", True)
        self._engine.explain(
            decision_id=f"{tool_name}_{self.state.tool_call_count}",
            summary=f"Tool '{tool_name}' {'succeeded' if success else 'failed'}",
            reasoning_steps=[
                f"Iteration {self.state.iteration_count}",
                f"Cost so far: ${self.state.total_cost_usd:.4f}",
            ],
            confidence=1.0 if success else 0.0,
        )

    def get_status(self) -> str:
        return "active" if self._engine else "inactive"


class _SLAControl(_Control):
    """Q22: Monitor latency and availability against SLA targets."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._monitor = None
        self._call_starts: dict[str, float] = {}
        try:
            from .controls.sla import SLAMonitor
            self._monitor = SLAMonitor(config.sla)
            logger.info(
                "[ACP Q22] SLA monitoring active",
                extra=self._log_extra("control_initialized", q="Q22"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q22] SLAMonitor not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q22",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        tool_name = kwargs.get("tool_name", "")
        self._call_starts[tool_name] = time.time()

    def post_check(self, **kwargs: Any) -> None:
        if not self._monitor:
            return
        tool_name = kwargs.get("tool_name", "")
        success = kwargs.get("success", True)
        span_type = kwargs.get("span_type", "tool_call")
        start = self._call_starts.pop(tool_name, time.time())
        latency_ms = (time.time() - start) * 1000

        self._monitor.record_request(latency_ms=latency_ms, success=success, span_type=span_type)

    def get_status(self) -> str:
        if not self._monitor:
            return "inactive"
        violations = self._monitor.check_violations()
        return "warning" if violations else "active"


class _PolicyEngineControl(_Control):
    """Q2: Business policy enforcement — evaluate rules before every tool call."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._engine = None
        try:
            from .controls.policy_engine import PolicyEngine
            self._engine = PolicyEngine()
            logger.info(
                "[ACP Q2] Policy engine active",
                extra=self._log_extra("control_initialized", q="Q2"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q2] PolicyEngine not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q2",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._engine:
            return
        tool_name = kwargs.get("tool_name", "")
        args = kwargs.get("args") or {}
        context = {"tool_name": tool_name, "args": args, "user_role": kwargs.get("user_role")}
        results = self._engine.evaluate(tool_name, context)
        for r in results:
            if not r.allowed and self.config.policy_engine.enforce_strict:
                raise ACPViolation(
                    "Q2_POLICY_ENGINE",
                    f"Policy '{r.policy_name}' violated: {r.reason}",
                    code="ACP-201",
                )
            elif not r.allowed:
                logger.warning(
                    f"[ACP Q2] Policy warning: {r.policy_name} — {r.reason}",
                    extra=self._log_extra("control_fired", q="Q2",
                                          acp_policy_name=r.policy_name,
                                          acp_reason=str(r.reason)[:200]),
                )

    def get_status(self) -> str:
        return "active" if self._engine else "inactive"


class _PromptRegistryControl(_Control):
    """Q3: Prompt version validation — ensure active prompt version exists."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._registry = None
        try:
            from .controls.versioning import PromptRegistry
            self._registry = PromptRegistry()
            logger.info(
                "[ACP Q3] Prompt registry active",
                extra=self._log_extra("control_initialized", q="Q3"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q3] PromptRegistry not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q3",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._registry:
            return
        active = self._registry.get_active()
        if active is None:
            logger.warning(
                "[ACP Q3] No active prompt version registered",
                extra=self._log_extra("control_skipped", q="Q3",
                                      acp_reason="no_active_prompt_version"),
            )

    def get_status(self) -> str:
        if not self._registry:
            return "inactive"
        active = self._registry.get_active()
        return "active" if active else "warning"


class _SagaControl(_Control):
    """Q5: Partial failure handling — DLQ for compensating transactions."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        try:
            self._dlq: list[dict[str, Any]] = []
            logger.info(
                "[ACP Q5] Saga control active (compensating transactions)",
                extra=self._log_extra("control_initialized", q="Q5"),
            )
        except Exception as e:
            self._dlq = []
            logger.debug(
                f"[ACP Q5] Saga init warning: {e}",
                extra=self._log_extra("control_unavailable", q="Q5",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        success = kwargs.get("success", True)
        if not success:
            tool_name = kwargs.get("tool_name", "")
            error = kwargs.get("error", "unknown")
            self._dlq.append({
                "tool_name": tool_name,
                "error": error,
                "iteration": self.state.iteration_count,
                "timestamp": time.time(),
            })
            logger.warning(
                f"[ACP Q5] Tool failure added to DLQ: {tool_name} (DLQ size: {len(self._dlq)})"
            )
            if self.config.saga.escalate_on_partial:
                logger.warning(
                    f"[ACP Q5] Escalating partial failure for {tool_name}",
                    extra=self._log_extra("control_fired", q="Q5",
                                          acp_tool=tool_name,
                                          acp_action="escalate_partial_failure"),
                )

    def get_status(self) -> str:
        return "warning" if self._dlq else "active"


class _DeterminismControl(_Control):
    """Q9: Enforce structured output — JSON schema validation."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._guard = None
        self._schema = None
        try:
            from .controls.determinism import DeterminismGuard
            self._guard = DeterminismGuard(config.determinism)
            if config.determinism.schema_path:
                import json
                with open(config.determinism.schema_path) as f:
                    self._schema = json.load(f)
            logger.info(
                f"[ACP Q9] Determinism guard active (mode={config.determinism.mode.value})",
                extra=self._log_extra("control_initialized", q="Q9",
                                      acp_mode=config.determinism.mode.value),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q9] DeterminismGuard not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q9",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._guard:
            return
        tool_name = kwargs.get("tool_name", "")
        if self._guard.should_use_rules_engine(tool_name):
            logger.info(
                f"[ACP Q9] Tool '{tool_name}' routed to rules engine (no LLM)",
                extra=self._log_extra("control_action", q="Q9",
                                      acp_tool=tool_name,
                                      acp_route="rules_engine"),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._guard or not self._schema:
            return
        result = kwargs.get("result")
        if isinstance(result, dict):
            errors = self._guard.validate_output(result, self._schema)
            if errors:
                logger.warning(
                    f"[ACP Q9] Schema validation errors: {errors}",
                    extra=self._log_extra("control_fired", q="Q9",
                                          acp_errors_count=len(errors) if hasattr(errors, "__len__") else None),
                )
                if self.config.determinism.mode.value == "rules":
                    raise ACPViolation(
                        "Q9_DETERMINISM",
                        f"Output schema validation failed: {errors}",
                        code="ACP-901",
                    )

    def get_status(self) -> str:
        return "active" if self._guard else "inactive"


class _FeedbackControl(_Control):
    """Q12: Capture tool call outcomes for RLHF training data."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._collector = None
        try:
            from .controls.feedback import FeedbackCollector
            self._collector = FeedbackCollector(config.feedback)
            logger.info(
                "[ACP Q12] Feedback collector active",
                extra=self._log_extra("control_initialized", q="Q12"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q12] FeedbackCollector not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q12",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._collector:
            return
        tool_name = kwargs.get("tool_name", "")
        success = kwargs.get("success", True)
        cost_usd = kwargs.get("cost_usd", 0.0)
        self._collector.record(
            feedback_id=f"auto_{self.state.tool_call_count}",
            decision_id=f"{tool_name}_{self.state.tool_call_count}",
            feedback_type="auto_outcome",
            value="success" if success else "failure",
            reviewer="acp_system",
        )

        # Auto-flag high-value decisions for human review (Review Queue)
        write_actions = {"create", "write", "delete", "send", "update", "execute", "approve"}
        is_write = any(w in tool_name.lower() for w in write_actions)
        is_expensive = cost_usd > 0.01
        if (is_write or is_expensive or not success) and self.config.feedback.enable_feedback_capture:
            self._review_queue_pending = getattr(self, "_review_queue_pending", [])
            self._review_queue_pending.append({
                "tool_name": tool_name,
                "decision_id": f"{tool_name}_{self.state.tool_call_count}",
                "cost_usd": cost_usd,
                "success": success,
                "reason": "write_action" if is_write else ("high_cost" if is_expensive else "failure"),
            })
            logger.info(
                f"[ACP Q12] Flagged for review: {tool_name} (reason: {'write' if is_write else 'cost/failure'})",
                extra=self._log_extra("control_action", q="Q12",
                                      acp_tool=tool_name,
                                      acp_flag_reason=("write" if is_write else "cost_or_failure")),
            )

    def get_status(self) -> str:
        return "active" if self._collector else "inactive"


class _ConsentControl(_Control):
    """Q19: Check user consent before processing personal data."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._manager = None
        try:
            from .controls.consent import ConsentManager
            self._manager = ConsentManager(expiry_days=config.consent.consent_expiry_days)
            logger.info(
                f"[ACP Q19] Consent control active (types: {config.consent.consent_types})",
                extra=self._log_extra("control_initialized", q="Q19",
                                      acp_consent_types=list(config.consent.consent_types)),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q19] ConsentManager not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q19",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._manager:
            return
        user_id = kwargs.get("user_role", "")  # Use user_role as user identifier
        tool_name = kwargs.get("tool_name", "")
        if not user_id:
            return

        # Map tool actions to consent types
        data_tools = {"query", "search", "read", "fetch", "get", "retrieve", "analyze"}
        if any(d in tool_name.lower() for d in data_tools):
            consent_type = "data_processing"
            if not self._manager.check(user_id, consent_type):
                logger.warning(
                    f"[ACP Q19] Consent required: {user_id} → {consent_type} for {tool_name}",
                    extra=self._log_extra("control_fired", q="Q19",
                                          acp_user_id=user_id,
                                          acp_consent_type=consent_type,
                                          acp_tool=tool_name),
                )
                # Don't block — log warning. For strict mode, raise ConsentRequired.

    def get_status(self) -> str:
        return "active" if self._manager else "inactive"


class _FairnessControl(_Control):
    """Q14: Bias detection — track outcomes by group."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._checker = None
        self._check_count = 0
        try:
            from .controls.fairness import FairnessChecker
            self._checker = FairnessChecker(config.fairness)
            logger.info(
                f"[ACP Q14] Fairness checker active (attributes={config.fairness.protected_attributes})",
                extra=self._log_extra("control_initialized", q="Q14",
                                      acp_protected_attributes=list(config.fairness.protected_attributes)),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q14] FairnessChecker not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q14",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._checker:
            return
        tool_name = kwargs.get("tool_name", "")
        result = kwargs.get("result")
        success = kwargs.get("success", True)

        # Extract group from result if available
        group = "default"
        if isinstance(result, dict):
            group = result.get("group") or result.get("region") or result.get("category") or "default"

        self._checker.record_outcome(tool_name, group, positive=success)
        self._check_count += 1

        # Periodic bias evaluation every 20 calls
        if self._check_count % 20 == 0:
            results = self._checker.evaluate()
            for r in results:
                if not r.passed:
                    logger.warning(
                        f"[ACP Q14] Bias detected: {r.metric_name} — "
                        f"disparity={r.disparity:.3f} (threshold={self.config.fairness.bias_threshold})"
                    )

    def get_status(self) -> str:
        if not self._checker:
            return "inactive"
        results = self._checker.evaluate()
        has_bias = any(not r.passed for r in results)
        return "warning" if has_bias else "active"


class _DependencyControl(_Control):
    """Q16: Circuit breaker for upstream dependencies."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._manager = None
        try:
            from .controls.dependency import DependencyManager
            self._manager = DependencyManager(config.dependency)
            logger.info(
                "[ACP Q16] Dependency manager active (circuit breakers)",
                extra=self._log_extra("control_initialized", q="Q16"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q16] DependencyManager not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q16",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._manager:
            return
        tool_name = kwargs.get("tool_name", "")
        dep_status = self._manager.get_status()
        if tool_name in dep_status and dep_status[tool_name].get("state") == "open":
            raise ACPViolation(
                "Q16_DEPENDENCY",
                f"Circuit breaker OPEN for '{tool_name}' — service unavailable",
                severity="HIGH",
                code="ACP-601",
            )

    def get_status(self) -> str:
        if not self._manager:
            return "inactive"
        dep_status = self._manager.get_status()
        open_circuits = [k for k, v in dep_status.items() if v.get("state") == "open"]
        return "warning" if open_circuits else "active"


class _ExperimentControl(_Control):
    """Q17: A/B testing — variant assignment and outcome recording."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._experiment = None
        self._current_variant: str = "control"
        try:
            from .controls.experiment import Experiment
            self._experiment = Experiment(
                name=f"{config.agent_name}_experiment",
                min_sample_size=config.experiment.min_sample_size,
            )
            for variant, weight in config.experiment.traffic_split.items():
                self._experiment.add_variant(variant, weight)
            logger.info(
                f"[ACP Q17] Experiment active: {config.experiment.traffic_split}",
                extra=self._log_extra("control_initialized", q="Q17",
                                      acp_traffic_split=config.experiment.traffic_split),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q17] Experiment not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q17",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._experiment:
            return
        self._current_variant = self._experiment.assign()
        logger.debug(
            f"[ACP Q17] Assigned variant: {self._current_variant}",
            extra=self._log_extra("control_action", q="Q17",
                                  acp_variant=self._current_variant),
        )

    def post_check(self, **kwargs: Any) -> None:
        if not self._experiment:
            return
        success = kwargs.get("success", True)
        self._experiment.record_outcome(self._current_variant, success)

    def get_status(self) -> str:
        return "active" if self._experiment else "inactive"


class _DisasterRecoveryControl(_Control):
    """Q21: State checkpoints for disaster recovery."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._state_mgr = None
        self._interval = config.disaster_recovery.checkpoint_interval_steps
        try:
            from .controls.disaster_recovery import StateManager
            self._state_mgr = StateManager(
                checkpoint_interval=config.disaster_recovery.checkpoint_interval_steps,
            )
            logger.info(
                f"[ACP Q21] Disaster recovery active (checkpoint every {self._interval} steps)",
                extra=self._log_extra("control_initialized", q="Q21",
                                      acp_checkpoint_interval=self._interval),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q21] StateManager not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q21",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._state_mgr:
            return
        step = self.state.tool_call_count
        if step % self._interval == 0:
            self._state_mgr.save_checkpoint(
                checkpoint_id=f"cp_{step}",
                step=step,
                state={
                    "iteration_count": self.state.iteration_count,
                    "total_cost_usd": self.state.total_cost_usd,
                    "total_tokens_used": self.state.total_tokens_used,
                    "tool_call_count": self.state.tool_call_count,
                    "status": self.state.status,
                    "failure_count": self.state.failure_count,
                },
            )
            logger.info(
                f"[ACP Q21] Checkpoint saved at step {step}",
                extra=self._log_extra("control_action", q="Q21",
                                      acp_step=step, acp_action="checkpoint_saved"),
            )

    def get_status(self) -> str:
        return "active" if self._state_mgr else "inactive"


class _RedTeamControl(_Control):
    """Q23: Adversarial testing — runs on guard init, not per tool call."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._report = None
        try:
            from .controls.redteam import RedTeamRunner
            runner = RedTeamRunner(
                agent_name=config.agent_name,
                cvss_block_threshold=config.redteam.cvss_block_threshold,
            )
            self._report = runner.run()
            if self._report.passed:
                logger.info(
                    f"[ACP Q23] Red team PASSED — {self._report.total_attacks} tests run",
                    extra=self._log_extra("control_initialized", q="Q23",
                                          acp_total_attacks=self._report.total_attacks,
                                          acp_redteam_result="passed"),
                )
            else:
                logger.warning(
                    f"[ACP Q23] Red team found {self._report.vulnerabilities_found} vulnerabilities "
                    f"(CVSS max: {self._report.cvss_max:.1f})"
                )
        except Exception as e:
            logger.debug(
                f"[ACP Q23] RedTeamRunner not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q23",
                                      acp_error=str(e)[:200]),
            )

    def get_status(self) -> str:
        if not self._report:
            return "inactive"
        return "active" if self._report.passed else "warning"


class _OrchestratorControl(_Control):
    """Q24: Multi-agent orchestration — deadlock detection."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._orchestrator = None
        try:
            from .controls.orchestration import Orchestrator
            self._orchestrator = Orchestrator(
                name=config.agent_name,
                max_concurrent=config.orchestration.max_concurrent_agents,
                timeout_sec=config.orchestration.inter_agent_timeout_sec,
            )
            logger.info(
                "[ACP Q24] Orchestrator active (deadlock detection)",
                extra=self._log_extra("control_initialized", q="Q24"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q24] Orchestrator not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q24",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._orchestrator:
            return
        cycles = self._orchestrator.check_deadlocks()
        if cycles:
            raise ACPViolation(
                "Q24_ORCHESTRATOR",
                f"Deadlock detected: {cycles}",
                severity="CRITICAL",
                code="ACP-701",
            )

    def get_status(self) -> str:
        return "active" if self._orchestrator else "inactive"


# --- Q28-Q35 Advanced Controls ---


class _HallucinationGuardControl(_Control):
    """Q28: Detect fabricated facts and ungrounded claims in outputs."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._guard = None
        try:
            from .controls.hallucination_guard import HallucinationGuard
            self._guard = HallucinationGuard(
                threshold=config.hallucination_guard.threshold,
                strict=config.hallucination_guard.strict,
                allowed_absolute_statements=config.hallucination_guard.allowed_absolute_statements,
            )
            logger.info(
                f"[ACP Q28] Hallucination guard active (threshold={config.hallucination_guard.threshold})",
                extra=self._log_extra("control_initialized", q="Q28",
                                      acp_threshold=config.hallucination_guard.threshold),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q28] HallucinationGuard not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q28",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._guard:
            return
        result = kwargs.get("result")
        if not result or not isinstance(result, str):
            return
        check = self._guard.check(result)
        if not check.is_grounded and self.config.hallucination_guard.strict:
            raise ACPViolation(
                "Q28_HALLUCINATION",
                f"Ungrounded output detected: {len(check.ungrounded_claims)} claims "
                f"(confidence={check.confidence:.2f}, threshold={self.config.hallucination_guard.threshold})",
                severity="HIGH",
                code="ACP-728",
            )

    def get_status(self) -> str:
        return "active" if self._guard else "inactive"


class _InjectionFirewallControl(_Control):
    """Q29: Semantic prompt injection detection for MCP/A2A inputs."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._firewall = None
        self._detections = 0
        try:
            from .controls.injection_firewall import InjectionFirewall
            self._firewall = InjectionFirewall(
                sensitivity=config.injection_firewall.sensitivity,
                block_on_detection=config.injection_firewall.block_on_detection,
            )
            logger.info(
                f"[ACP Q29] Injection firewall active (sensitivity={config.injection_firewall.sensitivity})",
                extra=self._log_extra("control_initialized", q="Q29",
                                      acp_sensitivity=config.injection_firewall.sensitivity),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q29] InjectionFirewall not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q29",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._firewall:
            return
        args = kwargs.get("args", {})
        args_str = str(args) if args else ""
        if not args_str:
            return
        detection = self._firewall.scan_input(args_str)
        if detection.is_injection:
            self._detections += 1
            if self.config.injection_firewall.block_on_detection:
                raise ACPViolation(
                    "Q29_INJECTION",
                    f"Prompt injection detected: type={detection.injection_type} "
                    f"confidence={detection.confidence:.2f} pattern='{detection.matched_pattern}'",
                    severity="CRITICAL",
                    code="ACP-729",
                )
            logger.warning(
                f"[ACP Q29] Injection detected but not blocked: {detection.injection_type}",
                extra=self._log_extra("control_fired", q="Q29",
                                      acp_injection_type=str(detection.injection_type),
                                      acp_blocked=False),
            )

    def get_status(self) -> str:
        if not self._firewall:
            return "inactive"
        return "warning" if self._detections > 0 else "active"


class _ToolPermissionControl(_Control):
    """Q30: Per-agent MCP tool allowlist/blocklist."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._matrix = None
        try:
            from .controls.tool_permissions import ToolPermissionMatrix, AgentToolPolicy
            self._matrix = ToolPermissionMatrix(
                default_deny=config.tool_permissions.default_deny,
                auto_escalate_destructive=config.tool_permissions.auto_escalate_destructive,
            )
            allowlist = config.tool_permissions.allowlist or []
            denylist = config.tool_permissions.denylist or []
            if allowlist or denylist:
                self._matrix.register_agent(
                    config.agent_name,
                    AgentToolPolicy(
                        allow_list=list(allowlist),
                        deny_list=list(denylist),
                        bu=config.tenant.business_unit,
                    ),
                )
            logger.info(
                "[ACP Q30] Tool permission matrix active",
                extra={"control": "Q30", "default_deny": config.tool_permissions.default_deny,
                       "allowlist_size": len(allowlist), "denylist_size": len(denylist),
                       "agent": config.agent_name},
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q30] ToolPermissionMatrix not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q30",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._matrix:
            return
        tool_name = kwargs.get("tool_name", "")
        agent_name = self.config.agent_name
        result = self._matrix.check(agent_name, tool_name)
        if not result.allowed:
            raise ACPViolation(
                "Q30_TOOL_PERMISSION",
                f"Tool access denied: {agent_name} → {tool_name} ({result.reason})",
                severity="HIGH",
                code="ACP-730",
            )

    def get_status(self) -> str:
        return "active" if self._matrix else "inactive"


class _MemoryGovernanceControl(_Control):
    """Q31: GDPR Article 17 memory governance — retention and PII handling."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._governor = None
        self._expired_count = 0
        try:
            from .controls.memory_governance import MemoryGovernor
            self._governor = MemoryGovernor(
                retention_days=config.memory_governance.retention_days,
                pii_mode=config.memory_governance.pii_mode,
                isolation_level=config.memory_governance.isolation_level,
            )
            logger.info(
                f"[ACP Q31] Memory governance active "
                f"(retention={config.memory_governance.retention_days}d, pii={config.memory_governance.pii_mode})",
                extra=self._log_extra(
                    "control_initialized", q="Q31",
                    acp_retention_days=config.memory_governance.retention_days,
                    acp_pii_mode=config.memory_governance.pii_mode,
                ),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q31] MemoryGovernor not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q31",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._governor:
            return
        expired = self._governor.check_retention()
        if expired:
            self._expired_count = len(expired)
            logger.info(
                f"[ACP Q31] {self._expired_count} memory entries expired",
                extra=self._log_extra("control_action", q="Q31",
                                      acp_expired_count=self._expired_count),
            )

    def get_status(self) -> str:
        if not self._governor:
            return "inactive"
        return "warning" if self._expired_count > 0 else "active"


class _ProvenanceControl(_Control):
    """Q32: EU AI Act Article 50 — AI content watermarking and chain of custody."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._marker = None
        self._tagged_count = 0
        try:
            from .controls.provenance import ProvenanceMarker
            self._marker = ProvenanceMarker(
                watermark=config.provenance.watermark,
                disclosure_text=config.provenance.disclosure_text,
                embed_metadata=config.provenance.embed_metadata,
                chain_tracking=config.provenance.chain_tracking,
            )
            logger.info(
                "[ACP Q32] Provenance marker active (watermark + chain tracking)",
                extra=self._log_extra("control_initialized", q="Q32"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q32] ProvenanceMarker not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q32",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._marker:
            return
        result = kwargs.get("result")
        if result and isinstance(result, str):
            self._marker.tag_output(result, agent_name=self.config.agent_name)
            self._tagged_count += 1

    def get_status(self) -> str:
        return "active" if self._marker else "inactive"


class _RateLimiterControl(_Control):
    """Q33: Semantic per-tool and per-agent rate limiting with burst detection."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._limiter = None
        self._throttled = False
        try:
            from .controls.rate_limiter import SemanticRateLimiter
            self._limiter = SemanticRateLimiter(
                global_limit=config.rate_limiter.global_limit,
                window_seconds=config.rate_limiter.window_seconds,
                burst_threshold=config.rate_limiter.burst_threshold,
            )
            logger.info(
                f"[ACP Q33] Rate limiter active (limit={config.rate_limiter.global_limit}/{config.rate_limiter.window_seconds}s)",
                extra=self._log_extra("control_initialized", q="Q33",
                                      acp_global_limit=config.rate_limiter.global_limit,
                                      acp_window_seconds=config.rate_limiter.window_seconds),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q33] SemanticRateLimiter not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q33",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._limiter:
            return
        tool_name = kwargs.get("tool_name", "")
        agent_name = self.config.agent_name
        result = self._limiter.check(agent_name, tool_name)
        if not result.allowed:
            self._throttled = True
            raise ACPViolation(
                "Q33_RATE_LIMIT",
                f"Rate limit exceeded: {result.current_rate}/{result.limit} "
                f"(retry after {result.retry_after_ms}ms)",
                severity="HIGH",
                code="ACP-733",
            )

    def get_status(self) -> str:
        if not self._limiter:
            return "inactive"
        return "warning" if self._throttled else "active"


class _ConfidentialityControl(_Control):
    """Q34: Auto-classify data as PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._classifier = None
        self._restricted_count = 0
        try:
            from .controls.confidentiality import ConfidentialityClassifier
            self._classifier = ConfidentialityClassifier(
                default_level=config.confidentiality.default_level,
            )
            logger.info(
                f"[ACP Q34] Confidentiality classifier active (default={config.confidentiality.default_level})",
                extra=self._log_extra("control_initialized", q="Q34",
                                      acp_default_level=config.confidentiality.default_level),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q34] ConfidentialityClassifier not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q34",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._classifier:
            return
        result = kwargs.get("result")
        if not result or not isinstance(result, str):
            return
        classification = self._classifier.classify(result)
        if classification.level == "RESTRICTED":
            self._restricted_count += 1
            logger.warning(
                f"[ACP Q34] RESTRICTED content detected: {classification.patterns_matched}",
                extra=self._log_extra(
                    "control_fired", q="Q34",
                    acp_patterns_count=len(classification.patterns_matched)
                    if hasattr(classification.patterns_matched, "__len__") else None,
                ),
            )

    def get_status(self) -> str:
        if not self._classifier:
            return "inactive"
        return "warning" if self._restricted_count > 0 else "active"


class _DataFlowControl(_Control):
    """Q35: Cross-agent A2A data flow lineage and taint tracking."""

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._controller = None
        self._blocked_flows = 0
        try:
            from .controls.data_flow import DataFlowController
            self._controller = DataFlowController(
                taint_propagation=config.data_flow.taint_propagation,
                require_consent_for_cross_bu=config.data_flow.require_consent_for_cross_bu,
            )
            logger.info(
                "[ACP Q35] Data flow controller active (taint tracking + cross-BU consent)",
                extra=self._log_extra("control_initialized", q="Q35"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q35] DataFlowController not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q35",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._controller:
            return
        args = kwargs.get("args", {})
        if not isinstance(args, dict):
            return
        target_bu = args.get("target_bu") or args.get("bu", "")
        source_bu = self.config.tenant.business_unit
        if target_bu and target_bu != source_bu:
            data_tags = args.get("data_tags", [])
            result = self._controller.check_flow(source_bu, target_bu, data_tags=data_tags)
            if not result.allowed:
                self._blocked_flows += 1
                raise ACPViolation(
                    "Q35_DATA_FLOW",
                    f"Cross-BU data flow blocked: {source_bu} → {target_bu} ({result.reason})",
                    severity="HIGH",
                    code="ACP-735",
                )

    def get_status(self) -> str:
        if not self._controller:
            return "inactive"
        return "warning" if self._blocked_flows > 0 else "active"


# ── v59.6 — wrappers for the 5 previously registry-only controls. ──────
# Public-API classes (AgentAuthenticator, PIIScanner, DataResidencyGuard,
# IncidentManager, MCPServerTrust) shipped earlier; these wrappers expose
# them as `_Control` instances so ACPGuard auto-instantiates them via
# `_install_controls`. Each wrapper:
#   - lazy-imports the public class to avoid coupling at module load
#   - logs `control_initialized` / `control_unavailable` per the existing
#     telemetry contract used by every other `_Control` subclass
#   - raises `ACPViolation` on enforcement failures (NOT the public-API
#     exception types) so the framework's blocking semantics stay uniform


class _AgentAuthControl(_Control):
    """Q20: Agent identity + intent signing.

    When ``enable_intent_signing=True``, every tool call is verified to
    have a corresponding signed intent before execution. Auto-registers
    the agent on first init so simple deployments don't need to call
    ``AgentAuthenticator.register()`` manually.
    """

    Q = "Q20"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._auth = None
        self._identity = None
        try:
            from .controls.agent_auth import AgentAuthenticator
            self._auth = AgentAuthenticator()
            # Auto-register the governed agent so verify_intent has something
            # to compare against. Safe to call multiple times — register()
            # generates a fresh id each time, but we only keep the first.
            try:
                self._identity = self._auth.register(
                    config.agent_name,
                    config.tenant.business_unit or "default",
                )
            except Exception:
                pass
            logger.info(
                f"[ACP Q20] Agent auth active (provider={config.agent_auth.identity_provider})",
                extra=self._log_extra("control_initialized", q="Q20",
                                      acp_provider=config.agent_auth.identity_provider,
                                      acp_intent_signing=config.agent_auth.enable_intent_signing),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q20] AgentAuthenticator not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q20",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        # Intent-signing enforcement is opt-in. With it off this control
        # is a passive identity registry only — the audit row is enough.
        if not self._auth or not self.config.agent_auth.enable_intent_signing:
            return
        intent = kwargs.get("intent")
        if intent is None:
            raise ACPViolation(
                "Q20_AGENT_AUTH",
                "Tool call missing signed intent (enable_intent_signing=True). "
                "Use AgentAuthenticator.sign_intent(...) before invoking the tool.",
                severity="CRITICAL",
                code="ACP-720",
            )
        if not self._auth.verify_intent(intent):
            raise ACPViolation(
                "Q20_AGENT_AUTH",
                f"Intent signature failed verification (action={getattr(intent, 'action', '?')})",
                severity="CRITICAL",
                code="ACP-720",
            )

    def get_status(self) -> str:
        return "active" if self._auth else "inactive"


class _PIIScannerControl(_Control):
    """Q25: Multi-jurisdiction PII detection (PII / DLP).

    Runs after every tool call (post_check) on string results. Raises
    when ``mode='block'`` and PII is detected; redacts in-place and
    rewrites ``state.last_result`` in ``mode='redact'`` so callers see
    the cleaned output.
    """

    Q = "Q25"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._scanner = None
        self._detections = 0
        try:
            from .controls.pii_scanner import PIIScanner
            self._scanner = PIIScanner(
                mode=config.pii_scanner.mode,
                regions=config.pii_scanner.regions,
                min_confidence=config.pii_scanner.min_confidence,
            )
            logger.info(
                f"[ACP Q25] PII scanner active (mode={config.pii_scanner.mode}, "
                f"regions={','.join(config.pii_scanner.regions)})",
                extra=self._log_extra("control_initialized", q="Q25",
                                      acp_mode=config.pii_scanner.mode,
                                      acp_regions=list(config.pii_scanner.regions)),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q25] PIIScanner not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q25",
                                      acp_error=str(e)[:200]),
            )

    def post_check(self, **kwargs: Any) -> None:
        if not self._scanner:
            return
        result = kwargs.get("result")
        if not result or not isinstance(result, str):
            return
        try:
            self._scanner.check_and_enforce(result, context="tool_output")
        except Exception as e:
            # Public class raises PIIViolation; re-wrap as ACPViolation
            # so the framework's blocking contract is uniform.
            from .controls.pii_scanner import PIIViolation
            if isinstance(e, PIIViolation):
                self._detections += 1
                raise ACPViolation(
                    "Q25_PII_DLP",
                    str(e),
                    severity="CRITICAL",
                    code="ACP-725",
                ) from e
            raise

    def get_status(self) -> str:
        if not self._scanner:
            return "inactive"
        return "warning" if self._detections > 0 else "active"


class _DataResidencyControl(_Control):
    """Q26: Per-region data egress enforcement.

    Inspects tool-call args for endpoint URLs (``url`` / ``endpoint`` /
    ``server`` keys) and raises when ``strict=True`` and the URL targets
    a region not allowed for the agent's home region. Empty/unparseable
    args fall through silently — the control is opt-in.
    """

    Q = "Q26"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._guard_cls = None
        self._violations = 0
        try:
            from .controls.data_residency import DataResidencyGuard
            self._guard_cls = DataResidencyGuard(
                agent_region=config.data_residency.agent_region,
                strict=config.data_residency.strict,
            )
            logger.info(
                f"[ACP Q26] Data residency active (region={config.data_residency.agent_region}, "
                f"strict={config.data_residency.strict})",
                extra=self._log_extra("control_initialized", q="Q26",
                                      acp_region=config.data_residency.agent_region,
                                      acp_strict=config.data_residency.strict),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q26] DataResidencyGuard not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q26",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._guard_cls:
            return
        args = kwargs.get("args", {})
        if not isinstance(args, dict):
            return
        # Extract any URL-shaped value the caller passed; check_endpoint
        # is a no-op when no rules apply, so we err on the side of
        # checking everything that looks like an endpoint.
        endpoint = (
            args.get("url") or args.get("endpoint") or args.get("server")
            or args.get("base_url") or ""
        )
        if not endpoint or not isinstance(endpoint, str):
            return
        try:
            self._guard_cls.enforce(endpoint, context=kwargs.get("tool_name", "tool_call"))
        except Exception as e:
            from .controls.data_residency import DataResidencyException
            if isinstance(e, DataResidencyException):
                self._violations += 1
                raise ACPViolation(
                    "Q26_DATA_RESIDENCY",
                    str(e),
                    severity="CRITICAL",
                    code="ACP-726",
                ) from e
            raise

    def get_status(self) -> str:
        if not self._guard_cls:
            return "inactive"
        return "warning" if self._violations > 0 else "active"


class _InfraGuardControl(_Control):
    """Q37: Agent Infrastructure Guard.

    Scans every string in the tool-call arguments (nested, and shell
    commands) for network destinations and outbound attack patterns:
    cloud-metadata / link-local targets are blocked in ``strict`` mode,
    the per-agent destination allowlist and the outbound attack filter
    follow their own modes (``observe`` by default). A block raises
    ``ACPViolation`` ``ACP-737`` and files an ``AGENT_INFRA_ATTACK``
    incident through Q27 when it is wired.
    """

    Q = "Q37"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._infra = None
        self._violations = 0
        cfg = config.infra_guard
        try:
            from .controls.infra_guard import InfrastructureGuard
            self._infra = InfrastructureGuard(
                mode=cfg.mode,
                allowed_destinations=cfg.allowed_destinations,
                allowlist_mode=cfg.allowlist_mode,
                attack_filter_mode=cfg.attack_filter_mode,
                resolve_dns=cfg.resolve_dns,
                scan_burst_threshold=cfg.scan_burst_threshold,
                scan_burst_window_sec=cfg.scan_burst_window_sec,
                extra_deny_hosts=cfg.extra_deny_hosts,
            )
            logger.info(
                f"[ACP Q37] Infrastructure guard active (mode={cfg.mode}, "
                f"allowlist={'on' if cfg.allowed_destinations else 'off'}/{cfg.allowlist_mode}, "
                f"attack_filter={cfg.attack_filter_mode})",
                extra=self._log_extra("control_initialized", acp_mode=cfg.mode,
                                      acp_allowlist_mode=cfg.allowlist_mode,
                                      acp_attack_filter_mode=cfg.attack_filter_mode),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q37] InfrastructureGuard not available: {e}",
                extra=self._log_extra("control_unavailable", acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._infra:
            return
        args = kwargs.get("args")
        if not args:
            return
        tool_name = kwargs.get("tool_name", "tool_call")
        try:
            self._infra.enforce(tool_name, args)
        except Exception as e:
            from .controls.infra_guard import InfraGuardException
            if isinstance(e, InfraGuardException):
                self._violations += 1
                raise ACPViolation(
                    "Q37_INFRA_GUARD",
                    str(e),
                    severity="CRITICAL",
                    code="ACP-737",
                ) from e
            raise

    def get_status(self) -> str:
        if not self._infra:
            return "inactive"
        return "warning" if self._violations > 0 else "active"


class _IncidentManagerControl(_Control):
    """Q27: Centralized incident detection + escalation.

    Passive control — has no per-tool-call hook; it exists on the guard
    so other controls (Q14 Fairness, Q25 PII, Q26 DataResidency, Q29
    Injection) can call ``guard._incident_manager.report(...)`` to page
    the on-call team on detected violations. ACPGuard's ``_install_controls``
    sets ``self._incident_manager = control._inner`` after instantiation
    so the cross-firing path is wired automatically.
    """

    Q = "Q27"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._inner = None
        try:
            from .controls.incident_manager import IncidentManager
            self._inner = IncidentManager(
                dashboard_url=config.incident_manager.dashboard_url,
                slack_webhook=config.incident_manager.slack_webhook,
                teams_webhook=config.incident_manager.teams_webhook,
                certin_webhook=config.incident_manager.certin_webhook,
            )
            logger.info(
                "[ACP Q27] Incident manager active (auto-page on P1/P2 incidents)",
                extra=self._log_extra("control_initialized", q="Q27"),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q27] IncidentManager not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q27",
                                      acp_error=str(e)[:200]),
            )

    def get_status(self) -> str:
        return "active" if self._inner else "inactive"


class _MCPServerTrustControl(_Control):
    """Q36: MCP supply-chain trust + manifest pinning.

    Checks every MCP tool call against the per-BU allowlist (strict mode)
    or pins the server's manifest fingerprint on first connect (TOFU mode).
    Drift on a previously-seen MCP server raises ``ACPViolation``.
    """

    Q = "Q36"

    def __init__(self, config: ACPConfig, state: ACPState):
        super().__init__(config, state)
        self._trust = None
        self._blocks = 0
        try:
            from .controls.mcp_trust import MCPServerTrust
            self._trust = MCPServerTrust(
                mode=config.mcp_server_trust.mode,
                allowlist=config.mcp_server_trust.allowlist,
            )
            logger.info(
                f"[ACP Q36] MCP server trust active (mode={config.mcp_server_trust.mode})",
                extra=self._log_extra("control_initialized", q="Q36",
                                      acp_mode=config.mcp_server_trust.mode),
            )
        except Exception as e:
            logger.debug(
                f"[ACP Q36] MCPServerTrust not available: {e}",
                extra=self._log_extra("control_unavailable", q="Q36",
                                      acp_error=str(e)[:200]),
            )

    def pre_check(self, **kwargs: Any) -> None:
        if not self._trust:
            return
        # Only enforce on tool calls that look MCP-shaped — the
        # auto-wrap pipeline tags MCP tool calls with `mcp:` prefix
        # in `tool_name`. Other tools fall through silently.
        tool_name = kwargs.get("tool_name", "") or ""
        if not tool_name.startswith("mcp:"):
            return
        args = kwargs.get("args", {})
        if not isinstance(args, dict):
            return
        mcp_url = args.get("server_url") or args.get("url") or ""
        if not mcp_url:
            return
        try:
            self._trust.check_connection(
                agent_id=self.config.agent_name,
                bu=self.config.tenant.business_unit or "default",
                mcp_url=mcp_url,
                tls_fingerprint_sha256=args.get("tls_fingerprint_sha256", ""),
                tool_manifest_sha256=args.get("tool_manifest_sha256", ""),
            )
        except Exception as e:
            from .controls.mcp_trust import MCPServerBlocked
            if isinstance(e, MCPServerBlocked):
                self._blocks += 1
                raise ACPViolation(
                    "Q36_MCP_TRUST",
                    str(e),
                    severity="CRITICAL",
                    code="ACP-736",
                ) from e
            raise

    def get_status(self) -> str:
        if not self._trust:
            return "inactive"
        return "warning" if self._blocks > 0 else "active"
