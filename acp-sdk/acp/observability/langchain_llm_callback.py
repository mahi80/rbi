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

# Rough public pricing per 1M tokens (input, output). Good enough for demo-level cost tracking.
_PRICE_PER_MTOK = {
    "claude-opus-4": (15.0, 75.0),
    "claude-sonnet-4": (3.0, 15.0),
    "claude-haiku-4": (0.8, 4.0),
    "claude-3-5-sonnet": (3.0, 15.0),
    "claude-3-5-haiku": (0.8, 4.0),
    "claude-3-opus": (15.0, 75.0),
    "gpt-4o": (2.5, 10.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4-turbo": (10.0, 30.0),
}


def _estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    m = (model or "").lower()
    for key, (in_p, out_p) in _PRICE_PER_MTOK.items():
        if key in m:
            return round((input_tokens * in_p + output_tokens * out_p) / 1_000_000, 6)
    return round((input_tokens * 3.0 + output_tokens * 15.0) / 1_000_000, 6)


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

    def _record_start(self, run_id: Any, model: str, prompt_preview: str) -> None:
        self._starts[run_id] = {"t0": time.time(), "model": model or "unknown", "prompt": prompt_preview[:1000]}

    def on_llm_start(self, serialized: dict, prompts: list, *, run_id: Any = None, **kwargs: Any) -> None:
        model = (serialized or {}).get("kwargs", {}).get("model") or (serialized or {}).get("name", "")
        self._record_start(run_id, model, prompts[0] if prompts else "")

    def on_chat_model_start(self, serialized: dict, messages: list, *, run_id: Any = None, **kwargs: Any) -> None:
        # bind_tools routes through this hook instead of on_llm_start.
        model = (serialized or {}).get("kwargs", {}).get("model") or (serialized or {}).get("name", "")
        prompt_preview = ""
        try:
            if messages and messages[0]:
                prompt_preview = "\n".join(str(getattr(m, "content", m))[:200] for m in messages[0][-3:])
        except Exception:
            prompt_preview = ""
        self._record_start(run_id, model, prompt_preview)

    def on_llm_end(self, response: Any, *, run_id: Any = None, **kwargs: Any) -> None:
        start = self._starts.pop(run_id, None)
        if not start:
            return
        duration_ms = int((time.time() - start["t0"]) * 1000)

        input_tokens = output_tokens = 0
        try:
            llm_output = getattr(response, "llm_output", None) or {}
            usage = llm_output.get("usage") or llm_output.get("token_usage") or {}
            input_tokens = int(usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0)
            output_tokens = int(usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0)
            if (not input_tokens and not output_tokens) and getattr(response, "generations", None):
                gen = response.generations[0][0] if response.generations[0] else None
                msg = getattr(gen, "message", None) if gen else None
                um = getattr(msg, "usage_metadata", None) if msg else None
                if um:
                    input_tokens = int(um.get("input_tokens", 0) or 0)
                    output_tokens = int(um.get("output_tokens", 0) or 0)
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
        cost_usd = _estimate_cost_usd(model, input_tokens, output_tokens)

        span = {
            "span_id": f"llm_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}",
            "trace_id": "",
            "parent_id": None,
            "agent_id": self._agent_id(),
            "agent_name": self.agent_name,
            "session_id": "",
            "bu": self.bu,
            "process_name": self.process_name,
            "name": (model.split("/")[-1] if "/" in model else model)[:64],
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
            "metadata": {},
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
