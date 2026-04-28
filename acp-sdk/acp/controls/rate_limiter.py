"""Q33 Semantic Rate Limiter — Per-tool and per-agent rate limiting.

Prevents DoS against internal systems. Detects burst patterns.
Applies backpressure instead of hard blocking.

Usage:
    from acp.controls.rate_limiter import SemanticRateLimiter
    limiter = SemanticRateLimiter(global_limit=100, window_seconds=60)
    result = limiter.check("research_agent", "search_api")
    if not result.allowed:
        print(f"Rate limited. Retry after {result.retry_after_ms}ms")
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field

logger = logging.getLogger("acp.rate_limiter")


@dataclass
class RateLimitResult:
    """Result of a rate limit check."""

    allowed: bool = True
    current_rate: int = 0
    limit: int = 0
    window_seconds: int = 60
    retry_after_ms: int = 0
    is_burst: bool = False
    agent_name: str = ""
    tool_name: str = ""


@dataclass
class RateLimitConfig:
    """Configuration for a specific rate limit rule."""

    limit: int = 100
    window_seconds: int = 60
    burst_threshold: float = 3.0  # Burst if rate > threshold * average


class SemanticRateLimiter:
    """Per-tool and per-agent sliding window rate limiter.

    Features:
        - Global rate limiting across all agents
        - Per-agent rate limits
        - Per-tool rate limits (e.g., "search_api" max 50/min)
        - Burst detection: alerts when rate spikes above N * average
        - Backpressure: returns retry_after_ms instead of hard blocking
    """

    def __init__(
        self,
        global_limit: int = 100,
        window_seconds: int = 60,
        per_tool_limits: dict[str, int] | None = None,
        per_agent_limits: dict[str, int] | None = None,
        burst_threshold: float = 3.0,
    ):
        self.global_limit = global_limit
        self.window_seconds = window_seconds
        self.per_tool_limits = per_tool_limits or {}
        self.per_agent_limits = per_agent_limits or {}
        self.burst_threshold = burst_threshold

        # Sliding window counters: key -> list of timestamps
        self._global_window: list[float] = []
        self._agent_windows: dict[str, list[float]] = defaultdict(list)
        self._tool_windows: dict[str, list[float]] = defaultdict(list)
        self._agent_tool_windows: dict[str, list[float]] = defaultdict(list)

        # Historical averages for burst detection
        self._agent_hourly_counts: dict[str, list[int]] = defaultdict(list)

    def check(self, agent_name: str, tool_name: str) -> RateLimitResult:
        """Check if a request is within rate limits.

        Args:
            agent_name: The agent making the request.
            tool_name: The MCP tool being called.

        Returns:
            RateLimitResult with allowed status and backpressure info.
        """
        now = time.time()
        cutoff = now - self.window_seconds

        # Clean stale entries from all windows
        self._global_window = [t for t in self._global_window if t > cutoff]
        self._agent_windows[agent_name] = [t for t in self._agent_windows[agent_name] if t > cutoff]
        self._tool_windows[tool_name] = [t for t in self._tool_windows[tool_name] if t > cutoff]
        key = f"{agent_name}:{tool_name}"
        self._agent_tool_windows[key] = [t for t in self._agent_tool_windows[key] if t > cutoff]

        # 1. Global limit check
        if len(self._global_window) >= self.global_limit:
            retry_ms = self._calc_retry_ms(self._global_window, self.global_limit)
            # v0.4.3: structured emit so the dashboard auto_instrument
            # layer can promote rate-limit hits to incidents (Q33's
            # signal_pattern in _meta.py declares ``emit_warn``).
            logger.warning(
                f"[Q33] RATE_LIMITED: global limit hit ({len(self._global_window)}/{self.global_limit})",
                extra={"event": "control_fired", "acp_control_q": "Q33",
                       "acp_limit_kind": "global",
                       "acp_current_rate": len(self._global_window),
                       "acp_limit": self.global_limit,
                       "acp_retry_after_ms": retry_ms},
            )
            return RateLimitResult(
                allowed=False, current_rate=len(self._global_window),
                limit=self.global_limit, window_seconds=self.window_seconds,
                retry_after_ms=retry_ms, agent_name=agent_name, tool_name=tool_name,
            )

        # 2. Per-agent limit check
        agent_limit = self.per_agent_limits.get(agent_name, self.global_limit)
        agent_count = len(self._agent_windows[agent_name])
        if agent_count >= agent_limit:
            retry_ms = self._calc_retry_ms(self._agent_windows[agent_name], agent_limit)
            logger.warning(
                f"[Q33] RATE_LIMITED: agent={agent_name} ({agent_count}/{agent_limit})",
                extra={"event": "control_fired", "acp_control_q": "Q33",
                       "acp_limit_kind": "agent", "acp_agent": agent_name,
                       "acp_current_rate": agent_count, "acp_limit": agent_limit,
                       "acp_retry_after_ms": retry_ms},
            )
            return RateLimitResult(
                allowed=False, current_rate=agent_count, limit=agent_limit,
                window_seconds=self.window_seconds, retry_after_ms=retry_ms,
                agent_name=agent_name, tool_name=tool_name,
            )

        # 3. Per-tool limit check
        tool_limit = self.per_tool_limits.get(tool_name, self.global_limit)
        tool_count = len(self._tool_windows[tool_name])
        if tool_count >= tool_limit:
            retry_ms = self._calc_retry_ms(self._tool_windows[tool_name], tool_limit)
            logger.warning(
                f"[Q33] RATE_LIMITED: tool={tool_name} ({tool_count}/{tool_limit})",
                extra={"event": "control_fired", "acp_control_q": "Q33",
                       "acp_limit_kind": "tool", "acp_tool": tool_name,
                       "acp_current_rate": tool_count, "acp_limit": tool_limit,
                       "acp_retry_after_ms": retry_ms},
            )
            return RateLimitResult(
                allowed=False, current_rate=tool_count, limit=tool_limit,
                window_seconds=self.window_seconds, retry_after_ms=retry_ms,
                agent_name=agent_name, tool_name=tool_name,
            )

        # 4. Burst detection
        is_burst = self._detect_burst(agent_name, agent_count)

        # Record the request in all windows
        self._global_window.append(now)
        self._agent_windows[agent_name].append(now)
        self._tool_windows[tool_name].append(now)
        self._agent_tool_windows[key].append(now)

        if is_burst:
            logger.warning(
                f"[Q33] BURST_DETECTED: agent={agent_name} tool={tool_name} "
                f"rate={agent_count + 1} exceeds {self.burst_threshold}x average",
                extra={"event": "control_fired", "acp_control_q": "Q33",
                       "acp_limit_kind": "burst", "acp_agent": agent_name,
                       "acp_tool": tool_name, "acp_rate": agent_count + 1,
                       "acp_burst_threshold": self.burst_threshold},
            )

        return RateLimitResult(
            allowed=True, current_rate=agent_count + 1, limit=agent_limit,
            window_seconds=self.window_seconds, is_burst=is_burst,
            agent_name=agent_name, tool_name=tool_name,
        )

    def _calc_retry_ms(self, window: list[float], limit: int) -> int:
        """Calculate backpressure retry-after in milliseconds."""
        if not window:
            return 0
        oldest = min(window)
        wait_seconds = (oldest + self.window_seconds) - time.time()
        return max(100, int(wait_seconds * 1000))

    def _detect_burst(self, agent_name: str, current_count: int) -> bool:
        """Detect burst patterns by comparing current rate to historical average."""
        history = self._agent_hourly_counts.get(agent_name, [])
        if len(history) < 3:
            # Not enough history — record and skip
            self._agent_hourly_counts[agent_name].append(current_count)
            if len(self._agent_hourly_counts[agent_name]) > 60:
                self._agent_hourly_counts[agent_name] = self._agent_hourly_counts[agent_name][-60:]
            return False

        avg = sum(history) / len(history)
        if avg > 0 and current_count > avg * self.burst_threshold:
            return True

        self._agent_hourly_counts[agent_name].append(current_count)
        if len(self._agent_hourly_counts[agent_name]) > 60:
            self._agent_hourly_counts[agent_name] = self._agent_hourly_counts[agent_name][-60:]
        return False

    def get_stats(self, agent_name: str = "") -> dict:
        """Get current rate limiting statistics."""
        now = time.time()
        cutoff = now - self.window_seconds
        stats = {
            "global_rate": len([t for t in self._global_window if t > cutoff]),
            "global_limit": self.global_limit,
            "window_seconds": self.window_seconds,
        }
        if agent_name:
            window = self._agent_windows.get(agent_name, [])
            stats["agent_rate"] = len([t for t in window if t > cutoff])
            stats["agent_limit"] = self.per_agent_limits.get(agent_name, self.global_limit)
        return stats

    def reset(self, agent_name: str = "") -> None:
        """Reset rate limit counters (for testing or circuit breaker reset)."""
        if agent_name:
            self._agent_windows[agent_name] = []
        else:
            self._global_window = []
            self._agent_windows.clear()
            self._tool_windows.clear()
            self._agent_tool_windows.clear()
