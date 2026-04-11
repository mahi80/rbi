"""A2A Adapter — Govern Agent-to-Agent (Google A2A) protocol calls.

Wraps A2A client calls with ACP guard for tenant isolation, deadlock
detection, content scanning, and distributed trace capture.

Usage:
    from acp.adapters.a2a import A2AAdapter

    adapter = A2AAdapter(guard)
    result = adapter.guarded_task("remote-agent", {"query": "analyze portfolio"})

    # Or wrap an A2A client
    governed_client = adapter.wrap_client(a2a_client)
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

logger = logging.getLogger("acp.adapter.a2a")


class A2AAdapter:
    """Wraps A2A client calls with ACP governance controls.

    Intercepts send_task() / send_message() calls, runs pre/post checks,
    enforces tenant isolation (Q18) and deadlock detection (Q24).
    """

    def __init__(self, guard: Any):
        self.guard = guard
        self._active_tasks: dict[str, str] = {}  # task_id → remote_agent
        self._call_count = 0

    def guarded_task(
        self,
        remote_agent: str,
        payload: dict[str, Any] | None = None,
        original_fn: Callable | None = None,
        task_id: str = "",
    ) -> dict[str, Any]:
        """Execute an A2A task with ACP governance.

        Args:
            remote_agent: Name/URL of the remote agent
            payload: Task payload
            original_fn: Original send_task function
            task_id: Task ID for tracking

        Returns:
            Task result

        Raises:
            ACPViolation: If governance blocks (cross-BU, deadlock, etc.)
        """
        args = payload or {}
        args["_remote_agent"] = remote_agent
        self._call_count += 1
        start = time.time()

        # Pre-check: Q18 tenant isolation + Q24 deadlock detection
        self.guard.pre_tool_call(f"a2a:{remote_agent}", args)

        # Track active task for deadlock detection
        if task_id:
            self._active_tasks[task_id] = remote_agent

        result = {}
        success = True
        error_msg = None
        try:
            if original_fn:
                result = original_fn(payload)
                if not isinstance(result, dict):
                    result = {"result": str(result)}
            else:
                result = {"status": "no_a2a_client", "remote_agent": remote_agent}
        except Exception as e:
            success = False
            error_msg = str(e)
            result = {"error": error_msg}
        finally:
            if task_id:
                self._active_tasks.pop(task_id, None)

        duration = (time.time() - start) * 1000

        self.guard.post_tool_call(
            f"a2a:{remote_agent}", result=result, success=success,
        )

        if success:
            logger.info(f"[A2A] {remote_agent}: ALLOWED ({duration:.0f}ms)")
        else:
            logger.warning(f"[A2A] {remote_agent}: FAILED — {error_msg}")

        return result

    async def guarded_task_async(
        self,
        remote_agent: str,
        payload: dict[str, Any] | None = None,
        original_fn: Callable | None = None,
        task_id: str = "",
    ) -> dict[str, Any]:
        """Async version for async A2A clients."""
        args = payload or {}
        args["_remote_agent"] = remote_agent
        self._call_count += 1

        self.guard.pre_tool_call(f"a2a:{remote_agent}", args)

        if task_id:
            self._active_tasks[task_id] = remote_agent

        result = {}
        success = True
        try:
            if original_fn:
                result = await original_fn(payload)
                if not isinstance(result, dict):
                    result = {"result": str(result)}
        except Exception as e:
            success = False
            result = {"error": str(e)}
        finally:
            if task_id:
                self._active_tasks.pop(task_id, None)

        self.guard.post_tool_call(f"a2a:{remote_agent}", result=result, success=success)
        return result

    def wrap_client(self, a2a_client: Any) -> Any:
        """Wrap an A2A client's send_task method with governance.

        Supports:
            - google.adk.a2a.A2AClient
            - Any object with send_task() or send_message() method
        """
        adapter = self

        for method_name in ['send_task', 'send_message']:
            if not hasattr(a2a_client, method_name):
                continue
            original = getattr(a2a_client, method_name)

            import asyncio
            if asyncio.iscoroutinefunction(original):
                async def governed(payload=None, _orig=original, _name=method_name, **kw):
                    remote = kw.get('agent_url', kw.get('agent', 'unknown'))
                    return await adapter.guarded_task_async(
                        remote, payload, lambda p: _orig(p, **kw)
                    )
                setattr(a2a_client, method_name, governed)
            else:
                def governed(payload=None, _orig=original, _name=method_name, **kw):
                    remote = kw.get('agent_url', kw.get('agent', 'unknown'))
                    return adapter.guarded_task(
                        remote, payload, lambda p: _orig(p, **kw)
                    )
                setattr(a2a_client, method_name, governed)

        logger.info("[A2A] Client wrapped with ACP governance")
        return a2a_client

    def get_active_tasks(self) -> dict[str, str]:
        """Get currently active A2A tasks (for deadlock detection)."""
        return dict(self._active_tasks)

    def get_gateway_config(self) -> dict[str, Any]:
        """Generate ACP Gateway config for A2A server proxy."""
        return {
            "protocol": "a2a",
            "rules": [
                {"name": "tenant_isolation", "control": "Q18", "action": "block_cross_bu"},
                {"name": "deadlock_detection", "control": "Q24", "action": "detect_cycles"},
                {"name": "content_scan", "control": "Q8", "action": "block_dangerous_content"},
                {"name": "cost_gate", "control": "Q11", "action": "enforce_budget"},
                {"name": "autonomy_gate", "control": "Q6", "action": "require_approval_for_writes"},
            ],
        }
