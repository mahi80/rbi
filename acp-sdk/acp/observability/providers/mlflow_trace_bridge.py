"""Bridge MLflow tracing spans → ACP audit events.

Databricks Mosaic AI agents and any MLflow-traced LangChain / LangGraph /
custom agent emit spans via `mlflow.tracing`. This module subscribes to
those spans and translates each tool/chain/retriever span into a
`tool_call_end` audit event.

LLM spans from MLflow are skipped here — they're already covered by the
`openai_patcher` / `anthropic_patcher` / `databricks_patcher` which sit
at the client-SDK level. This module only adds non-LLM coverage
(retrievers, tools, chains, custom spans).
"""
from __future__ import annotations

import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.mlflow_trace_bridge")

# Span types MLflow uses. LLM is intentionally excluded — covered elsewhere.
_AUDIT_SPAN_TYPES = {"TOOL", "CHAIN", "RETRIEVER", "AGENT", "PARSER", "RERANKER", "UNKNOWN"}


def _span_duration_ms(span: Any) -> int:
    try:
        start_ns = getattr(span, "start_time_ns", None) or getattr(span, "start_time", None) or 0
        end_ns = getattr(span, "end_time_ns", None) or getattr(span, "end_time", None) or 0
        if start_ns and end_ns:
            return int((end_ns - start_ns) / 1_000_000)
    except Exception:
        pass
    return 0


def _span_attrs(span: Any) -> dict:
    try:
        attrs = getattr(span, "attributes", None)
        if callable(attrs):
            return dict(attrs()) or {}
        if isinstance(attrs, dict):
            return attrs
    except Exception:
        pass
    return {}


def _emit_span(span: Any, guard: Any | None) -> None:
    try:
        span_type = str(getattr(span, "span_type", "") or _span_attrs(span).get("mlflow.spanType", "") or "UNKNOWN").upper()
        if span_type == "LLM" or span_type == "CHAT_MODEL":
            return  # covered by provider patchers
        if span_type not in _AUDIT_SPAN_TYPES:
            return

        name = str(getattr(span, "name", "") or "")
        status = str(getattr(span, "status", "") or "OK")
        success = status in ("OK", "UNSET", "COMPLETED")

        inputs = getattr(span, "inputs", None)
        outputs = getattr(span, "outputs", None)

        emit_tool_audit(
            guard,
            tool_name=f"mlflow.{span_type.lower()}.{name}".strip("."),
            args=inputs,
            result=outputs,
            success=success,
            error=None if success else f"mlflow span status: {status}",
            duration_ms=_span_duration_ms(span),
            framework="mlflow",
            extra_metadata={
                "mlflow_span_type": span_type,
                "mlflow_span_id": str(getattr(span, "span_id", "") or ""),
            },
        )
    except Exception as e:
        logger.debug(f"[mlflow_trace_bridge] span emit failed: {e}")


class _ACPMLflowProcessor:
    """MLflow SpanProcessor that forwards completed spans to ACP audit.

    We implement the OpenTelemetry SpanProcessor protocol MLflow accepts:
    on_start / on_end / shutdown / force_flush.
    """

    def __init__(self, guard: Any | None) -> None:
        self.guard = guard

    def on_start(self, span, parent_context=None):  # noqa: D401
        pass

    def on_end(self, span):  # noqa: D401
        _emit_span(span, self.guard)

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return True


_INSTALLED: dict[int, _ACPMLflowProcessor] = {}


def patch(guard: Any | None = None) -> bool:
    """Register an MLflow span processor that emits ACP audit events.

    Returns True if MLflow is installed and registration succeeded.
    """
    try:
        import mlflow.tracing as mt  # type: ignore
    except Exception:
        logger.debug("[mlflow_trace_bridge] mlflow not installed; skipping")
        return False

    key = id(guard)
    if key in _INSTALLED:
        return True

    processor = _ACPMLflowProcessor(guard)

    # MLflow exposes a private add_processor() on some versions; on others
    # we go through the OTEL tracer provider directly.
    registered = False
    try:
        if hasattr(mt, "add_processor"):
            mt.add_processor(processor)
            registered = True
    except Exception:
        pass

    if not registered:
        try:
            from opentelemetry import trace as otel_trace
            provider = otel_trace.get_tracer_provider()
            if hasattr(provider, "add_span_processor"):
                provider.add_span_processor(processor)
                registered = True
        except Exception as e:
            logger.debug(f"[mlflow_trace_bridge] OTEL registration failed: {e}")

    if registered:
        _INSTALLED[key] = processor
        logger.info("[mlflow_trace_bridge] MLflow span processor registered for ACP audit")
    return registered
