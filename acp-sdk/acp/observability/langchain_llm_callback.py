"""LangChain callback that reports LLM calls to the ACP dashboard.

Populates the Traces page Model/Tokens/Cost/Duration columns for LLM calls
made via LangChain / LangGraph (ChatAnthropic, ChatOpenAI, etc.).

Usage:
    from acp.observability.langchain_llm_callback import ACPLLMCallback
    llm = ChatAnthropic(model=..., callbacks=[ACPLLMCallback()])

Relies on these env vars (set by the same govern() onboarding):
    ACP_DASHBOARD_URL, ACP_API_KEY, ACP_AGENT_CODE, ACP_AGENT_NAME,
    ACP_BU, ACP_PROCESS_NAME.
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Any

try:
    from langchain_core.callbacks import BaseCallbackHandler  # type: ignore
except Exception:  # pragma: no cover
    class BaseCallbackHandler:  # minimal shim so import never hard-fails
        pass

logger = logging.getLogger("acp.llm_callback")

# Public pricing per 1M tokens (input, output). Ordered longest-prefix-first so
# "gpt-4o-mini" matches before "gpt-4o". Extend as needed.
_PRICE_PER_MTOK = [
    # Anthropic
    ("claude-opus-4", (15.0, 75.0)),
    ("claude-sonnet-4", (3.0, 15.0)),
    ("claude-haiku-4", (0.8, 4.0)),
    ("claude-3-5-sonnet", (3.0, 15.0)),
    ("claude-3-5-haiku", (0.8, 4.0)),
    ("claude-3-opus", (15.0, 75.0)),
    ("claude-3-sonnet", (3.0, 15.0)),
    ("claude-3-haiku", (0.25, 1.25)),
    # OpenAI — longer names first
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
    # Google Gemini — 2.5 / 2.0 / 1.5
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
    # Meta Llama (community-hosted pricing is a community avg — Groq, Together, Bedrock vary)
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


def _price_for(model: str) -> tuple[float, float]:
    m = (model or "").lower()
    for key, price in _PRICE_PER_MTOK:
        if key in m:
            return price
    # Unknown model — use a conservative mid-range default.
    return (3.0, 15.0)


def _estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_p, out_p = _price_for(model)
    return round((input_tokens * in_p + output_tokens * out_p) / 1_000_000, 6)


def _pick_tiktoken_encoding(model: str) -> str:
    """Return the correct tiktoken encoding name for an OpenAI model family.

    o200k_base — gpt-5, gpt-4o, gpt-4.1, o1/o3/o4 family
    cl100k_base — gpt-4, gpt-3.5, older
    """
    m = (model or "").lower()
    if any(k in m for k in ("gpt-5", "gpt-4o", "gpt-4.1", "o1", "o3", "o4")):
        return "o200k_base"
    return "cl100k_base"


def _count_tokens_local(text: str, model: str) -> int:
    """Local token count fallback when response metadata is missing.

    Model-aware:
      - OpenAI (gpt-*/o1/o3): tiktoken with the encoding matching the model.
      - Anthropic (claude-*): tiktoken cl100k_base first (fast, ~5% off),
        then anthropic.messages.count_tokens (authoritative but makes a
        round-trip — worth it only if we have no other signal).
      - Other / unknown: tiktoken cl100k_base → char/4 heuristic.
    """
    if not text:
        return 0
    m = (model or "").lower()

    is_openai = any(k in m for k in ("gpt-", "o1-", "o1", "o3-", "o3", "o4-", "o4", "text-davinci"))
    is_anthropic = "claude" in m
    is_grok = "grok" in m  # xAI — no public tokenizer; cl100k_base is closest

    # OpenAI path — tiktoken with the model-appropriate encoding.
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

    # Generic/Anthropic/Grok path — tiktoken cl100k_base is a decent approximation.
    # (xAI doesn't ship a public client-side tokenizer; this stays within
    # ~5-10% of the true Grok token count based on community benchmarks.)
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        pass

    # Anthropic authoritative (last resort — costs a round-trip).
    if is_anthropic:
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


class ACPLLMCallback(BaseCallbackHandler):
    """Captures LLM calls and flushes them to the ACP dashboard as llm_call spans."""

    def __init__(self, dashboard_url: str | None = None, api_key: str | None = None) -> None:
        self.dashboard_url = (dashboard_url or os.environ.get("ACP_DASHBOARD_URL", "")).rstrip("/")
        self.api_key = api_key or os.environ.get("ACP_API_KEY", "")
        self.agent_code = os.environ.get("ACP_AGENT_CODE", "")
        self.agent_name = os.environ.get("ACP_AGENT_NAME", "")
        self.bu = os.environ.get("ACP_BU", "")
        self.process_name = os.environ.get("ACP_PROCESS_NAME", "")
        self._starts: dict[Any, dict] = {}
        self._agent_id_cache: str | None = None

    def _agent_id(self) -> str:
        if self._agent_id_cache:
            return self._agent_id_cache
        if not self.dashboard_url or not self.agent_code:
            self._agent_id_cache = self.agent_code
            return self._agent_id_cache
        try:
            import httpx
            with httpx.Client(timeout=3, headers={"X-API-Key": self.api_key}) as client:
                r = client.get(f"{self.dashboard_url}/api/agents")
                if r.status_code == 200:
                    for a in r.json() if isinstance(r.json(), list) else r.json().get("agents", []):
                        if a.get("agent_code") == self.agent_code:
                            self._agent_id_cache = a.get("agent_id") or a.get("id") or self.agent_code
                            return self._agent_id_cache
        except Exception as e:
            logger.debug(f"[ACPLLMCallback] agent_id lookup failed: {e}")
        self._agent_id_cache = self.agent_code
        return self._agent_id_cache

    @staticmethod
    def _extract_node_name(tags: Any, metadata: Any) -> str:
        # LangGraph passes langgraph_node in metadata; also surfaces the node
        # name as a tag like "graph:step:<n>:<node>" in some versions.
        if isinstance(metadata, dict):
            for key in ("langgraph_node", "node", "name"):
                v = metadata.get(key)
                if v:
                    return str(v)
        if isinstance(tags, (list, tuple)):
            for t in tags:
                if isinstance(t, str) and t.startswith("graph:"):
                    return t.split(":")[-1]
        return ""

    def _record_start(self, run_id: Any, model: str, prompt_preview: str, node_name: str = "") -> None:
        self._starts[run_id] = {
            "t0": time.time(),
            "model": model or "unknown",
            "prompt": prompt_preview[:1000],
            "node_name": node_name,
        }

    def on_llm_start(self, serialized: dict, prompts: list, *, run_id: Any = None, tags: Any = None, metadata: Any = None, **kwargs: Any) -> None:
        model = (serialized or {}).get("kwargs", {}).get("model") or (serialized or {}).get("name", "")
        node_name = self._extract_node_name(tags, metadata)
        self._record_start(run_id, model, prompts[0] if prompts else "", node_name)

    def on_chat_model_start(self, serialized: dict, messages: list, *, run_id: Any = None, tags: Any = None, metadata: Any = None, **kwargs: Any) -> None:
        # bind_tools routes through this hook instead of on_llm_start.
        model = (serialized or {}).get("kwargs", {}).get("model") or (serialized or {}).get("name", "")
        prompt_preview = ""
        try:
            if messages and messages[0]:
                prompt_preview = "\n".join(str(getattr(m, "content", m))[:200] for m in messages[0][-3:])
        except Exception:
            prompt_preview = ""
        node_name = self._extract_node_name(tags, metadata)
        self._record_start(run_id, model, prompt_preview, node_name)

    def on_llm_end(self, response: Any, *, run_id: Any = None, **kwargs: Any) -> None:
        start = self._starts.pop(run_id, None)
        if not start:
            return
        duration_ms = int((time.time() - start["t0"]) * 1000)

        input_tokens = output_tokens = 0
        token_source = "none"
        try:
            llm_output = getattr(response, "llm_output", None) or {}
            usage = llm_output.get("usage") or llm_output.get("token_usage") or {}
            input_tokens = int(usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0)
            output_tokens = int(usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0)
            if input_tokens or output_tokens:
                token_source = "llm_output"
            if (not input_tokens and not output_tokens) and getattr(response, "generations", None):
                gen = response.generations[0][0] if response.generations[0] else None
                msg = getattr(gen, "message", None) if gen else None
                um = getattr(msg, "usage_metadata", None) if msg else None
                if um:
                    input_tokens = int(um.get("input_tokens", 0) or 0)
                    output_tokens = int(um.get("output_tokens", 0) or 0)
                    if input_tokens or output_tokens:
                        token_source = "usage_metadata"
        except Exception as e:
            logger.debug(f"[ACPLLMCallback] token extract failed: {e}")

        response_preview = ""
        try:
            gens = getattr(response, "generations", None) or []
            if gens and gens[0]:
                gen = gens[0][0]
                text = getattr(gen, "text", "") or getattr(getattr(gen, "message", None), "content", "")
                response_preview = str(text)[:1000]
        except Exception:
            pass

        model = start["model"] or "unknown"

        # Fallback: if API didn't return usage (streaming / error / provider quirk),
        # compute locally so the span is still usable for cost + analytics.
        if not input_tokens and not output_tokens:
            input_tokens = _count_tokens_local(start["prompt"], model)
            output_tokens = _count_tokens_local(response_preview, model)
            token_source = "local_estimate"
            logger.info(
                f"[ACPLLMCallback] no API usage returned; local token estimate: "
                f"in={input_tokens} out={output_tokens} model={model}"
            )

        cost_usd = _estimate_cost_usd(model, input_tokens, output_tokens)
        node_name = start.get("node_name") or ""
        # Span name = LangGraph node if known (so Governance Map sub-agent
        # filter catches it); fall back to the model short-name.
        span_name = node_name or (model.split("/")[-1] if "/" in model else model)

        span = {
            "span_id": f"llm_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}",
            "trace_id": "",
            "parent_id": None,
            "agent_id": self._agent_id(),
            "agent_name": node_name or self.agent_name,
            "session_id": "",
            "bu": self.bu,
            "process_name": self.process_name,
            "name": span_name[:64],
            "span_type": "llm_call",
            "llm_model": model,
            "llm_prompt": start["prompt"],
            "llm_response": response_preview,
            "prompt_tokens": input_tokens,
            "completion_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_data": {},
            "output_data": {"preview": response_preview},
            "status": "completed",
            "error": None,
            "cost_usd": cost_usd,
            "duration_ms": duration_ms,
            "metadata": {"token_source": token_source},
        }

        if not self.dashboard_url:
            return

        try:
            import httpx
            with httpx.Client(timeout=3, headers={"X-API-Key": self.api_key}) as client:
                client.post(f"{self.dashboard_url}/api/traces/batch", json=[span])
        except Exception as e:
            logger.debug(f"[ACPLLMCallback] flush failed: {e}")

    def on_llm_error(self, error: BaseException, *, run_id: Any = None, **kwargs: Any) -> None:
        self._starts.pop(run_id, None)
