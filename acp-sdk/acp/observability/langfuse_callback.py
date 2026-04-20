"""ACPLangfuseCallback — Deep Langfuse integration for all ACP controls.

Maps ACP events to Langfuse traces, generations, and scores:
  Q1  Loop Guard   → trace span for iteration count, alert on threshold
  Q3  Versioning   → experiment for A/B prompt comparison
  Q4  Tracing      → full node-level trace with generation per LLM call
  Q7  Quality      → custom score with business-impact weighting
  Q10 Drift        → time-series dashboards for quality degradation
  Q11 Cost         → generation.usage for per-call cost tracking
  Q12 Feedback     → score from human annotations feeds reward model
  Q17 Experiment   → experiment for A/B agent variants
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.observability.langfuse")


@dataclass
class _PendingSpan:
    """Internal tracking for open spans before Langfuse flush."""

    span_id: str
    trace_id: str
    name: str
    start_time: float
    metadata: dict[str, Any] = field(default_factory=dict)


class ACPLangfuseCallback:
    """Drop-in callback that maps ACP events to Langfuse observability.

    Works with or without Langfuse installed. When Langfuse is not available,
    events are logged to Python logging as a fallback.

    Usage:
        from acp.observability import ACPLangfuseCallback

        callback = ACPLangfuseCallback(
            project="hindalco-procurement",
            business_unit="hindalco",
            cost_budget_usd=100.0,
            quality_threshold=0.85,
        )

        # Register with ACPGuard
        guard.on_event(callback.handle_event)

        # Or use standalone
        callback.trace_tool_call("sap_query", input={"q": "..."}, output={"data": "..."})
        callback.score_decision("d1", quality=0.92, business_impact=50000)
    """

    def __init__(
        self,
        project: str = "acp",
        business_unit: str = "default",
        cost_budget_usd: float | None = None,
        quality_threshold: float = 0.85,
        alert_on_loop: bool = True,
        trace_decisions: bool = True,
        langfuse_public_key: str | None = None,
        langfuse_secret_key: str | None = None,
        langfuse_host: str | None = None,
        enabled: bool = True,
    ):
        self.project = project
        self.business_unit = business_unit
        self.cost_budget_usd = cost_budget_usd
        self.quality_threshold = quality_threshold
        self.alert_on_loop = alert_on_loop
        self.trace_decisions = trace_decisions
        self.enabled = enabled

        self._langfuse = None
        self._current_trace_id: str | None = None
        self._pending_spans: dict[str, _PendingSpan] = {}
        self._total_cost: float = 0.0
        self._scores: list[dict[str, Any]] = []
        self._events: list[dict[str, Any]] = []

        if enabled:
            self._init_langfuse(langfuse_public_key, langfuse_secret_key, langfuse_host)

    def _init_langfuse(
        self,
        public_key: str | None,
        secret_key: str | None,
        host: str | None,
    ) -> None:
        """Try to initialize Langfuse client. Falls back to logging."""
        try:
            from langfuse import Langfuse

            kwargs: dict[str, Any] = {}
            if public_key:
                kwargs["public_key"] = public_key
            if secret_key:
                kwargs["secret_key"] = secret_key
            if host:
                kwargs["host"] = host

            self._langfuse = Langfuse(**kwargs)
            logger.info("[Langfuse] Connected successfully")
        except ImportError:
            logger.info("[Langfuse] Not installed — using logging fallback. pip install langfuse")
        except Exception as e:
            logger.warning(f"[Langfuse] Connection failed: {e} — using logging fallback")

    # --- Event Handler (for ACPGuard.on_event) ---

    def handle_event(self, event: Any) -> None:
        """Handle an ACPEvent from ACPGuard."""
        event_type = getattr(event, "event_type", "")
        data = getattr(event, "data", {})
        agent_name = getattr(event, "agent_name", "")
        bu = getattr(event, "business_unit", self.business_unit)

        record = {
            "event_type": event_type,
            "agent_name": agent_name,
            "business_unit": bu,
            "timestamp": time.time(),
            "data": data,
        }
        self._events.append(record)

        if event_type == "tool_call_start":
            self._on_tool_start(data, agent_name)
        elif event_type == "tool_call_end":
            self._on_tool_end(data, agent_name)
        elif event_type == "decision":
            self._on_decision(data, agent_name)
        elif event_type == "override":
            self._on_override(data, agent_name)
        elif event_type == "session_end":
            self._on_session_end(data, agent_name)

    def _on_tool_start(self, data: dict, agent_name: str) -> None:
        tool = data.get("tool", "unknown")
        iteration = data.get("iteration", 0)

        span_id = uuid.uuid4().hex[:12]
        self._pending_spans[tool] = _PendingSpan(
            span_id=span_id,
            trace_id=self._ensure_trace(agent_name),
            name=tool,
            start_time=time.time(),
            metadata={"iteration": iteration},
        )

        if self.alert_on_loop and iteration > 10:
            logger.warning(f"[Langfuse] High iteration count: {iteration} for {tool}")
            self._log_score("loop_risk", iteration / 20.0, comment=f"Iteration {iteration}")

    def _on_tool_end(self, data: dict, agent_name: str) -> None:
        tool = data.get("tool", "unknown")
        cost = data.get("cost_usd", 0.0)
        tokens = data.get("tokens", 0)
        success = data.get("success", True)

        self._total_cost += cost

        pending = self._pending_spans.pop(tool, None)
        duration_ms = (time.time() - pending.start_time) * 1000 if pending else 0

        if self._langfuse:
            try:
                trace = self._langfuse.trace(id=self._current_trace_id)
                trace.span(
                    name=tool,
                    start_time=pending.start_time if pending else time.time(),
                    end_time=time.time(),
                    metadata={
                        "tokens": tokens,
                        "cost_usd": cost,
                        "success": success,
                        "duration_ms": duration_ms,
                        "business_unit": self.business_unit,
                    },
                )
            except Exception as e:
                logger.debug(f"[Langfuse] Span error: {e}")

        logger.info(
            f"[Q4] Tool: {tool} | success={success} | "
            f"tokens={tokens} | cost=${cost:.4f} | {duration_ms:.0f}ms"
        )

        if self.cost_budget_usd and self._total_cost > self.cost_budget_usd * 0.9:
            logger.warning(
                f"[Q11] Cost alert: ${self._total_cost:.4f} / ${self.cost_budget_usd:.4f} "
                f"({self._total_cost / self.cost_budget_usd:.0%})"
            )

    def _on_decision(self, data: dict, agent_name: str) -> None:
        if not self.trace_decisions:
            return
        decision_id = data.get("decision_id", "")
        confidence = data.get("confidence", 0.0)
        logger.info(
            f"[Q4] Decision: {decision_id} (confidence: {confidence:.2f})",
            extra={"event": "control_action", "acp_control_q": "Q4",
                   "acp_decision_id": decision_id,
                   "acp_confidence": round(confidence, 2)},
        )
        self._log_score("decision_confidence", confidence, comment=decision_id)

    def _on_override(self, data: dict, agent_name: str) -> None:
        decision_id = data.get("decision_id", "")
        reason = data.get("reason", "")
        logger.info(
            f"[Q7/Q12] Override: {decision_id} — {reason}",
            extra={"event": "control_action", "acp_control_q": "Q7",
                   "acp_decision_id": decision_id,
                   "acp_action": "human_override",
                   "acp_reason": str(reason)[:200]},
        )
        self._log_score("human_override", 1.0, comment=f"{decision_id}: {reason}")

    def _on_session_end(self, data: dict, agent_name: str) -> None:
        logger.info(
            f"[Session End] {agent_name} | iterations={data.get('iterations')} | "
            f"cost=${data.get('cost_usd', 0):.4f} | overrides={data.get('overrides', 0)}"
        )
        self.flush()

    # --- Standalone API ---

    def trace_tool_call(
        self,
        tool_name: str,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        tokens_used: int = 0,
        cost_usd: float = 0.0,
        duration_ms: float = 0.0,
        success: bool = True,
    ) -> None:
        """Trace a tool call directly (without ACPGuard)."""
        trace_id = self._ensure_trace("direct")
        self._total_cost += cost_usd

        if self._langfuse:
            try:
                trace = self._langfuse.trace(id=trace_id)
                trace.span(
                    name=tool_name,
                    input=input_data,
                    output=output_data,
                    metadata={
                        "tokens": tokens_used,
                        "cost_usd": cost_usd,
                        "success": success,
                        "duration_ms": duration_ms,
                        "business_unit": self.business_unit,
                    },
                )
            except Exception as e:
                logger.debug(f"[Langfuse] Span error: {e}")

        logger.info(
            f"[Q4] Tool: {tool_name} | success={success} | "
            f"tokens={tokens_used} | cost=${cost_usd:.4f}"
        )

    def trace_llm_call(
        self,
        model: str,
        input_messages: list[dict[str, str]] | None = None,
        output_text: str = "",
        tokens_input: int = 0,
        tokens_output: int = 0,
        cost_usd: float = 0.0,
        temperature: float = 0.0,
    ) -> None:
        """Trace an LLM generation call."""
        trace_id = self._ensure_trace("direct")
        self._total_cost += cost_usd

        if self._langfuse:
            try:
                trace = self._langfuse.trace(id=trace_id)
                trace.generation(
                    name=f"llm_{model}",
                    model=model,
                    input=input_messages,
                    output=output_text,
                    usage={
                        "input": tokens_input,
                        "output": tokens_output,
                        "total": tokens_input + tokens_output,
                    },
                    metadata={
                        "cost_usd": cost_usd,
                        "temperature": temperature,
                        "business_unit": self.business_unit,
                    },
                )
            except Exception as e:
                logger.debug(f"[Langfuse] Generation error: {e}")

    def score_decision(
        self,
        decision_id: str,
        quality: float = 0.0,
        business_impact: float = 0.0,
        compliance: float = 1.0,
        comment: str = "",
    ) -> None:
        """Score a decision for quality metrics (Q7)."""
        scores = {
            "quality": quality,
            "business_impact": business_impact,
            "compliance": compliance,
        }

        for name, value in scores.items():
            self._log_score(name, value, comment=f"{decision_id}: {comment}")

        if quality < self.quality_threshold:
            logger.warning(
                f"[Q7] Decision {decision_id} quality {quality:.2f} "
                f"below threshold {self.quality_threshold:.2f}"
            )

    def _log_score(self, name: str, value: float, comment: str = "") -> None:
        """Log a score to Langfuse and local store."""
        record = {"name": name, "value": value, "comment": comment, "timestamp": time.time()}
        self._scores.append(record)

        if self._langfuse and self._current_trace_id:
            try:
                self._langfuse.score(
                    trace_id=self._current_trace_id,
                    name=name,
                    value=value,
                    comment=comment,
                )
            except Exception as e:
                logger.debug(f"[Langfuse] Score error: {e}")

    def _ensure_trace(self, agent_name: str) -> str:
        """Ensure a trace exists for this session."""
        if not self._current_trace_id:
            self._current_trace_id = uuid.uuid4().hex
            if self._langfuse:
                try:
                    self._langfuse.trace(
                        id=self._current_trace_id,
                        name=f"acp_{agent_name}",
                        metadata={
                            "project": self.project,
                            "business_unit": self.business_unit,
                        },
                    )
                except Exception as e:
                    logger.debug(f"[Langfuse] Trace error: {e}")
        return self._current_trace_id

    def flush(self) -> None:
        """Flush pending data to Langfuse."""
        if self._langfuse:
            try:
                self._langfuse.flush()
            except Exception as e:
                logger.debug(f"[Langfuse] Flush error: {e}")

    def get_scores(self) -> list[dict[str, Any]]:
        """Return all logged scores."""
        return list(self._scores)

    def get_events(self) -> list[dict[str, Any]]:
        """Return all logged events."""
        return list(self._events)

    def get_total_cost(self) -> float:
        """Return total cost tracked."""
        return self._total_cost
