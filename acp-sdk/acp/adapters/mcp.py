"""MCP Adapter — Govern MCP (Model Context Protocol) tool calls.

Wraps MCP client calls with ACP guard for SQL injection blocking,
cost tracking, autonomy enforcement, and full trace capture.

Usage:
    from acp.adapters.mcp import MCPAdapter

    adapter = MCPAdapter(guard)
    result = adapter.guarded_tool_call("query_db", {"sql": "SELECT * FROM users"})

    # Or wrap an MCP client object
    governed_client = adapter.wrap_client(mcp_client)
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

logger = logging.getLogger("acp.adapter.mcp")


class MCPAdapter:
    """Wraps MCP client tool calls with ACP governance controls.

    Intercepts call_tool() calls, runs pre/post checks (36 active controls),
    and captures trace spans with full I/O for audit.
    """

    def __init__(self, guard: Any, server_url: str = ""):
        self.guard = guard
        self.server_url = server_url
        self._call_count = 0

    def guarded_tool_call(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        original_fn: Callable | None = None,
    ) -> dict[str, Any]:
        """Execute an MCP tool call with ACP governance.

        Args:
            tool_name: MCP tool name (e.g., "query_database")
            arguments: Tool arguments
            original_fn: Original MCP call_tool function to invoke

        Returns:
            Tool result dict

        Raises:
            ACPViolation: If governance blocks the call
        """
        args = arguments or {}
        self._call_count += 1
        start = time.time()

        # Pre-check: all 36 active controls (Q1 loop, Q6 autonomy, Q8 security, Q18 tenant, etc.)
        self.guard.pre_tool_call(f"mcp:{tool_name}", args)

        # Execute the actual MCP call
        result = {}
        success = True
        error_msg = None
        try:
            if original_fn:
                result = original_fn(tool_name, args)
                if not isinstance(result, dict):
                    result = {"result": str(result)}
            else:
                result = {"status": "no_mcp_client", "tool": tool_name}
        except Exception as e:
            success = False
            error_msg = str(e)
            result = {"error": error_msg}

        duration = (time.time() - start) * 1000

        # Post-check: cost tracking, quality metrics, compliance
        self.guard.post_tool_call(
            f"mcp:{tool_name}",
            result=result,
            success=success,
            cost_usd=0,
            tokens_used=0,
        )

        if success:
            logger.info(f"[MCP] {tool_name}: ALLOWED ({duration:.0f}ms)")
        else:
            logger.warning(f"[MCP] {tool_name}: FAILED — {error_msg}")

        return result

    async def guarded_tool_call_async(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        original_fn: Callable | None = None,
    ) -> dict[str, Any]:
        """Async version of guarded_tool_call for async MCP clients."""
        args = arguments or {}
        self._call_count += 1
        start = time.time()

        self.guard.pre_tool_call(f"mcp:{tool_name}", args)

        result = {}
        success = True
        error_msg = None
        try:
            if original_fn:
                result = await original_fn(tool_name, args)
                if not isinstance(result, dict):
                    result = {"result": str(result)}
            else:
                result = {"status": "no_mcp_client", "tool": tool_name}
        except Exception as e:
            success = False
            error_msg = str(e)
            result = {"error": error_msg}

        duration = (time.time() - start) * 1000

        self.guard.post_tool_call(
            f"mcp:{tool_name}", result=result, success=success,
        )

        return result

    def wrap_client(self, mcp_client: Any) -> Any:
        """Wrap an MCP client's call_tool method with governance.

        Supports:
            - mcp.ClientSession (official MCP SDK)
            - Any object with call_tool() method
            - FastAPI MCP client objects

        Returns the same client with call_tool patched.
        """
        original_call_tool = None

        # Detect call_tool method
        if hasattr(mcp_client, 'call_tool'):
            original_call_tool = mcp_client.call_tool
        elif hasattr(mcp_client, 'invoke_tool'):
            original_call_tool = mcp_client.invoke_tool
        else:
            logger.warning("[MCP] Client has no call_tool/invoke_tool method — cannot wrap")
            return mcp_client

        adapter = self

        # Check if async
        import asyncio
        if asyncio.iscoroutinefunction(original_call_tool):
            async def governed_call_tool(name: str, arguments: dict | None = None, **kwargs):
                return await adapter.guarded_tool_call_async(
                    name, arguments, lambda n, a: original_call_tool(n, a, **kwargs)
                )
            mcp_client.call_tool = governed_call_tool
        else:
            def governed_call_tool(name: str, arguments: dict | None = None, **kwargs):
                return adapter.guarded_tool_call(
                    name, arguments, lambda n, a: original_call_tool(n, a, **kwargs)
                )
            mcp_client.call_tool = governed_call_tool

        logger.info("[MCP] Client wrapped with ACP governance")
        return mcp_client

    def get_gateway_config(self) -> dict[str, Any]:
        """Generate ACP Gateway interceptor config for MCP server proxy."""
        return {
            "protocol": "mcp",
            "server_url": self.server_url,
            "rules": [
                {"name": "loop_guard", "control": "Q1", "action": "block_on_exceed"},
                {"name": "autonomy_gate", "control": "Q6", "action": "require_approval_for_writes"},
                {"name": "content_scan", "control": "Q8", "action": "block_dangerous_content"},
                {"name": "cost_gate", "control": "Q11", "action": "enforce_budget"},
                {"name": "tenant_isolation", "control": "Q18", "action": "block_cross_bu"},
            ],
        }
