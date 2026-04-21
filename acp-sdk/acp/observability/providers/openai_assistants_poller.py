"""OpenAI Assistants API + Azure AI Foundry Agents audit bridge.

Both APIs share the same shape: you create a Thread, submit a Run, then
poll `client.beta.threads.runs.retrieve(...)` until status flips from
`queued` → `in_progress` → (`requires_action` | `completed` | `failed`).

Per-step detail lives in `run.steps` (retrieved via `runs.steps.list`):
  - step.type == "tool_calls" with step.step_details.tool_calls[] — each
    tool invocation the assistant made (function, code_interpreter,
    file_search, etc.)
  - step.type == "message_creation" — the assistant's text output

This module exposes two ways to capture those into ACP audit events:

  1. `poll_once(client, thread_id, run_id, guard, seen)` — call from your
     existing polling loop. Returns the updated `seen` set so you don't
     re-emit the same step twice.
  2. `wait_for_run(client, thread_id, run_id, guard)` — full wait loop
     that calls `retrieve` every second, emits audit rows as steps land,
     and returns the terminal run.

Works identically for:
  - openai.OpenAI().beta.threads.runs (OpenAI Assistants)
  - openai.AzureOpenAI(...).beta.threads.runs
  - azure.ai.agents.AgentsClient(...).runs  (same shape, different client)
"""
from __future__ import annotations

import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.openai_assistants_poller")


def _step_id(step: Any) -> str:
    return str(getattr(step, "id", None) or (step.get("id") if isinstance(step, dict) else "") or "")


def _step_type(step: Any) -> str:
    return str(getattr(step, "type", None) or (step.get("type") if isinstance(step, dict) else "") or "")


def _step_details(step: Any) -> Any:
    return getattr(step, "step_details", None) or (step.get("step_details") if isinstance(step, dict) else None)


def _step_duration_ms(step: Any) -> int:
    try:
        created = getattr(step, "created_at", None) or (step.get("created_at") if isinstance(step, dict) else None) or 0
        completed = getattr(step, "completed_at", None) or (step.get("completed_at") if isinstance(step, dict) else None) or 0
        if created and completed:
            return int((completed - created) * 1000)
    except Exception:
        pass
    return 0


def _emit_step(step: Any, guard: Any, framework: str, thread_id: str, run_id: str) -> int:
    """Emit audit rows for a single step. Returns number of rows emitted
    (usually 1, but tool_calls steps with N calls emit N rows)."""
    stype = _step_type(step)
    details = _step_details(step)
    step_id = _step_id(step)
    duration_ms = _step_duration_ms(step)
    status = str(getattr(step, "status", None) or (step.get("status") if isinstance(step, dict) else "") or "completed")
    success = status in ("completed", "in_progress")
    error = None
    if status == "failed":
        le = getattr(step, "last_error", None) or (step.get("last_error") if isinstance(step, dict) else None)
        error = str(le) if le else "step failed"

    rows = 0

    if stype == "tool_calls":
        tool_calls = []
        if details is not None:
            tool_calls = getattr(details, "tool_calls", None) or (details.get("tool_calls") if isinstance(details, dict) else [])
        for tc in (tool_calls or []):
            tc_type = str(getattr(tc, "type", None) or (tc.get("type") if isinstance(tc, dict) else "function"))
            fn = getattr(tc, "function", None) or (tc.get("function") if isinstance(tc, dict) else None)
            if fn is not None:
                name = str(getattr(fn, "name", None) or (fn.get("name") if isinstance(fn, dict) else ""))
                args_raw = getattr(fn, "arguments", None) or (fn.get("arguments") if isinstance(fn, dict) else "")
                output = getattr(fn, "output", None) or (fn.get("output") if isinstance(fn, dict) else None)
                tool_name = f"assistants.{tc_type}.{name}".strip(".")
                emit_tool_audit(
                    guard,
                    tool_name=tool_name,
                    args=args_raw,
                    result=output,
                    success=success,
                    error=error,
                    duration_ms=duration_ms,
                    framework=framework,
                    extra_metadata={"thread_id": thread_id, "run_id": run_id, "step_id": step_id, "step_status": status},
                )
                rows += 1
            else:
                # Non-function tool calls (code_interpreter, file_search, retrieval).
                emit_tool_audit(
                    guard,
                    tool_name=f"assistants.{tc_type}",
                    args=tc if isinstance(tc, dict) else getattr(tc, "__dict__", {}),
                    result=None,
                    success=success,
                    error=error,
                    duration_ms=duration_ms,
                    framework=framework,
                    extra_metadata={"thread_id": thread_id, "run_id": run_id, "step_id": step_id, "step_status": status},
                )
                rows += 1
    elif stype == "message_creation":
        msg_id = ""
        if details is not None:
            mc = getattr(details, "message_creation", None) or (details.get("message_creation") if isinstance(details, dict) else None)
            if mc is not None:
                msg_id = str(getattr(mc, "message_id", None) or (mc.get("message_id") if isinstance(mc, dict) else "") or "")
        emit_tool_audit(
            guard,
            tool_name="assistants.message_creation",
            args={"thread_id": thread_id},
            result=f"message_id={msg_id}",
            success=success,
            error=error,
            duration_ms=duration_ms,
            framework=framework,
            extra_metadata={"thread_id": thread_id, "run_id": run_id, "step_id": step_id, "step_status": status},
        )
        rows += 1

    return rows


def poll_once(
    client: Any,
    thread_id: str,
    run_id: str,
    *,
    guard: Any | None = None,
    seen: set[str] | None = None,
    framework: str = "openai_assistants",
) -> tuple[Any, set[str]]:
    """Retrieve the run + its steps once, emit audit rows for any newly-completed
    steps, return the updated (run, seen) tuple."""
    if seen is None:
        seen = set()
    run = client.beta.threads.runs.retrieve(thread_id=thread_id, run_id=run_id)
    try:
        steps_page = client.beta.threads.runs.steps.list(thread_id=thread_id, run_id=run_id)
        steps = getattr(steps_page, "data", None) or (steps_page.get("data") if isinstance(steps_page, dict) else [])
    except Exception as e:
        logger.debug(f"[openai_assistants_poller] steps.list failed: {e}")
        steps = []

    for step in steps or []:
        sid = _step_id(step)
        status = str(getattr(step, "status", None) or (step.get("status") if isinstance(step, dict) else "") or "")
        # Only emit once, and only after the step reaches a terminal state
        # (completed / failed / cancelled / expired).
        if sid and sid not in seen and status in ("completed", "failed", "cancelled", "expired"):
            try:
                _emit_step(step, guard, framework, thread_id, run_id)
            except Exception:
                logger.debug("[openai_assistants_poller] step emit failed", exc_info=True)
            seen.add(sid)

    # Status-level audit row for requires_action — it's a HITL pause.
    run_status = str(getattr(run, "status", None) or (run.get("status") if isinstance(run, dict) else "") or "")
    if run_status == "requires_action":
        ra = getattr(run, "required_action", None) or (run.get("required_action") if isinstance(run, dict) else None)
        ra_type = ""
        if ra is not None:
            ra_type = str(getattr(ra, "type", None) or (ra.get("type") if isinstance(ra, dict) else "") or "")
        pause_key = f"pause:{run_id}:{ra_type}"
        if pause_key not in seen:
            emit_tool_audit(
                guard,
                tool_name=f"assistants.requires_action.{ra_type or 'unknown'}",
                args=None,
                result=None,
                success=True,
                span_type="hitl_pause",
                framework=framework,
                extra_metadata={"thread_id": thread_id, "run_id": run_id, "required_action_type": ra_type},
            )
            seen.add(pause_key)

    return run, seen


def wait_for_run(
    client: Any,
    thread_id: str,
    run_id: str,
    *,
    guard: Any | None = None,
    poll_interval_s: float = 1.0,
    timeout_s: float = 600.0,
    framework: str = "openai_assistants",
) -> Any:
    """Poll a run until it reaches a terminal state, emitting audit rows as
    steps complete. Returns the final Run object.

    Terminal states: `completed`, `failed`, `cancelled`, `expired`.
    `requires_action` is emitted as a hitl_pause row and the loop exits —
    caller is responsible for submitting tool outputs and resuming."""
    deadline = time.time() + timeout_s
    seen: set[str] = set()
    run: Any = None
    while time.time() < deadline:
        run, seen = poll_once(client, thread_id, run_id, guard=guard, seen=seen, framework=framework)
        status = str(getattr(run, "status", None) or (run.get("status") if isinstance(run, dict) else "") or "")
        if status in ("completed", "failed", "cancelled", "expired", "requires_action"):
            return run
        time.sleep(poll_interval_s)
    logger.warning(f"[openai_assistants_poller] run {run_id} timed out after {timeout_s}s")
    return run
