"""Detect installed LLM provider SDKs and patch everything available.

Typical usage is implicit — govern() calls this automatically. But it can
also be invoked directly:

    from acp.observability.providers import auto_instrument
    auto_instrument.instrument()

Per-provider opt-out via env:
    ACP_DISABLE_OPENAI_PATCH=1
    ACP_DISABLE_ANTHROPIC_PATCH=1
    ACP_DISABLE_BEDROCK_PATCH=1
    ACP_DISABLE_DATABRICKS_PATCH=1
    ACP_DISABLE_MCP_PATCH=1
    ACP_DISABLE_A2A_PATCH=1
    ACP_DISABLE_OPENAI_AGENTS_PATCH=1
    ACP_DISABLE_MLFLOW_PATCH=1
    ACP_DISABLE_AUTO_INSTRUMENT=1   (master switch)
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger("acp.auto_instrument")


def _enabled(env_var: str) -> bool:
    return os.environ.get(env_var, "").strip().lower() not in ("1", "true", "yes")


def instrument(guard: object | None = None) -> dict[str, bool]:
    """Patch every provider SDK we detect. Returns a map of provider → patched.

    Pass `guard` to enable audit event emission from MLflow trace bridge
    and any other adapter that needs a guard reference (Gap 2 coverage).
    """
    if not _enabled("ACP_DISABLE_AUTO_INSTRUMENT"):
        logger.info("[auto_instrument] disabled via ACP_DISABLE_AUTO_INSTRUMENT")
        return {}

    results: dict[str, bool] = {}

    if _enabled("ACP_DISABLE_OPENAI_PATCH"):
        try:
            from acp.observability.providers import openai_patcher
            results["openai"] = openai_patcher.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] openai_patcher failed: {e}")
            results["openai"] = False

    if _enabled("ACP_DISABLE_ANTHROPIC_PATCH"):
        try:
            from acp.observability.providers import anthropic_patcher
            results["anthropic"] = anthropic_patcher.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] anthropic_patcher failed: {e}")
            results["anthropic"] = False

    if _enabled("ACP_DISABLE_BEDROCK_PATCH"):
        try:
            from acp.observability.providers import boto3_patcher
            results["bedrock"] = boto3_patcher.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] boto3_patcher failed: {e}")
            results["bedrock"] = False

    if _enabled("ACP_DISABLE_DATABRICKS_PATCH"):
        try:
            from acp.observability.providers import databricks_patcher
            results["databricks"] = databricks_patcher.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] databricks_patcher failed: {e}")
            results["databricks"] = False

    if _enabled("ACP_DISABLE_MCP_PATCH"):
        try:
            from acp.observability.providers import mcp_wrapper
            results["mcp"] = mcp_wrapper.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] mcp_wrapper failed: {e}")
            results["mcp"] = False

    if _enabled("ACP_DISABLE_A2A_PATCH"):
        try:
            from acp.observability.providers import a2a_wrapper
            results["a2a"] = a2a_wrapper.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] a2a_wrapper failed: {e}")
            results["a2a"] = False

    if _enabled("ACP_DISABLE_OPENAI_AGENTS_PATCH"):
        try:
            from acp.observability.providers import openai_agents_wrapper
            results["openai_agents"] = openai_agents_wrapper.patch()
        except Exception as e:
            logger.warning(f"[auto_instrument] openai_agents_wrapper failed: {e}")
            results["openai_agents"] = False

    if _enabled("ACP_DISABLE_MLFLOW_PATCH"):
        try:
            from acp.observability.providers import mlflow_trace_bridge
            results["mlflow"] = mlflow_trace_bridge.patch(guard=guard)
        except Exception as e:
            logger.warning(f"[auto_instrument] mlflow_trace_bridge failed: {e}")
            results["mlflow"] = False

    patched = [k for k, v in results.items() if v]
    if patched:
        logger.info(f"[auto_instrument] LLM telemetry patched for: {', '.join(patched)}")
    else:
        logger.debug("[auto_instrument] no LLM provider SDKs detected to patch")
    return results
