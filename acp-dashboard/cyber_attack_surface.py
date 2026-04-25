"""acp-dashboard/cyber_attack_surface.py — Phase 2 of the Cyber Risk section.

Assembles a per-agent attack-surface graph from existing data:
  - Agent (centre node)
  - Tools  (from governance_config.tool_permissions.allow_list / policies)
  - MCP servers (from MCPServerTrustModel)
  - Inferred external endpoints (from tool names)
  - Inferred data sources (from tool names + BU context)

No new tables — assembled at request time. Each node carries an
``exposure`` list that the UI uses to colour-ring it: ``pii_access``,
``financial``, ``external_network``, ``destructive``.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from cyber_risk import _tool_blast, FINANCIAL_BUS
from db import AgentModel, MCPServerTrustModel

logger = logging.getLogger("acp.dashboard.cyber_attack_surface")


# Tool-name heuristics → exposure classifications. Multiple flags allowed.
EXPOSURE_BY_KEYWORD: list[tuple[str, str]] = [
    # PII / data access
    ("search", "pii_access"), ("lookup", "pii_access"), ("get_user", "pii_access"),
    ("get_account", "pii_access"), ("get_customer", "pii_access"),
    ("read", "pii_access"), ("query", "pii_access"), ("fetch", "pii_access"),
    # Financial / regulated action
    ("transfer", "financial"), ("place_order", "financial"), ("place_trade", "financial"),
    ("execute_trade", "financial"), ("approve_loan", "financial"),
    ("issue_refund", "financial"), ("open_account", "financial"),
    # External network reach
    ("send_email", "external_network"), ("send_slack", "external_network"),
    ("send_sms", "external_network"), ("post_webhook", "external_network"),
    ("http_post", "external_network"), ("publish", "external_network"),
    ("tweet", "external_network"), ("notify", "external_network"),
    ("fetch_url", "external_network"), ("call_api", "external_network"),
    # Destructive
    ("delete", "destructive"), ("drop_table", "destructive"),
    ("kill", "destructive"), ("purge", "destructive"), ("rm_rf", "destructive"),
    ("force_close", "destructive"), ("shutdown", "destructive"),
]


def _exposure_for_tool(tool_name: str) -> list[str]:
    if not tool_name:
        return []
    lc = tool_name.lower()
    out: list[str] = []
    for kw, label in EXPOSURE_BY_KEYWORD:
        if kw in lc and label not in out:
            out.append(label)
    return out


def _inferred_targets(tool_name: str, bu: str | None) -> list[dict]:
    """Best-effort inference: which external endpoint or data source does
    this tool likely reach? Used to plant ExternalAPINode + DataSourceNode
    nodes when the tool name is unambiguous. Conservative — returns [] when
    we can't be confident."""
    lc = (tool_name or "").lower()
    fin = (bu or "").lower() in FINANCIAL_BUS
    targets: list[dict] = []
    if "email" in lc:
        targets.append({"type": "external", "id": "ext-smtp", "label": "SMTP / email gateway",
                        "exposure": ["external_network"]})
    if "slack" in lc:
        targets.append({"type": "external", "id": "ext-slack", "label": "Slack webhook",
                        "exposure": ["external_network"]})
    if "webhook" in lc or "http" in lc:
        targets.append({"type": "external", "id": "ext-http", "label": "External HTTP endpoint",
                        "exposure": ["external_network"]})
    if "transfer" in lc or "trade" in lc or "loan" in lc or "account" in lc:
        targets.append({
            "type": "external" if fin else "datasource",
            "id": "ext-corebank" if fin else "ds-records",
            "label": "Core banking / settlement" if fin else "Internal records",
            "exposure": (["financial", "external_network"] if fin else ["pii_access"]),
        })
    if any(k in lc for k in ("search", "lookup", "query", "fetch", "get_", "read")):
        targets.append({
            "type": "datasource", "id": "ds-database",
            "label": "Postgres / DB", "exposure": ["pii_access"] if fin else [],
        })
    return targets


def _node(node_id: str, ntype: str, label: str, x: int, y: int,
          exposure: list[str] | None = None,
          extra: dict[str, Any] | None = None) -> dict:
    return {
        "id": node_id,
        "type": ntype,
        "label": label,
        "x": x, "y": y,
        "exposure": exposure or [],
        "extra": extra or {},
    }


def build_surface(agent: AgentModel, session: Session) -> dict:
    """Return nodes + edges for the attack-surface graph for one agent."""
    bu = agent.bu or ""

    # ── Collect tools the agent is allowed to call ──────────────────
    tools: list[str] = []
    try:
        gc = json.loads(agent.governance_config_json or "{}")
        tp = gc.get("tool_permissions") or {}
        tools.extend(tp.get("allow_list") or [])
    except Exception:
        pass
    try:
        for p in (agent.policies or []):
            if isinstance(p, dict) and "tool" in p and p.get("action") != "deny":
                tools.append(p["tool"])
    except Exception:
        pass
    tools = sorted(set(t for t in tools if t))

    # ── MCP servers attached to this agent ──────────────────────────
    mcps = (
        session.query(MCPServerTrustModel)
        .filter(MCPServerTrustModel.agent_id == agent.id)
        .all()
    )

    # ── Layout: agent in centre, tools above, MCPs below, external/ds sides ──
    nodes: list[dict] = []
    edges: list[dict] = []
    seen_targets: set[str] = set()

    centre_x, centre_y = 500, 320
    nodes.append(_node(
        f"agent-{agent.id}", "agent",
        f"{agent.name}{(' (' + agent.agent_code + ')') if agent.agent_code else ''}",
        centre_x, centre_y,
        exposure=[],
        extra={
            "tier": agent.autonomy_tier or "TIER_2",
            "bu": bu,
            "score": agent.cyber_risk_score,
        },
    ))

    # Tools — fan up. Spread evenly across width.
    n_tools = max(1, len(tools))
    tool_y = 80
    for i, t in enumerate(tools):
        tx = 120 + int((900 / max(1, n_tools)) * i)
        nid = f"tool-{t}"
        exp = _exposure_for_tool(t)
        nodes.append(_node(nid, "tool", t, tx, tool_y, exposure=exp,
                           extra={"blast_radius": _tool_blast(t)}))
        edges.append({"source": f"agent-{agent.id}", "target": nid, "label": "calls"})

        # Plant inferred targets (external / data source)
        for tgt in _inferred_targets(t, bu):
            tgt_id = tgt["id"]
            if tgt_id not in seen_targets:
                seen_targets.add(tgt_id)
                if tgt["type"] == "external":
                    nodes.append(_node(tgt_id, "external", tgt["label"],
                                       1080, 100 + (len(seen_targets) * 80) % 400,
                                       exposure=tgt["exposure"]))
                else:
                    nodes.append(_node(tgt_id, "datasource", tgt["label"],
                                       40, 100 + (len(seen_targets) * 80) % 400,
                                       exposure=tgt["exposure"]))
            edges.append({"source": nid, "target": tgt_id, "label": "reaches"})

    # MCP servers — fan down.
    n_mcps = max(1, len(mcps))
    mcp_y = 560
    for i, m in enumerate(mcps):
        mx = 150 + int((800 / max(1, n_mcps)) * i)
        nid = f"mcp-{m.id}"
        exp = ["external_network"]
        if m.status in ("drifted", "blocked"):
            exp.append("destructive")  # treated as elevated risk for colouring
        nodes.append(_node(
            nid, "mcp",
            (m.mcp_url or "MCP")[:40] + ("…" if len(m.mcp_url or "") > 40 else ""),
            mx, mcp_y, exposure=exp,
            extra={"status": m.status, "mode": m.mode, "url": m.mcp_url},
        ))
        edges.append({"source": f"agent-{agent.id}", "target": nid, "label": m.status})

    # Aggregate exposure roll-up — used by the UI tag chips.
    aggregate = {
        "pii_access": sum(1 for n in nodes if "pii_access" in n["exposure"]),
        "financial": sum(1 for n in nodes if "financial" in n["exposure"]),
        "external_network": sum(1 for n in nodes if "external_network" in n["exposure"]),
        "destructive": sum(1 for n in nodes if "destructive" in n["exposure"]),
        "tools": len(tools),
        "mcps": len(mcps),
        "external": sum(1 for n in nodes if n["type"] == "external"),
        "datasources": sum(1 for n in nodes if n["type"] == "datasource"),
    }

    return {
        "agent_id": agent.id,
        "agent_name": agent.name,
        "agent_code": agent.agent_code or "",
        "bu": bu,
        "score": agent.cyber_risk_score,
        "nodes": nodes,
        "edges": edges,
        "aggregate": aggregate,
    }
