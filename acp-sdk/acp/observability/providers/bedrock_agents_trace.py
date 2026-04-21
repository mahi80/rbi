"""Parse AWS Bedrock Agents trace events into ACP spans + audit rows.

Bedrock Agents (`invoke_agent`) return a stream of trace events — each
containing orchestration, pre-processing, and post-processing phases that
embed:
  - ModelInvocationInput / ModelInvocationOutput   (LLM calls)
  - actionGroupInvocationInput / Output            (tool / action calls)
  - knowledgeBaseLookupInput / Output              (RAG retrievals)
  - rationale / observation                        (agent reasoning steps)

This module walks a trace stream and emits, per step:
  - an `llm_call` span for every ModelInvocation (Gap 1 — LLM telemetry)
  - a `tool_call_end` audit event for every actionGroup, knowledge-base
    lookup, and finalResponse (Gap 2 — audit trail)

Usage:
    from acp.observability.providers.bedrock_agents_trace import consume_invoke_agent_stream
    response = bedrock_agent_runtime.invoke_agent(...)
    summary = consume_invoke_agent_stream(response, guard=my_acp_guard)
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit
from acp.observability._emitter import build_llm_span, emit_llm_span

logger = logging.getLogger("acp.bedrock_agents")

_PROVIDER = "aws_bedrock_agents"


def _extract_from_model_invocation_output(output: dict) -> tuple[int, int, int, str]:
    """Pull (prompt_tokens, completion_tokens, duration_ms, response_preview) from
    a Bedrock Agents ModelInvocationOutput block."""
    metadata = output.get("metadata", {}) or {}
    usage = metadata.get("usage", {}) or {}
    in_tok = int(usage.get("inputTokens") or 0)
    out_tok = int(usage.get("outputTokens") or 0)
    duration_ms = int(metadata.get("totalTimeMs") or metadata.get("latencyMs") or 0)

    raw_response = output.get("rawResponse", {}) or {}
    content = raw_response.get("content", "")
    response_preview = str(content)[:1000] if content else ""
    return in_tok, out_tok, duration_ms, response_preview


def _extract_from_model_invocation_input(inp: dict) -> tuple[str, str]:
    """(model, prompt_preview) from a ModelInvocationInput block."""
    model = str(inp.get("foundationModel") or inp.get("modelId") or "")
    text = inp.get("text", "")
    if not text:
        inf_cfg = inp.get("inferenceConfiguration") or {}
        text = inf_cfg.get("text", "")
    return model, str(text)[:1000]


def _walk_trace_for_model_invocations(trace: dict) -> list[dict]:
    """Walk a trace event and collect dict{model, prompt, output} per invocation."""
    results: list[dict] = []

    # trace event structure:
    #   trace: { orchestrationTrace | preProcessingTrace | postProcessingTrace: {...} }
    for phase_key in ("orchestrationTrace", "preProcessingTrace", "postProcessingTrace"):
        phase = trace.get(phase_key)
        if not isinstance(phase, dict):
            continue

        inp = phase.get("modelInvocationInput")
        out = phase.get("modelInvocationOutput")
        if inp or out:
            entry = {"phase": phase_key}
            if inp:
                m, p = _extract_from_model_invocation_input(inp)
                entry["model"] = m
                entry["prompt_preview"] = p
            if out:
                in_tok, out_tok, duration_ms, resp_preview = _extract_from_model_invocation_output(out)
                entry["input_tokens"] = in_tok
                entry["output_tokens"] = out_tok
                entry["duration_ms"] = duration_ms
                entry["response_preview"] = resp_preview
            results.append(entry)

    return results


def _walk_trace_for_action_invocations(trace: dict) -> list[dict]:
    """Collect action-group / knowledge-base / finalResponse invocations.
    Each entry carries enough to emit a tool_call_end audit event."""
    results: list[dict] = []
    for phase_key in ("orchestrationTrace", "preProcessingTrace", "postProcessingTrace"):
        phase = trace.get(phase_key)
        if not isinstance(phase, dict):
            continue

        # actionGroupInvocationInput → actionGroupInvocationOutput
        ag_in = (phase.get("invocationInput") or {}).get("actionGroupInvocationInput")
        ag_out = (phase.get("observation") or {}).get("actionGroupInvocationOutput")
        if ag_in or ag_out:
            tool = ""
            if ag_in:
                tool = f"{ag_in.get('actionGroupName', '')}.{ag_in.get('function', '')}".strip(".")
            results.append({
                "phase": phase_key,
                "kind": "action_group",
                "tool_name": tool or "bedrock_action_group",
                "args": (ag_in or {}).get("parameters") or (ag_in or {}).get("requestBody") or {},
                "result": (ag_out or {}).get("text") or (ag_out or {}).get("output") or "",
                "return_control": (ag_in or {}).get("executionType") == "RETURN_CONTROL",
            })

        # knowledgeBaseLookupInput → knowledgeBaseLookupOutput
        kb_in = (phase.get("invocationInput") or {}).get("knowledgeBaseLookupInput")
        kb_out = (phase.get("observation") or {}).get("knowledgeBaseLookupOutput")
        if kb_in or kb_out:
            results.append({
                "phase": phase_key,
                "kind": "knowledge_base",
                "tool_name": f"kb.{(kb_in or {}).get('knowledgeBaseId', 'unknown')}",
                "args": {"query": (kb_in or {}).get("text", "")},
                "result": (kb_out or {}).get("retrievedReferences") or "",
                "return_control": False,
            })

        # finalResponse
        fr = (phase.get("observation") or {}).get("finalResponse")
        if fr:
            results.append({
                "phase": phase_key,
                "kind": "final_response",
                "tool_name": "bedrock_final_response",
                "args": {},
                "result": fr.get("text", ""),
                "return_control": False,
            })

    return results


def handle_trace_event(trace: Any, node_name: str = "", guard: Any | None = None) -> int:
    """Parse a single Bedrock Agents trace event and emit spans + audit rows.
    Returns total events emitted (llm spans + audit rows)."""
    if not isinstance(trace, dict):
        try:
            trace = json.loads(trace) if isinstance(trace, (str, bytes, bytearray)) else {}
        except Exception:
            return 0

    count = 0

    # 1. LLM spans per ModelInvocation
    for inv in _walk_trace_for_model_invocations(trace):
        if not inv.get("model") or (not inv.get("input_tokens") and not inv.get("output_tokens") and not inv.get("duration_ms")):
            continue
        try:
            emit_llm_span(build_llm_span(
                model=inv.get("model") or "unknown",
                provider=_PROVIDER,
                input_tokens=inv.get("input_tokens", 0),
                output_tokens=inv.get("output_tokens", 0),
                duration_ms=inv.get("duration_ms", 0),
                prompt_preview=inv.get("prompt_preview", ""),
                response_preview=inv.get("response_preview", ""),
                node_name=node_name,
                token_source="bedrock_agent_trace",
                extra_metadata={"bedrock_agent_phase": inv.get("phase", "")},
            ))
            count += 1
        except Exception:
            logger.debug("[bedrock_agents] llm emit failed", exc_info=True)

    # 2. Audit rows per action / KB / finalResponse
    for step in _walk_trace_for_action_invocations(trace):
        is_return_control = step.get("return_control", False)
        span_type = "hitl_pause" if is_return_control else "tool_call"
        try:
            emit_tool_audit(
                guard,
                tool_name=step["tool_name"],
                args=step.get("args"),
                result=step.get("result"),
                success=True,  # Bedrock returns results on observations; real errors come as trace.failureTrace
                span_type=span_type,
                framework="bedrock_agents",
                extra_metadata={
                    "bedrock_agent_phase": step.get("phase", ""),
                    "bedrock_step_kind": step.get("kind", ""),
                    "return_control": is_return_control,
                },
            )
            count += 1
        except Exception:
            logger.debug("[bedrock_agents] audit emit failed", exc_info=True)

    # 3. Failure trace, if present — emit a failed tool_call_end
    failure = trace.get("failureTrace")
    if isinstance(failure, dict) and failure.get("failureReason"):
        try:
            emit_tool_audit(
                guard,
                tool_name="bedrock_agent_failure",
                args=None,
                result=None,
                success=False,
                error=str(failure.get("failureReason"))[:500],
                framework="bedrock_agents",
            )
            count += 1
        except Exception:
            logger.debug("[bedrock_agents] failure emit failed", exc_info=True)

    return count


def consume_invoke_agent_stream(response: Any, node_name: str = "", guard: Any | None = None) -> dict:
    """Consume a boto3 bedrock-agent-runtime invoke_agent() response's
    `completion` stream, emitting spans + audit rows.

    Returns a summary dict {events: int, final_response: str}. The caller's
    iterator still yields all events — we just tap them.
    """
    events_emitted = 0
    chunks: list[str] = []
    completion = response.get("completion") if isinstance(response, dict) else None
    if completion is None:
        return {"events": 0, "final_response": ""}
    for event in completion:
        if not isinstance(event, dict):
            continue
        if "trace" in event:
            trace_payload = event["trace"].get("trace", event["trace"])
            events_emitted += handle_trace_event(trace_payload, node_name=node_name, guard=guard)
        # returnControl event at the top level (not inside trace)
        if "returnControl" in event:
            try:
                rc = event["returnControl"]
                invocation = (rc.get("invocationInputs") or [{}])[0]
                ag = invocation.get("actionGroupInvocationInput") or {}
                emit_tool_audit(
                    guard,
                    tool_name=f"{ag.get('actionGroupName','')}.{ag.get('function','')}".strip("."),
                    args=ag.get("parameters") or ag.get("requestBody") or {},
                    result=None,
                    success=True,
                    span_type="hitl_pause",
                    framework="bedrock_agents",
                    extra_metadata={"return_control": True, "invocation_id": rc.get("invocationId", "")},
                )
                events_emitted += 1
            except Exception:
                logger.debug("[bedrock_agents] returnControl emit failed", exc_info=True)
        chunk = event.get("chunk") or {}
        data = chunk.get("bytes")
        if data:
            try:
                chunks.append(data.decode("utf-8", errors="ignore"))
            except Exception:
                pass
    return {"events": events_emitted, "final_response": "".join(chunks)[:2000]}
