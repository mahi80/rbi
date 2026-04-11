"""Thread-local LLM cost accumulator for ACP governance.

Usage:
    # In your LLM service (after each call):
    from acp.cost_tracker import cost_tracker
    cost_tracker.add(tokens=1500, cost_usd=0.0045)

    # In auto_wrap (after each node call):
    tokens, cost = cost_tracker.flush()
    guard.post_tool_call(..., tokens_used=tokens, cost_usd=cost)
"""

from __future__ import annotations

import threading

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


class _CostTracker:
    """Thread-local accumulator for LLM token usage and costs.

    Call add() after each LLM call. Call flush() to retrieve and reset.
    """

    def __init__(self) -> None:
        self._local = threading.local()

    def _ensure(self) -> None:
        if not hasattr(self._local, "tokens"):
            self._local.tokens = 0
            self._local.cost = 0.0

    def add(self, tokens: int = 0, cost_usd: float = 0.0) -> None:
        """Accumulate tokens and cost from an LLM call."""
        self._ensure()
        self._local.tokens += tokens
        self._local.cost += cost_usd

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
        """Return accumulated (tokens, cost_usd) and reset to zero."""
        self._ensure()
        tokens = self._local.tokens
        cost = self._local.cost
        self._local.tokens = 0
        self._local.cost = 0.0
        return tokens, cost

    def peek(self) -> tuple[int, float]:
        """Read current values without resetting."""
        self._ensure()
        return self._local.tokens, self._local.cost


# Singleton — import and use directly
cost_tracker = _CostTracker()
