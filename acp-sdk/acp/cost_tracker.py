"""Context-local LLM cost accumulator for ACP governance.

Usage:
    # In your LLM service (after each call):
    from acp.cost_tracker import cost_tracker
    cost_tracker.add(tokens=1500, cost_usd=0.0045)

    # In auto_wrap (after each node call):
    tokens, cost = cost_tracker.flush()
    guard.post_tool_call(..., tokens_used=tokens, cost_usd=cost)

v0.4.2 (2026-04-28): switched from ``threading.local`` to
``contextvars.ContextVar``. The old implementation silently lost cost
data when sync work ran inside ``loop.run_in_executor`` (the default
auto_wrap path for many LangGraph / AsyncIO agents): the executor
thread saw a fresh empty ledger, recorded its work there, then threw
it away when the thread returned. With contextvars, each asyncio Task
AND each thread inherits the parent context (copy-on-write), so cost
flows through async-to-sync hand-offs correctly. ``contextvars`` is a
strict generalisation of ``threading.local`` for sync threads — no
regression for existing sync callers.
"""

from __future__ import annotations

from contextvars import ContextVar

# Per-token costs (USD) for common models — input / output
MODEL_PRICING: dict[str, tuple[float, float]] = {
    # Azure OpenAI
    "gpt-4o": (0.0000025, 0.000010),
    "gpt-4o-mini": (0.00000015, 0.0000006),
    "gpt-4-turbo": (0.00001, 0.00003),
    "gpt-4": (0.00003, 0.00006),
    "gpt-4-32k": (0.00006, 0.00012),
    "gpt-35-turbo": (0.0000005, 0.0000015),
    "gpt-3.5-turbo": (0.0000005, 0.0000015),
    # Anthropic
    "claude-3-opus": (0.000015, 0.000075),
    "claude-3-sonnet": (0.000003, 0.000015),
    "claude-3-haiku": (0.00000025, 0.00000125),
    "claude-3.5-sonnet": (0.000003, 0.000015),
    "claude-3.5-haiku": (0.0000008, 0.000004),
}


def estimate_cost(
    prompt_tokens: int,
    completion_tokens: int,
    model: str = "",
) -> float:
    """Estimate cost in USD from token counts and model name."""
    model_key = model.lower().replace("-preview", "").replace("-2024", "").replace("-2025", "")
    # Try exact match, then prefix match
    pricing = MODEL_PRICING.get(model_key)
    if not pricing:
        # Try longest prefix match first (e.g., "gpt-4o-mini" before "gpt-4o" before "gpt-4")
        matches = [(key, val) for key, val in MODEL_PRICING.items() if key in model_key]
        if matches:
            pricing = max(matches, key=lambda x: len(x[0]))[1]
    if not pricing:
        # Fallback: assume gpt-4o pricing
        pricing = MODEL_PRICING["gpt-4o"]
    input_cost, output_cost = pricing
    return (prompt_tokens * input_cost) + (completion_tokens * output_cost)


# Module-level ContextVars. Default 0 means a fresh context (new thread,
# new asyncio Task) starts at zero — same first-touch semantics the old
# threading.local _ensure() provided.
_TOKENS_CTX: ContextVar[int] = ContextVar("acp_cost_tokens", default=0)
_COST_CTX: ContextVar[float] = ContextVar("acp_cost_usd", default=0.0)


class _CostTracker:
    """Context-local accumulator for LLM token usage and costs.

    Call ``add()`` after each LLM call. Call ``flush()`` to retrieve and
    reset. Backed by ``contextvars.ContextVar`` so values are isolated
    per asyncio Task AND per OS thread; child contexts (including
    ``loop.run_in_executor`` worker threads) inherit the parent's
    accumulator (copy-on-write).
    """

    def add(self, tokens: int = 0, cost_usd: float = 0.0) -> None:
        """Accumulate tokens and cost from an LLM call."""
        _TOKENS_CTX.set(_TOKENS_CTX.get() + tokens)
        _COST_CTX.set(_COST_CTX.get() + cost_usd)

    def add_from_usage(
        self,
        usage: dict[str, int],
        model: str = "",
    ) -> None:
        """Accumulate from an LLM usage dict (prompt_tokens, completion_tokens, total_tokens)."""
        prompt = usage.get("prompt_tokens", 0)
        completion = usage.get("completion_tokens", 0)
        total = usage.get("total_tokens", 0) or (prompt + completion)
        cost = estimate_cost(prompt, completion, model)
        self.add(tokens=total, cost_usd=cost)

    def flush(self) -> tuple[int, float]:
        """Return accumulated (tokens, cost_usd) and reset to zero in the
        current context."""
        tokens = _TOKENS_CTX.get()
        cost = _COST_CTX.get()
        _TOKENS_CTX.set(0)
        _COST_CTX.set(0.0)
        return tokens, cost

    def peek(self) -> tuple[int, float]:
        """Read current values without resetting."""
        return _TOKENS_CTX.get(), _COST_CTX.get()


# Singleton — import and use directly
cost_tracker = _CostTracker()
