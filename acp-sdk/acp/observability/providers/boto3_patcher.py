"""Instrument AWS Bedrock Runtime via boto3 client.

Registers `before-call.bedrock-runtime.*` and `after-call.bedrock-runtime.*`
event handlers on every `boto3.client('bedrock-runtime')` instance so every
`InvokeModel`, `InvokeModelWithResponseStream`, `Converse`, and
`ConverseStream` call emits an llm_call span.

The standard boto3 event API is used — no class monkey-patching, so this
is safe to call alongside other instrumenters (OpenTelemetry, X-Ray).
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from acp.observability._emitter import (
    build_llm_span,
    count_tokens_local,
    emit_llm_span,
)

logger = logging.getLogger("acp.boto3_patcher")

_PROVIDER = "aws_bedrock"
# Request start timestamps keyed by the boto3 request context id.
_starts: dict[int, dict[str, Any]] = {}


def _extract_model_from_params(params: dict) -> str:
    return str(params.get("modelId", "") or "")


def _extract_prompt_preview_invoke(params: dict) -> str:
    try:
        body = params.get("body")
        if body is None:
            return ""
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", errors="ignore")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except Exception:
                return str(body)[:1000]
        # Anthropic on Bedrock
        if isinstance(body, dict):
            if "messages" in body:
                parts = []
                for m in body["messages"][-3:]:
                    content = m.get("content", "")
                    if isinstance(content, list):
                        content = " ".join(
                            str(b.get("text", b)) if isinstance(b, dict) else str(b)
                            for b in content
                        )
                    parts.append(f"{m.get('role','user')}: {str(content)[:200]}")
                return "\n".join(parts)[:1000]
            # Titan / Cohere / Meta
            if "inputText" in body:
                return str(body["inputText"])[:1000]
            if "prompt" in body:
                return str(body["prompt"])[:1000]
    except Exception:
        pass
    return ""


def _extract_prompt_preview_converse(params: dict) -> str:
    try:
        parts: list[str] = []
        system = params.get("system") or []
        for s in system[:1]:
            if isinstance(s, dict) and s.get("text"):
                parts.append(f"system: {str(s['text'])[:200]}")
        for m in (params.get("messages") or [])[-3:]:
            content = m.get("content", [])
            text_parts: list[str] = []
            for c in content:
                if isinstance(c, dict) and "text" in c:
                    text_parts.append(str(c["text"]))
            parts.append(f"{m.get('role','user')}: {(' '.join(text_parts))[:200]}")
        return "\n".join(parts)[:1000]
    except Exception:
        return ""


def _extract_usage_invoke(response_body: Any) -> tuple[int, int, str]:
    """Parse usage from InvokeModel response body (format depends on model)."""
    try:
        body = response_body
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", errors="ignore")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except Exception:
                return 0, 0, "none"
        if isinstance(body, dict):
            # Anthropic: usage.input_tokens/output_tokens
            usage = body.get("usage") or {}
            in_tok = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
            # Titan: inputTextTokenCount + results[].tokenCount
            if "inputTextTokenCount" in body:
                in_tok = int(body.get("inputTextTokenCount") or 0)
                out_tok = 0
                for r in body.get("results") or []:
                    out_tok += int(r.get("tokenCount") or 0)
                if in_tok or out_tok:
                    return in_tok, out_tok, "response.usage"
            # Cohere: meta.billed_units
            meta = body.get("meta") or {}
            bu = (meta.get("billed_units") or meta.get("billedUnits") or {})
            in_tok = int(bu.get("input_tokens") or 0)
            out_tok = int(bu.get("output_tokens") or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass
    return 0, 0, "none"


def _extract_response_preview_invoke(response_body: Any) -> str:
    try:
        body = response_body
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", errors="ignore")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except Exception:
                return str(body)[:1000]
        if isinstance(body, dict):
            # Anthropic
            content = body.get("content")
            if content:
                parts = []
                for b in content:
                    if isinstance(b, dict) and b.get("text"):
                        parts.append(str(b["text"]))
                if parts:
                    return " ".join(parts)[:1000]
            # Titan
            results = body.get("results")
            if results:
                return " ".join(str(r.get("outputText", "")) for r in results)[:1000]
            # Cohere
            if body.get("text"):
                return str(body["text"])[:1000]
            if body.get("generations"):
                return " ".join(str(g.get("text", "")) for g in body["generations"])[:1000]
    except Exception:
        pass
    return ""


def _extract_usage_converse(response: dict) -> tuple[int, int, str]:
    try:
        usage = (response or {}).get("usage") or {}
        in_tok = int(usage.get("inputTokens") or 0)
        out_tok = int(usage.get("outputTokens") or 0)
        if in_tok or out_tok:
            return in_tok, out_tok, "response.usage"
    except Exception:
        pass
    return 0, 0, "none"


def _extract_response_preview_converse(response: dict) -> str:
    try:
        output = (response or {}).get("output") or {}
        msg = output.get("message") or {}
        content = msg.get("content") or []
        parts: list[str] = []
        for c in content:
            if isinstance(c, dict) and "text" in c:
                parts.append(str(c["text"]))
        return " ".join(parts)[:1000]
    except Exception:
        return ""


def _before_call(params: dict, **kwargs: Any) -> None:
    context = kwargs.get("context") or {}
    key = id(context) if context else int(time.time() * 1_000_000)
    _starts[key] = {"t0": time.time(), "params": dict(params)}
    if context is not None:
        context["_acp_key"] = key


def _after_call(http_response: Any = None, parsed: Any = None, model: Any = None, context: Any = None, **kwargs: Any) -> None:
    # boto3 emits after-call with `parsed` (the parsed response dict). We
    # also tolerate older event signatures.
    context = context or {}
    key = context.get("_acp_key")
    start = _starts.pop(key, None) if key is not None else None

    operation_model = model
    operation_name = getattr(operation_model, "name", None) if operation_model else None
    params = (start or {}).get("params") or {}
    model_id = _extract_model_from_params(params)

    duration_ms = int((time.time() - (start or {}).get("t0", time.time())) * 1000)

    is_converse = (operation_name or "").lower().startswith("converse")

    if is_converse:
        prompt_preview = _extract_prompt_preview_converse(params)
        response_preview = _extract_response_preview_converse(parsed or {})
        in_tok, out_tok, source = _extract_usage_converse(parsed or {})
    else:
        prompt_preview = _extract_prompt_preview_invoke(params)
        response_body = None
        try:
            body = (parsed or {}).get("body") if isinstance(parsed, dict) else None
            if body is not None and hasattr(body, "read"):
                response_body = body.read()
                # Put it back so caller can still read it.
                try:
                    import io
                    parsed["body"] = io.BytesIO(response_body)
                except Exception:
                    pass
            else:
                response_body = body
        except Exception:
            pass
        response_preview = _extract_response_preview_invoke(response_body)
        in_tok, out_tok, source = _extract_usage_invoke(response_body)

    if not in_tok and not out_tok:
        in_tok = count_tokens_local(prompt_preview, model_id)
        out_tok = count_tokens_local(response_preview, model_id)
        source = "local_estimate"

    try:
        emit_llm_span(build_llm_span(
            model=model_id or "unknown",
            provider=_PROVIDER,
            input_tokens=in_tok,
            output_tokens=out_tok,
            duration_ms=duration_ms,
            prompt_preview=prompt_preview,
            response_preview=response_preview,
            token_source=source,
            extra_metadata={"bedrock_operation": operation_name or ""},
        ))
    except Exception:
        logger.debug("[boto3_patcher] emit failed", exc_info=True)


_INSTALLED = False


def patch() -> bool:
    """Register handlers on the default boto3 session so every bedrock-runtime
    client created after this point emits spans.
    """
    global _INSTALLED
    if _INSTALLED:
        return True
    try:
        import boto3
    except ImportError:
        logger.debug("[boto3_patcher] boto3 not installed; skipping")
        return False

    try:
        session = boto3.DEFAULT_SESSION or boto3.Session()
        boto3.DEFAULT_SESSION = session
        events = session.events
        # Wildcard covers InvokeModel, InvokeModelWithResponseStream,
        # Converse, ConverseStream.
        events.register("before-call.bedrock-runtime", _before_call)
        events.register("after-call.bedrock-runtime", _after_call)
        _INSTALLED = True
        logger.info("[boto3_patcher] Bedrock Runtime instrumented for llm_call telemetry")
        return True
    except Exception as e:
        logger.warning(f"[boto3_patcher] failed to register boto3 handlers: {e}")
        return False
