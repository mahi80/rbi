"""MCP Scanner — Detect MCP server/client patterns in Python codebases.

Detects: MCP SDK servers, FastAPI MCP, MCP clients, tool decorators.
"""

from __future__ import annotations

import ast
import logging
from typing import Any

logger = logging.getLogger("acp.scanner.mcp")

# Patterns to detect MCP usage
MCP_PATTERNS = {
    # MCP SDK Server
    "mcp_sdk_server": {
        "imports": ["from mcp import Server", "from mcp.server import Server", "from mcp.server.fastmcp import FastMCP"],
        "calls": ["Server(", "FastMCP("],
        "decorators": ["@server.tool", "@mcp.tool", "@app.tool"],
    },
    # FastAPI MCP
    "fastapi_mcp": {
        "imports": ["from fastapi_mcp import MCPServer", "from fastapi_mcp import FastAPIMCP", "import fastapi_mcp"],
        "calls": ["MCPServer(", "FastAPIMCP(", "mcp_server.mount("],
    },
    # MCP Client
    "mcp_client": {
        "imports": ["from mcp import ClientSession", "from mcp.client import ClientSession", "MCPClient"],
        "calls": ["call_tool(", "list_tools(", "ClientSession("],
    },
}


def scan_for_mcp(file_path: str, source: str) -> list[dict[str, Any]]:
    """Scan a Python file for MCP patterns.

    Returns list of findings with file, line, pattern_type, detail.
    """
    findings = []
    lines = source.split("\n")

    for i, line in enumerate(lines, 1):
        stripped = line.strip()

        for pattern_type, patterns in MCP_PATTERNS.items():
            # Check imports
            for imp in patterns.get("imports", []):
                if imp in stripped:
                    findings.append({
                        "file": file_path, "line": i, "type": pattern_type,
                        "category": "import", "code": stripped,
                        "framework": "mcp_sdk" if "mcp_sdk" in pattern_type else "fastapi_mcp" if "fastapi" in pattern_type else "mcp_client",
                    })

            # Check function calls
            for call in patterns.get("calls", []):
                if call in stripped and not stripped.startswith("#"):
                    findings.append({
                        "file": file_path, "line": i, "type": pattern_type,
                        "category": "call", "code": stripped,
                        "framework": "mcp_sdk" if "mcp_sdk" in pattern_type else "fastapi_mcp" if "fastapi" in pattern_type else "mcp_client",
                    })

            # Check decorators
            for dec in patterns.get("decorators", []):
                if stripped.startswith(dec):
                    findings.append({
                        "file": file_path, "line": i, "type": pattern_type,
                        "category": "decorator", "code": stripped,
                        "framework": "mcp_sdk",
                        "integration_point": True,
                    })

    return findings


def get_mcp_integration_advice(findings: list[dict]) -> dict[str, Any]:
    """Generate integration advice based on MCP scan findings."""
    has_server = any(f["type"] == "mcp_sdk_server" or f["type"] == "fastapi_mcp" for f in findings)
    has_client = any(f["type"] == "mcp_client" for f in findings)
    tools = [f for f in findings if f.get("category") == "decorator"]

    advice = {
        "mcp_server_detected": has_server,
        "mcp_client_detected": has_client,
        "tool_count": len(tools),
        "recommendations": [],
    }

    if has_client:
        advice["recommendations"].append({
            "action": "Wrap MCP client with MCPAdapter",
            "code": 'from acp.adapters.mcp import MCPAdapter\nadapter = MCPAdapter(guard)\ngoverned_client = adapter.wrap_client(mcp_client)',
            "controls": "All 36 active controls applied to every call_tool()",
        })

    if has_server:
        advice["recommendations"].append({
            "action": "Route MCP server through ACP Gateway",
            "code": "ACP_GATEWAY_URL=http://gateway:8080\n# Gateway intercepts MCP calls and enforces governance",
            "controls": "Network-level governance via POST /v1/mcp",
        })

    return advice
