"""Q3: Versioning — Prompt registry, semantic versioning, shadow deploy, rollback.

ABG Risk: Silent prompt drifts affecting dispatch planning across 23 plants.
A bad version deployed Friday could misalign supply-demand for a week.
Rollback must be < 15 minutes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.versioning")


@dataclass
class PromptVersion:
    """A versioned prompt configuration."""

    version: str  # semantic: v1.2.3
    prompt_text: str
    hash: str = ""
    created_at: float = field(default_factory=time.time)
    created_by: str = ""
    approved_by: str = ""
    is_active: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.hash:
            self.hash = hashlib.sha256(self.prompt_text.encode()).hexdigest()[:12]


@dataclass
class ShadowResult:
    """Result of a shadow deployment comparison."""

    baseline_version: str
    candidate_version: str
    baseline_output: Any = None
    candidate_output: Any = None
    match: bool = False
    quality_delta: float = 0.0


class PromptRegistry:
    """Manages versioned prompts with approval workflow and rollback.

    Usage:
        registry = PromptRegistry()
        registry.register("v1.0.0", "You are a procurement agent...")
        registry.activate("v1.0.0", approved_by="CDO")

        current = registry.get_active()
        registry.register("v1.1.0", "Updated procurement prompt...")

        # Shadow deploy: run both, compare
        shadow = registry.shadow_compare("v1.0.0", "v1.1.0", input_data)

        # Rollback if needed
        registry.rollback("v1.0.0")
    """

    def __init__(self):
        self._versions: dict[str, PromptVersion] = {}
        self._active_version: str | None = None
        self._history: list[dict[str, Any]] = []

    def register(
        self,
        version: str,
        prompt_text: str,
        created_by: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> PromptVersion:
        """Register a new prompt version."""
        pv = PromptVersion(
            version=version,
            prompt_text=prompt_text,
            created_by=created_by,
            metadata=metadata or {},
        )
        self._versions[version] = pv
        self._log("register", version)
        logger.info(
            f"[Q3] Registered prompt {version} (hash: {pv.hash})",
            extra={"event": "control_action", "acp_control_q": "Q3",
                   "acp_action": "register", "acp_version": version,
                   "acp_hash": pv.hash},
        )
        return pv

    def activate(self, version: str, approved_by: str = "") -> None:
        """Activate a prompt version for production use."""
        if version not in self._versions:
            raise ValueError(f"Version {version} not found")

        if self._active_version:
            self._versions[self._active_version].is_active = False

        pv = self._versions[version]
        pv.is_active = True
        pv.approved_by = approved_by
        self._active_version = version
        self._log("activate", version, approved_by=approved_by)
        logger.info(
            f"[Q3] Activated prompt {version} (approved by: {approved_by})",
            extra={"event": "control_action", "acp_control_q": "Q3",
                   "acp_action": "activate", "acp_version": version,
                   "acp_approved_by": approved_by or None},
        )

    def get_active(self) -> PromptVersion | None:
        """Get the currently active prompt version."""
        if self._active_version:
            return self._versions.get(self._active_version)
        return None

    def get_version(self, version: str) -> PromptVersion | None:
        """Get a specific prompt version."""
        return self._versions.get(version)

    def rollback(self, target_version: str) -> None:
        """Roll back to a previous version."""
        if target_version not in self._versions:
            raise ValueError(f"Version {target_version} not found")
        previous = self._active_version
        self.activate(target_version, approved_by="ROLLBACK")
        self._log("rollback", target_version, previous_version=previous)
        logger.warning(
            f"[Q3] ROLLBACK: {previous} → {target_version}",
            extra={"event": "control_fired", "acp_control_q": "Q3",
                   "acp_action": "rollback", "acp_from_version": previous,
                   "acp_to_version": target_version},
        )

    def shadow_compare(
        self,
        baseline_version: str,
        candidate_version: str,
        run_fn: Any = None,
        input_data: Any = None,
    ) -> ShadowResult:
        """Run shadow deployment: both versions execute, compare results."""
        result = ShadowResult(
            baseline_version=baseline_version,
            candidate_version=candidate_version,
        )

        if run_fn and input_data is not None:
            baseline_pv = self._versions.get(baseline_version)
            candidate_pv = self._versions.get(candidate_version)
            if baseline_pv and candidate_pv:
                result.baseline_output = run_fn(baseline_pv.prompt_text, input_data)
                result.candidate_output = run_fn(candidate_pv.prompt_text, input_data)
                result.match = result.baseline_output == result.candidate_output

        self._log("shadow_compare", f"{baseline_version} vs {candidate_version}")
        return result

    def list_versions(self) -> list[dict[str, Any]]:
        """List all registered versions."""
        return [
            {
                "version": pv.version,
                "hash": pv.hash,
                "is_active": pv.is_active,
                "created_at": pv.created_at,
                "created_by": pv.created_by,
                "approved_by": pv.approved_by,
            }
            for pv in self._versions.values()
        ]

    def get_history(self) -> list[dict[str, Any]]:
        """Get the full version history log."""
        return list(self._history)

    def _log(self, action: str, version: str, **kwargs: Any) -> None:
        self._history.append({
            "action": action,
            "version": version,
            "timestamp": time.time(),
            **kwargs,
        })
