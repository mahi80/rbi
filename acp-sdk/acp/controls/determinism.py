"""Q9: Determinism — Decision matrix for rules vs LLM flexibility.

ABG Risk: Kiln safety decisions require 100% deterministic responses.
Commercial document summaries benefit from LLM flexibility.
Mixing these without governance creates unpredictable behaviour.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import DeterminismConfig, DeterminismMode

logger = logging.getLogger("acp.determinism")


class DeterminismGuard:
    """Enforces determinism levels based on task type.

    Decision matrix:
        SAFETY / COMPLIANCE → rules engine (0% LLM freedom)
        FINANCIAL TRANSACTIONS → structured output with schema validation
        ANALYTICS / INSIGHTS → LLM with grounding + citations
        CONTENT / SUMMARISATION → full LLM flexibility

    Usage:
        guard = DeterminismGuard(config)
        guard.validate_output(output_dict, schema)
    """

    def __init__(self, config: DeterminismConfig):
        self.config = config
        self._schema: dict[str, Any] | None = None
        if config.schema_path:
            self._load_schema(config.schema_path)

    def get_temperature(self) -> float:
        """Get the configured temperature for LLM calls."""
        return self.config.temperature

    def get_mode(self) -> DeterminismMode:
        """Get the determinism mode."""
        return self.config.mode

    def validate_output(
        self, output: dict[str, Any], schema: dict[str, Any] | None = None
    ) -> list[str]:
        """Validate output against JSON schema if enforcement is enabled.

        Returns list of validation errors (empty = valid).
        """
        if not self.config.enforce_json_schema:
            return []

        target_schema = schema or self._schema
        if not target_schema:
            return []

        errors = []
        required = target_schema.get("required", [])
        properties = target_schema.get("properties", {})

        for field_name in required:
            if field_name not in output:
                errors.append(f"Missing required field: {field_name}")

        for field_name, field_schema in properties.items():
            if field_name in output:
                expected_type = field_schema.get("type")
                value = output[field_name]
                if expected_type and not self._check_type(value, expected_type):
                    errors.append(
                        f"Field '{field_name}': expected {expected_type}, "
                        f"got {type(value).__name__}"
                    )

        if errors:
            logger.warning(
                f"[Q9] Schema validation failed: {errors}",
                extra={"event": "control_fired", "acp_control_q": "Q9",
                       "acp_errors_count": len(errors),
                       "acp_mode": self.config.mode.value if hasattr(self.config.mode, "value") else str(self.config.mode)},
            )
            if self.config.mode == DeterminismMode.RULES:
                raise DeterminismViolation(
                    f"Structured output validation failed in RULES mode: {errors}"
                )

        return errors

    def should_use_rules_engine(self, task_category: str) -> bool:
        """Check if a task should use deterministic rules engine."""
        rules_categories = {"safety", "compliance", "regulatory", "cpcb", "bis"}
        return task_category.lower() in rules_categories or self.config.mode == DeterminismMode.RULES

    def _check_type(self, value: Any, expected: str) -> bool:
        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "array": list,
            "object": dict,
        }
        expected_type = type_map.get(expected)
        if expected_type is None:
            return True
        return isinstance(value, expected_type)

    def _load_schema(self, path: str) -> None:
        try:
            from pathlib import Path
            self._schema = json.loads(Path(path).read_text())
        except Exception as e:
            logger.warning(
                f"[Q9] Failed to load schema from {path}: {e}",
                extra={"event": "control_unavailable", "acp_control_q": "Q9",
                       "acp_schema_path": path, "acp_error": str(e)[:200]},
            )


class DeterminismViolation(Exception):
    """Raised when output violates determinism constraints."""
