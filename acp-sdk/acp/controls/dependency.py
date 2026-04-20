"""Q16: Dependency Management — Circuit breakers, fallbacks, cascade detection."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from ..config import DependencyConfig

logger = logging.getLogger("acp.dependency")


class CircuitState(str, Enum):
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Failing, block calls
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class DependencyStatus:
    """Status of a single dependency."""

    name: str
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    success_count: int = 0
    last_failure_at: float | None = None
    last_success_at: float | None = None
    opened_at: float | None = None


class DependencyManager:
    """Manages upstream dependencies with circuit breakers and fallbacks.

    Usage:
        manager = DependencyManager(config)
        manager.register("sap_api", fallback=lambda: {"status": "cached"})

        result = manager.call("sap_api", lambda: sap.query("PR-1234"))
    """

    def __init__(self, config: DependencyConfig):
        self.config = config
        self._deps: dict[str, DependencyStatus] = {}
        self._fallbacks: dict[str, Callable[..., Any]] = {}

    def register(
        self, name: str, fallback: Callable[..., Any] | None = None
    ) -> None:
        """Register a dependency."""
        self._deps[name] = DependencyStatus(name=name)
        if fallback:
            self._fallbacks[name] = fallback

    def call(
        self,
        name: str,
        fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Call a dependency with circuit breaker protection.

        If circuit is open, uses fallback. If half-open, tries one call.
        """
        dep = self._deps.get(name)
        if not dep:
            return fn(*args, **kwargs)

        if dep.state == CircuitState.OPEN:
            if self._should_attempt_reset(dep):
                dep.state = CircuitState.HALF_OPEN
            else:
                return self._use_fallback(name, dep)

        try:
            result = fn(*args, **kwargs)
            self._record_success(dep)
            return result
        except Exception as e:
            self._record_failure(dep, str(e))
            if dep.state == CircuitState.OPEN:
                return self._use_fallback(name, dep)
            raise

    def _record_success(self, dep: DependencyStatus) -> None:
        dep.success_count += 1
        dep.last_success_at = time.time()
        if dep.state == CircuitState.HALF_OPEN:
            dep.state = CircuitState.CLOSED
            dep.failure_count = 0
            logger.info(
                f"[Q16] Circuit CLOSED for '{dep.name}'",
                extra={"event": "control_action", "acp_control_q": "Q16",
                       "acp_dependency": dep.name, "acp_circuit_state": "closed"},
            )

    def _record_failure(self, dep: DependencyStatus, error: str) -> None:
        dep.failure_count += 1
        dep.last_failure_at = time.time()

        if dep.failure_count >= self.config.circuit_breaker_threshold:
            dep.state = CircuitState.OPEN
            dep.opened_at = time.time()
            logger.warning(
                f"[Q16] Circuit OPENED for '{dep.name}' after {dep.failure_count} failures",
                extra={"event": "control_fired", "acp_control_q": "Q16",
                       "acp_dependency": dep.name, "acp_circuit_state": "open",
                       "acp_failure_count": dep.failure_count},
            )

    def _should_attempt_reset(self, dep: DependencyStatus) -> bool:
        if dep.opened_at is None:
            return True
        elapsed = time.time() - dep.opened_at
        return elapsed >= self.config.circuit_breaker_timeout_sec

    def _use_fallback(self, name: str, dep: DependencyStatus) -> Any:
        fallback = self._fallbacks.get(name)
        if fallback:
            logger.info(
                f"[Q16] Using fallback for '{name}' (circuit: {dep.state.value})",
                extra={"event": "control_action", "acp_control_q": "Q16",
                       "acp_dependency": name, "acp_circuit_state": dep.state.value,
                       "acp_using_fallback": True},
            )
            return fallback()
        raise DependencyUnavailable(f"Dependency '{name}' unavailable, no fallback configured")

    def get_status(self) -> dict[str, dict[str, Any]]:
        """Get status of all dependencies."""
        return {
            name: {
                "state": dep.state.value,
                "failures": dep.failure_count,
                "successes": dep.success_count,
            }
            for name, dep in self._deps.items()
        }


class DependencyUnavailable(Exception):
    """Raised when a dependency is unavailable and no fallback exists."""
