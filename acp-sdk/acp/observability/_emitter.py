"""Shared llm_call span emitter — used by every provider patcher and
framework callback so spans land at the dashboard in a single consistent shape.

Reads env once at import:
    ACP_DASHBOARD_URL, ACP_API_KEY,
    ACP_AGENT_CODE, ACP_AGENT_NAME, ACP_BU, ACP_PROCESS_NAME.

Public API:
    emit_llm_span({...})             — fire-and-forget POST /api/traces/batch
    build_llm_span(...)              — shape a dict; callers may enrich
    estimate_cost_usd(model, in, out)
    count_tokens_local(text, model)
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Any

logger = logging.getLogger("acp.emitter")

# Reused pricing table + tokenizer logic — single source of truth. Other
# modules import these rather than duplicating the pricing list.
_PRICE_PER_MTOK: list[tuple[str, tuple[float, float]]] = [
    # Anthropic
    ("claude-opus-4", (15.0, 75.0)),
    ("claude-sonnet-4", (3.0, 15.0)),
    ("claude-haiku-4", (0.8, 4.0)),
    ("claude-3-5-sonnet", (3.0, 15.0)),
    ("claude-3-5-haiku", (0.8, 4.0)),
    ("claude-3-opus", (15.0, 75.0)),
    ("claude-3-sonnet", (3.0, 15.0)),
    ("claude-3-haiku", (0.25, 1.25)),
    # OpenAI
    ("gpt-5-chat-latest", (1.25, 10.00)),
    ("gpt-5-codex", (1.25, 10.00)),
    ("gpt-5-mini", (0.25, 2.00)),
    ("gpt-5-nano", (0.05, 0.40)),
    ("gpt-5", (1.25, 10.00)),
    ("gpt-4o-mini", (0.15, 0.60)),
    ("gpt-4o", (2.50, 10.00)),
    ("gpt-4.1-mini", (0.40, 1.60)),
    ("gpt-4.1-nano", (0.10, 0.40)),
    ("gpt-4.1", (2.00, 8.00)),
    ("gpt-4-turbo", (10.0, 30.0)),
    ("gpt-4", (30.0, 60.0)),
    ("gpt-3.5-turbo", (0.50, 1.50)),
    ("o1-mini", (1.10, 4.40)),
    ("o1-preview", (15.0, 60.0)),
    ("o1", (15.0, 60.0)),
    ("o3-mini", (1.10, 4.40)),
    ("o3", (2.00, 8.00)),
    ("o4-mini", (1.10, 4.40)),
    ("o4", (2.00, 8.00)),
    # Google Gemini
    ("gemini-3-pro", (1.25, 10.00)),
    ("gemini-2.5-pro", (1.25, 10.00)),
    ("gemini-2.5-flash-lite", (0.075, 0.30)),
    ("gemini-2.5-flash", (0.30, 2.50)),
    ("gemini-2.0-flash-lite", (0.075, 0.30)),
    ("gemini-2.0-flash", (0.10, 0.40)),
    ("gemini-1.5-pro", (1.25, 5.00)),
    ("gemini-1.5-flash", (0.075, 0.30)),
    # xAI (Grok)
    ("grok-code-fast", (0.20, 1.50)),
    ("grok-4-fast", (0.20, 0.50)),
    ("grok-4", (3.00, 15.00)),
    ("grok-3-mini", (0.30, 0.50)),
    ("grok-3", (3.00, 15.00)),
    ("grok-2-vision", (2.00, 10.00)),
    ("grok-2", (2.00, 10.00)),
    ("grok-beta", (5.00, 15.00)),
    # Mistral
    ("mistral-large", (2.00, 6.00)),
    ("mistral-medium", (0.40, 2.00)),
    ("mistral-small", (0.10, 0.30)),
    ("ministral-8b", (0.10, 0.10)),
    ("ministral-3b", (0.04, 0.04)),
    ("codestral", (0.30, 0.90)),
    ("mixtral-8x22b", (2.00, 6.00)),
    ("mixtral-8x7b", (0.70, 0.70)),
    # Meta Llama
    ("llama-4-maverick", (0.27, 0.85)),
    ("llama-4-scout", (0.11, 0.34)),
    ("llama-3.3-70b", (0.59, 0.79)),
    ("llama-3.1-405b", (2.70, 2.70)),
    ("llama-3.1-70b", (0.88, 0.88)),
    ("llama-3.1-8b", (0.18, 0.18)),
    ("llama-3-70b", (0.90, 0.90)),
    ("llama-3-8b", (0.20, 0.20)),
    # DeepSeek
    ("deepseek-v3", (0.27, 1.10)),
    ("deepseek-r1", (0.55, 2.19)),
    ("deepseek-reasoner", (0.55, 2.19)),
    ("deepseek-chat", (0.27, 1.10)),
    # Alibaba Qwen
    ("qwen3-max", (1.60, 6.40)),
    ("qwen3-plus", (0.40, 1.20)),
    ("qwen3-turbo", (0.20, 0.60)),
    ("qwen-max", (1.60, 6.40)),
    ("qwen-plus", (0.40, 1.20)),
    ("qwen-turbo", (0.20, 0.60)),
    ("qwq-32b", (0.15, 0.50)),
    # Cohere
    ("command-a", (2.50, 10.00)),
    ("command-r-plus", (2.50, 10.00)),
    ("command-r7b", (0.0375, 0.15)),
    ("command-r", (0.15, 0.60)),
]


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Compute USD cost from tokens using the pricing table above.

    Falls back to a conservative $3 in / $15 out per MTok for unknown models
    so the cost is never silently zero.
    """
    m = (model or "").lower()
    in_p, out_p = 3.0, 15.0
    for key, price in _PRICE_PER_MTOK:
        if key in m:
            in_p, out_p = price
            break
    return round((input_tokens * in_p + output_tokens * out_p) / 1_000_000, 6)


def _pick_tiktoken_encoding(model: str) -> str:
    m = (model or "").lower()
    if any(k in m for k in ("gpt-5", "gpt-4o", "gpt-4.1", "o1", "o3", "o4")):
        return "o200k_base"
    return "cl100k_base"


def count_tokens_local(text: str, model: str) -> int:
    """Best-effort local token count for spans where the provider omitted usage."""
    if not text:
        return 0
    m = (model or "").lower()
    is_openai = any(k in m for k in ("gpt-", "o1-", "o1", "o3-", "o3", "o4-", "o4", "text-davinci"))

    if is_openai:
        try:
            import tiktoken
            try:
                enc = tiktoken.encoding_for_model(model)
            except Exception:
                enc = tiktoken.get_encoding(_pick_tiktoken_encoding(model))
            return len(enc.encode(text))
        except Exception:
            pass

    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        pass

    if "claude" in m:
        try:
            from anthropic import Anthropic  # type: ignore
            client = Anthropic()
            result = client.messages.count_tokens(
                model=model,
                messages=[{"role": "user", "content": text[:100_000]}],
            )
            return int(getattr(result, "input_tokens", 0) or 0)
        except Exception:
            pass

    return max(1, len(text) // 4)


class _Config:
    """Lazy env reader — picks up late-set vars (e.g. set by govern())."""

    @property
    def dashboard_url(self) -> str:
        return (os.environ.get("ACP_DASHBOARD_URL", "") or "").rstrip("/")

    @property
    def api_key(self) -> str:
        return os.environ.get("ACP_API_KEY", "") or ""

    @property
    def agent_code(self) -> str:
        return os.environ.get("ACP_AGENT_CODE", "") or ""

    @property
    def agent_name(self) -> str:
        return os.environ.get("ACP_AGENT_NAME", "") or ""

    @property
    def bu(self) -> str:
        return os.environ.get("ACP_BU", "") or ""

    @property
    def process_name(self) -> str:
        return os.environ.get("ACP_PROCESS_NAME", "") or ""


config = _Config()


def build_llm_span(
    *,
    model: str,
    provider: str,
    input_tokens: int,
    output_tokens: int,
    duration_ms: int,
    prompt_preview: str = "",
    response_preview: str = "",
    node_name: str = "",
    token_source: str = "llm_output",
    cost_usd: float | None = None,
    status: str = "completed",
    error: str | None = None,
    extra_metadata: dict | None = None,
) -> dict:
    """Build the canonical llm_call span payload accepted by /api/traces/batch."""
    if cost_usd is None:
        cost_usd = estimate_cost_usd(model, input_tokens, output_tokens)

    span_name = (node_name or (model.split("/")[-1] if "/" in model else model) or "llm_call")[:64]
    metadata = {"provider": provider, "token_source": token_source}
    if extra_metadata:
        metadata.update(extra_metadata)

    return {
        "span_id": f"llm_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}",
        "trace_id": "",
        "parent_id": None,
        "agent_id": config.agent_code,
        "agent_name": node_name or config.agent_name,
        "session_id": "",
        "bu": config.bu,
        "process_name": config.process_name,
        "name": span_name,
        "span_type": "llm_call",
        "llm_model": model,
        "llm_prompt": (prompt_preview or "")[:1000],
        "llm_response": (response_preview or "")[:1000],
        "prompt_tokens": int(input_tokens or 0),
        "completion_tokens": int(output_tokens or 0),
        "total_tokens": int(input_tokens or 0) + int(output_tokens or 0),
        "input_data": {},
        "output_data": {"preview": (response_preview or "")[:1000]},
        "status": status,
        "error": error,
        "cost_usd": cost_usd,
        "duration_ms": int(duration_ms or 0),
        "metadata": metadata,
    }


def emit_llm_span(span: dict) -> None:
    """Fire-and-forget POST of a single llm_call span."""
    url = config.dashboard_url
    if not url:
        logger.debug("[emitter] ACP_DASHBOARD_URL not set — span dropped")
        return
    try:
        import httpx
        with httpx.Client(timeout=3, headers={"X-API-Key": config.api_key}) as client:
            client.post(f"{url}/api/traces/batch", json=[span])
    except Exception as e:
        logger.debug(f"[emitter] flush failed ({type(e).__name__}): {e}")


def emit_llm_call(
    *,
    model: str,
    provider: str,
    input_tokens: int,
    output_tokens: int,
    duration_ms: int,
    **kwargs: Any,
) -> None:
    """Convenience: build + emit a span in one call."""
    emit_llm_span(build_llm_span(
        model=model,
        provider=provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        duration_ms=duration_ms,
        **kwargs,
    ))
