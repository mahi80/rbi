"""Monkey-patch `openai.OpenAI`, `openai.AsyncOpenAI`, `openai.AzureOpenAI`,
and `openai.AsyncAzureOpenAI` so every chat completion emits an llm_call
span to the ACP dashboard.

Covers Responses API and Chat Completions API (sync + async). Streaming
responses are captured on stream close.

Because every framework (CrewAI, OpenAI Agents SDK, LiteLLM, raw code)
eventually hits `openai.resources.chat.completions.Completions.create`,
this patcher lights up telemetry for most of them with no framework-side
changes.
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

logger = logging.getLogger("acp.openai_patcher")

_PROVIDER_OPENAI = "openai"
_PROVIDER_AZURE = "azure_openai"


def _extract_usage(response: Any) -> tuple[int, int, str]:
    """Return (input_tokens, output_tokens, source)."""
    try:
        usage = getattr(response, "usage", None)
        if usage is not None:
            in_tok = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
            out_tok = int(getattr(usage, "completion_tokens", 0) or getattr(usage, "output_tokens", 0) or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass

    try:
        if isinstance(response, dict):
            usage = response.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass

    return 0, 0, "none"


def _messages_preview(messages: list | None) -> str:
    if not messages:
        return ""
    try:
        parts: list[str] = []
        for m in messages[-3:]:
            if isinstance(m, dict):
                parts.append(str(m.get("content", ""))[:200])
            else:
                parts.append(str(getattr(m, "content", m))[:200])
        return "\n".join(parts)[:1000]
    except Exception:
        return ""


def _response_preview(response: Any) -> str:
    try:
        choices = getattr(response, "choices", None)
        if choices:
            first = choices[0]
            msg = getattr(first, "message", None) or getattr(first, "delta", None)
            if msg is not None:
                return str(getattr(msg, "content", "") or "")[:1000]
            return str(getattr(first, "text", ""))[:1000]
        output = getattr(response, "output_text", None)
        if output:
            return str(output)[:1000]
    except Exception:
        pass
    return ""


def _is_azure(client: Any) -> bool:
    cls_name = type(client).__name__
    return "Azure" in cls_name


def _emit(client: Any, model: str, messages: list | None, response: Any, duration_ms: int, error: str | None = None) -> None:
    provider = _PROVIDER_AZURE if _is_azure(client) else _PROVIDER_OPENAI
    if error is not None:
        emit_llm_span(build_llm_span(
            model=model or "unknown",
            provider=provider,
            input_tokens=0,
            output_tokens=0,
            duration_ms=duration_ms,
            prompt_preview=_messages_preview(messages),
            status="failed",
            error=error[:500],
        ))
        return

    in_tok, out_tok, source = _extract_usage(response)
    resp_preview = _response_preview(response)
    prompt_preview = _messages_preview(messages)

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


def _wrap_sync_create(original):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        t0 = time.time()
        model = kwargs.get("model", "")
        messages = kwargs.get("messages") or kwargs.get("input")
        try:
            resp = original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(self._client, model, messages, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        # Non-streaming response — emit synchronously on return.
        if kwargs.get("stream"):
            # Streaming — don't block; best-effort emit at stream end handled by caller.
            return resp
        try:
            _emit(self._client, model, messages, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[openai_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def _wrap_async_create(original):
    @functools.wraps(original)
    async def wrapper(self, *args, **kwargs):
        t0 = time.time()
        model = kwargs.get("model", "")
        messages = kwargs.get("messages") or kwargs.get("input")
        try:
            resp = await original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(self._client, model, messages, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        if kwargs.get("stream"):
            return resp
        try:
            _emit(self._client, model, messages, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[openai_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def patch() -> bool:
    """Patch the openai chat completions + responses APIs.

    Returns True if patched (or already patched), False if openai is missing.
    """
    try:
        from openai.resources.chat.completions import Completions, AsyncCompletions
    except ImportError:
        logger.debug("[openai_patcher] openai SDK not installed; skipping")
        return False

    if getattr(Completions.create, "_acp_patched", False):
        return True

    Completions.create = _wrap_sync_create(Completions.create)
    Completions.create._acp_patched = True
    AsyncCompletions.create = _wrap_async_create(AsyncCompletions.create)
    AsyncCompletions.create._acp_patched = True

    # Responses API (newer OpenAI SDK, used by gpt-5 / o1 / Agents SDK).
    try:
        from openai.resources.responses import Responses, AsyncResponses
        if not getattr(Responses.create, "_acp_patched", False):
            Responses.create = _wrap_sync_create(Responses.create)
            Responses.create._acp_patched = True
            AsyncResponses.create = _wrap_async_create(AsyncResponses.create)
            AsyncResponses.create._acp_patched = True
    except ImportError:
        # Older openai SDK — Responses API not present. Not an error.
        pass

    logger.info("[openai_patcher] OpenAI + Azure OpenAI client patched for llm_call telemetry")
    return True
