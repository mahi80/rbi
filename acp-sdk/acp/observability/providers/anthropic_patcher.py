"""Monkey-patch `anthropic.Anthropic` and `anthropic.AsyncAnthropic` so
every `messages.create` call emits an llm_call span.

Covers direct Anthropic usage (Claude.ai API), Anthropic Bedrock bindings
(`anthropic.AnthropicBedrock`), and Anthropic Vertex bindings.
"""
from __future__ import annotations

import functools
import logging
import time
from typing import Any

from acp.observability._emitter import (
    build_llm_span,
    count_tokens_local,
    emit_llm_span,
)

logger = logging.getLogger("acp.anthropic_patcher")


def _provider_for(client: Any) -> str:
    name = type(client).__name__
    if "Bedrock" in name:
        return "anthropic_bedrock"
    if "Vertex" in name:
        return "anthropic_vertex"
    return "anthropic"


def _messages_preview(messages: list | None, system: str | None = None) -> str:
    parts: list[str] = []
    if system:
        parts.append(f"system: {str(system)[:200]}")
    if messages:
        for m in messages[-3:]:
            if isinstance(m, dict):
                content = m.get("content", "")
                if isinstance(content, list):
                    content = " ".join(
                        str(b.get("text", b)) if isinstance(b, dict) else str(b)
                        for b in content
                    )
                parts.append(f"{m.get('role', 'user')}: {str(content)[:200]}")
            else:
                parts.append(str(getattr(m, "content", m))[:200])
    return "\n".join(parts)[:1000]


def _response_preview(response: Any) -> str:
    try:
        content = getattr(response, "content", None)
        if content:
            parts = []
            for b in content:
                if hasattr(b, "text"):
                    parts.append(b.text)
                elif isinstance(b, dict):
                    parts.append(str(b.get("text", "")))
            return " ".join(parts)[:1000]
    except Exception:
        pass
    return ""


def _extract_usage(response: Any) -> tuple[int, int, str]:
    try:
        usage = getattr(response, "usage", None)
        if usage is not None:
            in_tok = int(getattr(usage, "input_tokens", 0) or 0)
            out_tok = int(getattr(usage, "output_tokens", 0) or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass
    return 0, 0, "none"


def _emit(client: Any, model: str, messages: list | None, system: str | None, response: Any, duration_ms: int, error: str | None = None) -> None:
    provider = _provider_for(client)
    prompt_preview = _messages_preview(messages, system)
    if error is not None:
        emit_llm_span(build_llm_span(
            model=model or "unknown",
            provider=provider,
            input_tokens=0,
            output_tokens=0,
            duration_ms=duration_ms,
            prompt_preview=prompt_preview,
            status="failed",
            error=error[:500],
        ))
        return

    in_tok, out_tok, source = _extract_usage(response)
    resp_preview = _response_preview(response)

    if not in_tok and not out_tok:
        in_tok = count_tokens_local(prompt_preview, model)
        out_tok = count_tokens_local(resp_preview, model)
        source = "local_estimate"

    emit_llm_span(build_llm_span(
        model=model or "unknown",
        provider=provider,
        input_tokens=in_tok,
        output_tokens=out_tok,
        duration_ms=duration_ms,
        prompt_preview=prompt_preview,
        response_preview=resp_preview,
        token_source=source,
    ))


def _wrap_sync(original):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        t0 = time.time()
        model = kwargs.get("model", "")
        messages = kwargs.get("messages")
        system = kwargs.get("system")
        client = getattr(self, "_client", None)
        try:
            resp = original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(client, model, messages, system, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        if kwargs.get("stream"):
            return resp
        try:
            _emit(client, model, messages, system, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[anthropic_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def _wrap_async(original):
    @functools.wraps(original)
    async def wrapper(self, *args, **kwargs):
        t0 = time.time()
        model = kwargs.get("model", "")
        messages = kwargs.get("messages")
        system = kwargs.get("system")
        client = getattr(self, "_client", None)
        try:
            resp = await original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(client, model, messages, system, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        if kwargs.get("stream"):
            return resp
        try:
            _emit(client, model, messages, system, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[anthropic_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def patch() -> bool:
    try:
        from anthropic.resources.messages import Messages, AsyncMessages
    except ImportError:
        logger.debug("[anthropic_patcher] anthropic SDK not installed; skipping")
        return False

    if getattr(Messages.create, "_acp_patched", False):
        return True

    Messages.create = _wrap_sync(Messages.create)
    Messages.create._acp_patched = True
    AsyncMessages.create = _wrap_async(AsyncMessages.create)
    AsyncMessages.create._acp_patched = True

    logger.info("[anthropic_patcher] Anthropic client patched for llm_call telemetry")
    return True
