"""Instrument Databricks Foundation Model Serving / Mosaic AI.

Patches `databricks.sdk.WorkspaceClient.serving_endpoints.query()` so every
call to a Databricks serving endpoint (Llama, Claude, Mixtral, DBRX, custom
fine-tunes — anything served via Mosaic) emits an llm_call span.

Also patches `mlflow.deployments.get_deploy_client(...).predict()` which is
the secondary surface used by Databricks agent frameworks.
"""
from __future__ import annotations

import functools
import logging
import time
from typing import Any

from acp.observability._emitter import (
    build_llm_span,
    count_tokens_local,
    emit_llm_span,
)

logger = logging.getLogger("acp.databricks_patcher")

_PROVIDER = "databricks"


def _messages_preview(messages: Any) -> str:
    if not messages:
        return ""
    try:
        parts: list[str] = []
        for m in list(messages)[-3:]:
            if isinstance(m, dict):
                parts.append(f"{m.get('role','user')}: {str(m.get('content',''))[:200]}")
            else:
                parts.append(str(getattr(m, "content", m))[:200])
        return "\n".join(parts)[:1000]
    except Exception:
        return ""


def _extract_usage(response: Any) -> tuple[int, int, str]:
    try:
        # SDK returns ChatResponse / QueryResponse with usage attribute.
        usage = getattr(response, "usage", None)
        if usage is not None:
            in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
            out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass
    try:
        if isinstance(response, dict):
            usage = response.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or 0)
            if in_tok or out_tok:
                return in_tok, out_tok, "response.usage"
    except Exception:
        pass
    return 0, 0, "none"


def _extract_response_preview(response: Any) -> str:
    try:
        choices = getattr(response, "choices", None)
        if choices is None and isinstance(response, dict):
            choices = response.get("choices")
        if choices:
            first = choices[0]
            msg = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
            if msg is not None:
                content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
                return str(content or "")[:1000]
            text = first.get("text") if isinstance(first, dict) else getattr(first, "text", "")
            if text:
                return str(text)[:1000]
    except Exception:
        pass
    return ""


def _emit(endpoint_name: str, messages: Any, response: Any, duration_ms: int, error: str | None = None) -> None:
    # For Databricks, the "model" is the serving-endpoint name (may wrap
    # llama-3.3-70b, dbrx-instruct, custom fine-tune, etc.).
    prompt_preview = _messages_preview(messages)
    if error is not None:
        emit_llm_span(build_llm_span(
            model=endpoint_name or "databricks-endpoint",
            provider=_PROVIDER,
            input_tokens=0,
            output_tokens=0,
            duration_ms=duration_ms,
            prompt_preview=prompt_preview,
            status="failed",
            error=error[:500],
        ))
        return

    in_tok, out_tok, source = _extract_usage(response)
    resp_preview = _extract_response_preview(response)
    if not in_tok and not out_tok:
        in_tok = count_tokens_local(prompt_preview, endpoint_name)
        out_tok = count_tokens_local(resp_preview, endpoint_name)
        source = "local_estimate"

    emit_llm_span(build_llm_span(
        model=endpoint_name or "databricks-endpoint",
        provider=_PROVIDER,
        input_tokens=in_tok,
        output_tokens=out_tok,
        duration_ms=duration_ms,
        prompt_preview=prompt_preview,
        response_preview=resp_preview,
        token_source=source,
    ))


def _wrap_serving_query(original):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        t0 = time.time()
        endpoint_name = kwargs.get("name", "") or (args[0] if args else "")
        messages = kwargs.get("messages")
        try:
            resp = original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(endpoint_name, messages, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        try:
            _emit(endpoint_name, messages, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[databricks_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def _wrap_mlflow_predict(original):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        t0 = time.time()
        endpoint_name = getattr(self, "endpoint", "") or kwargs.get("endpoint", "")
        inputs = kwargs.get("inputs") or (args[1] if len(args) > 1 else {})
        messages = None
        try:
            if isinstance(inputs, dict):
                messages = inputs.get("messages")
        except Exception:
            pass
        try:
            resp = original(self, *args, **kwargs)
        except Exception as e:
            try:
                _emit(endpoint_name, messages, None, int((time.time() - t0) * 1000), error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
            raise
        try:
            _emit(endpoint_name, messages, resp, int((time.time() - t0) * 1000))
        except Exception:
            logger.debug("[databricks_patcher] emit failed", exc_info=True)
        return resp
    return wrapper


def patch() -> bool:
    patched_anything = False

    # Primary: databricks-sdk WorkspaceClient.serving_endpoints.query
    try:
        from databricks.sdk.service.serving import ServingEndpointsAPI  # type: ignore
        if not getattr(ServingEndpointsAPI.query, "_acp_patched", False):
            ServingEndpointsAPI.query = _wrap_serving_query(ServingEndpointsAPI.query)
            ServingEndpointsAPI.query._acp_patched = True
            patched_anything = True
            logger.info("[databricks_patcher] databricks-sdk serving_endpoints.query patched")
    except ImportError:
        logger.debug("[databricks_patcher] databricks-sdk not installed")
    except Exception as e:
        logger.warning(f"[databricks_patcher] databricks-sdk patch failed: {e}")

    # Secondary: mlflow deployments predict
    try:
        from mlflow.deployments import BaseDeploymentClient  # type: ignore
        if hasattr(BaseDeploymentClient, "predict") and not getattr(BaseDeploymentClient.predict, "_acp_patched", False):
            BaseDeploymentClient.predict = _wrap_mlflow_predict(BaseDeploymentClient.predict)
            BaseDeploymentClient.predict._acp_patched = True
            patched_anything = True
            logger.info("[databricks_patcher] mlflow.deployments BaseDeploymentClient.predict patched")
    except ImportError:
        logger.debug("[databricks_patcher] mlflow not installed")
    except Exception as e:
        logger.warning(f"[databricks_patcher] mlflow patch failed: {e}")

    return patched_anything
