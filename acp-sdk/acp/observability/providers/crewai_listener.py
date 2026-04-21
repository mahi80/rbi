"""CrewAI instrumentation — enrichment + audit-event emission.

CrewAI LLM traffic goes through `openai.OpenAI` / `anthropic.Anthropic` /
`litellm.completion`, which are covered by the provider patchers in this
directory — so Gap 1 (Model/Tokens/Cost/Duration) is already handled.

This module closes Gap 2 for CrewAI: translate every agent step and task
completion into a `tool_call_end` audit event pushed onto the guard's
event bus. The existing SDK reporter already batches those and flushes
to `/api/audit/batch`, so they show up in the dashboard Audit Log
alongside LangGraph tool calls — same schema, same row.

As a bonus, we also cache the current (crew, agent, task) context in a
contextvar so the OpenAI/Anthropic patchers can tag LLM spans with which
CrewAI agent made them.

Wire it up per crew instance:

    from acp import govern
    from acp.observability.providers.crewai_listener import attach

    crew = Crew(agents=[...], tasks=[...])
    governed = govern(crew, "underwriting-crew", bu="lending", budget=5.0)
    attach(crew, guard=governed._acp_guard)  # or pass via govern()

The listener's `on_step` fires for every agent action; `on_task_complete`
fires when a task wraps up. Both emit audit rows.
"""
from __future__ import annotations

import contextvars
import logging
import time
from typing import Any

from acp.observability._audit_emit import emit_tool_audit

logger = logging.getLogger("acp.crewai_listener")

# Thread/async-local context carried through to the LLM provider patchers
# so they can tag emitted llm_call spans with (crew, agent, task).
_crew_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar(
    "acp_crewai_ctx", default={}
)


def get_current_crewai_context() -> dict:
    return dict(_crew_ctx.get())


def set_crewai_context(*, crew: str = "", agent: str = "", task: str = "") -> None:
    _crew_ctx.set({"crew_name": crew, "agent_role": agent, "task_description": task})


def _extract_step_fields(step_output: Any) -> dict:
    """Pull agent role, task description, tool name/input/output, success
    flag out of whatever shape CrewAI hands to the callback."""
    out: dict[str, Any] = {
        "agent_role": "",
        "task_description": "",
        "tool_name": "",
        "tool_input": None,
        "tool_output": None,
        "success": True,
        "error": None,
    }

    # Object-style access
    try:
        agent = getattr(step_output, "agent", None)
        if agent is not None:
            out["agent_role"] = getattr(agent, "role", "") or str(agent)
        task = getattr(step_output, "task", None)
        if task is not None:
            out["task_description"] = getattr(task, "description", "") or str(task)
        out["tool_name"] = getattr(step_output, "tool", "") or getattr(step_output, "tool_name", "") or ""
        out["tool_input"] = getattr(step_output, "tool_input", None) or getattr(step_output, "input", None)
        out["tool_output"] = getattr(step_output, "tool_output", None) or getattr(step_output, "output", None) or getattr(step_output, "result", None)
    except Exception:
        pass

    # Dict-style access
    if isinstance(step_output, dict):
        out["agent_role"] = out["agent_role"] or str(step_output.get("agent", ""))
        out["task_description"] = out["task_description"] or str(step_output.get("task", ""))
        out["tool_name"] = out["tool_name"] or str(step_output.get("tool", "")) or str(step_output.get("tool_name", ""))
        out["tool_input"] = out["tool_input"] if out["tool_input"] is not None else step_output.get("tool_input") or step_output.get("input")
        out["tool_output"] = out["tool_output"] if out["tool_output"] is not None else step_output.get("tool_output") or step_output.get("output") or step_output.get("result")

    # Error indicators — CrewAI sometimes sets .error / .exception / returns an error string
    err = None
    try:
        err = getattr(step_output, "error", None) or getattr(step_output, "exception", None)
    except Exception:
        pass
    if err:
        out["success"] = False
        out["error"] = str(err)[:500]

    return out


class ACPCrewListener:
    """Drop-in step_callback for CrewAI.

    Two jobs per step:
      1. Set the CrewAI contextvar so provider patchers can enrich LLM spans
         with crew/agent/task.
      2. Emit a tool_call_end audit event via the guard's event bus.
    """

    def __init__(self, guard: Any | None = None, crew_name: str = "") -> None:
        self.guard = guard
        self.crew_name = crew_name
        self._step_starts: dict[int, float] = {}

    def on_step(self, step_output: Any) -> None:
        try:
            fields = _extract_step_fields(step_output)

            set_crewai_context(
                crew=self.crew_name,
                agent=fields["agent_role"],
                task=fields["task_description"],
            )

            # CrewAI step_callback only fires after the step completes, so
            # we don't have a true start timestamp. Estimate 0 and rely on
            # the LLM/tool duration being captured by the provider patcher.
            # If the caller wired explicit step_start_callback in the future
            # we can pair them up by run id.
            start_key = id(step_output)
            t0 = self._step_starts.pop(start_key, None)
            duration_ms = int((time.time() - t0) * 1000) if t0 else 0

            emit_tool_audit(
                self.guard,
                tool_name=fields["tool_name"] or f"crewai_step[{fields['agent_role'] or 'agent'}]",
                args=fields["tool_input"],
                result=fields["tool_output"],
                success=fields["success"],
                error=fields["error"],
                duration_ms=duration_ms,
                framework="crewai",
                extra_metadata={
                    "crew": self.crew_name,
                    "agent_role": fields["agent_role"],
                    "task_description": (fields["task_description"] or "")[:500],
                },
            )
        except Exception as e:
            logger.debug(f"[crewai_listener] on_step emit failed: {e}")

    def on_task_complete(self, task: Any, result: Any = None) -> None:
        """Fires when a CrewAI Task finishes. Emits a summary audit row and
        clears the crew contextvar so later spans don't carry stale context.
        """
        try:
            task_description = getattr(task, "description", "") or str(task)
            emit_tool_audit(
                self.guard,
                tool_name=f"crewai_task_complete[{task_description[:40]}]",
                args=None,
                result=str(result)[:500] if result is not None else "",
                success=True,
                framework="crewai",
                extra_metadata={
                    "crew": self.crew_name,
                    "task_description": task_description[:500],
                },
            )
        except Exception as e:
            logger.debug(f"[crewai_listener] on_task_complete emit failed: {e}")
        set_crewai_context(crew=self.crew_name, agent="", task="")


def attach(crew: Any, *, guard: Any | None = None, crew_name: str = "") -> ACPCrewListener:
    """Attach the listener to an existing Crew. Chains with any existing
    step_callback the caller already set.
    """
    listener = ACPCrewListener(guard=guard, crew_name=crew_name or getattr(crew, "name", ""))
    try:
        existing = getattr(crew, "step_callback", None)
        if existing is None:
            crew.step_callback = listener.on_step
        else:
            def _chained(output, _existing=existing, _new=listener.on_step):
                try:
                    _existing(output)
                finally:
                    _new(output)
            crew.step_callback = _chained

        # Task-complete callback only exists on newer CrewAI releases.
        existing_tc = getattr(crew, "task_callback", None)
        if existing_tc is None and hasattr(crew, "task_callback"):
            crew.task_callback = listener.on_task_complete

        logger.info(f"[crewai_listener] attached to crew={listener.crew_name}")
    except Exception as e:
        logger.warning(f"[crewai_listener] attach failed: {e}")
    return listener
