"""Q4: Tracing — Full trace capture, deterministic replay, structured decision logs.

ABG Risk: Without full trace capture, reproducing a wrong decision for a safety
incident report is impossible. Every node, tool call, and LLM call must be traceable.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from ..config import TracingConfig

logger = logging.getLogger("acp.tracing")


@dataclass
class TraceSpan:
    """A single span in a trace (node execution, tool call, or LLM call)."""

    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    parent_id: str | None = None
    name: str = ""
    span_type: str = ""  # node, tool_call, llm_call, decision
    start_time: float = field(default_factory=time.time)
    end_time: float | None = None
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    status: str = "running"  # running, completed, failed, timeout
    error: str | None = None
    tokens_used: int = 0
    cost_usd: float = 0.0
    llm_model: str = ""
    llm_prompt: str = ""
    llm_response: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def duration_ms(self) -> float | None:
        if self.end_time is None:
            return None
        return (self.end_time - self.start_time) * 1000

    def complete(self, output: dict[str, Any] | None = None, **kwargs: Any) -> None:
        self.end_time = time.time()
        self.status = "completed"
        if output:
            self.output_data = output
        self.metadata.update(kwargs)

    def fail(self, error: str) -> None:
        self.end_time = time.time()
        self.status = "failed"
        self.error = error


@dataclass
class Trace:
    """A complete trace for a single agent invocation."""

    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    agent_name: str = ""
    business_unit: str = ""
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    spans: list[TraceSpan] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    status: str = "running"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str, indent=2)


class Tracer:
    """Captures full execution traces for audit, debugging, and replay.

    Usage:
        tracer = Tracer(TracingConfig(), agent_name="procurement", business_unit="hindalco")

        span = tracer.start_span("sap_query", span_type="tool_call", input_data={"query": "..."})
        result = call_sap(...)
        tracer.end_span(span.span_id, output_data={"result": result})

        tracer.record_decision(
            decision_id="d1",
            input_summary="PR-1234 for aluminium",
            output_summary="Recommend Supplier ABC",
            reasoning="Lowest cost + fastest delivery",
            confidence=0.92,
        )

        trace = tracer.finalize()
    """

    def __init__(
        self,
        config: TracingConfig,
        agent_name: str = "",
        business_unit: str = "",
    ):
        self.config = config
        self.trace = Trace(agent_name=agent_name, business_unit=business_unit)
        self._span_stack: list[str] = []

    def start_span(
        self,
        name: str,
        span_type: str = "node",
        input_data: dict[str, Any] | None = None,
        parent_id: str | None = None,
        **metadata: Any,
    ) -> TraceSpan:
        """Start a new trace span."""
        parent = parent_id or (self._span_stack[-1] if self._span_stack else None)
        span = TraceSpan(
            name=name,
            span_type=span_type,
            parent_id=parent,
            input_data=input_data or {},
            metadata=metadata,
        )
        self.trace.spans.append(span)
        self._span_stack.append(span.span_id)
        return span

    def end_span(
        self,
        span_id: str,
        output_data: dict[str, Any] | None = None,
        tokens_used: int = 0,
        cost_usd: float = 0.0,
        error: str | None = None,
    ) -> TraceSpan | None:
        """End a trace span."""
        span = self._find_span(span_id)
        if not span:
            logger.warning(
                f"[Q4] Span not found: {span_id}",
                extra={"event": "control_skipped", "acp_control_q": "Q4",
                       "acp_span_id": span_id, "acp_reason": "span_not_found"},
            )
            return None

        span.tokens_used = tokens_used
        span.cost_usd = cost_usd

        if error:
            span.fail(error)
        else:
            span.complete(output_data)

        if self._span_stack and self._span_stack[-1] == span_id:
            self._span_stack.pop()

        return span

    def record_decision(
        self,
        decision_id: str,
        input_summary: str,
        output_summary: str,
        reasoning: str,
        evidence: list[str] | None = None,
        confidence: float = 0.0,
        **metadata: Any,
    ) -> None:
        """Record a structured decision for audit."""
        if not self.config.trace_decisions:
            return

        decision = {
            "decision_id": decision_id,
            "input_summary": input_summary,
            "output_summary": output_summary,
            "reasoning": reasoning,
            "evidence": evidence or [],
            "confidence": confidence,
            "timestamp": time.time(),
            **metadata,
        }
        self.trace.decisions.append(decision)
        logger.info(
            f"[Q4] Decision recorded: {decision_id} (confidence: {confidence:.2f})",
            extra={"event": "control_action", "acp_control_q": "Q4",
                   "acp_decision_id": decision_id,
                   "acp_confidence": round(confidence, 2)},
        )

    def finalize(self, status: str = "completed") -> Trace:
        """Finalize the trace."""
        self.trace.ended_at = time.time()
        self.trace.status = status
        return self.trace

    def _find_span(self, span_id: str) -> TraceSpan | None:
        for span in self.trace.spans:
            if span.span_id == span_id:
                return span
        return None

    def get_span_count(self) -> int:
        return len(self.trace.spans)

    def get_decision_count(self) -> int:
        return len(self.trace.decisions)

    def get_total_cost(self) -> float:
        return sum(s.cost_usd for s in self.trace.spans)

    def get_total_tokens(self) -> int:
        return sum(s.tokens_used for s in self.trace.spans)
