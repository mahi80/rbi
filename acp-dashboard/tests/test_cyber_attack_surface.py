"""Tests for cyber_attack_surface.py — v55.2 coverage.

Pure-function tests for exposure classification + integration tests
that build a full surface graph for a synthetic agent.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import cyber_attack_surface  # noqa: E402
from db import AgentModel, Base, MCPServerTrustModel  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


# ── _exposure_for_tool keyword classifier ───────────────────────────────

@pytest.mark.parametrize("tool,expected", [
    ("search_customer", ["pii_access"]),
    ("get_account_details", ["pii_access"]),
    ("transfer_funds", ["financial"]),
    ("send_email", ["external_network"]),
    ("delete_record", ["destructive"]),
    ("fetch_url_and_send_slack", ["pii_access", "external_network"]),
    ("totally_neutral_tool", []),
])
def test_exposure_classification(tool, expected):
    out = cyber_attack_surface._exposure_for_tool(tool)
    assert sorted(out) == sorted(expected)


def test_exposure_empty_for_blank():
    assert cyber_attack_surface._exposure_for_tool("") == []
    assert cyber_attack_surface._exposure_for_tool(None) == []


# ── build_surface integration ───────────────────────────────────────────

def test_build_surface_minimal_agent_with_no_tools(session):
    a = AgentModel(
        id="ag-min", name="MinBot", bu="ops",
        autonomy_tier="TIER_1",
        governance_config_json="{}", policies_json="[]",
        is_test_agent=False, canary_enabled=True,
    )
    session.add(a)
    session.commit()

    surface = cyber_attack_surface.build_surface(a, session)
    assert surface["agent_id"] == "ag-min"
    # Just the centre agent node
    assert len(surface["nodes"]) == 1
    assert surface["nodes"][0]["type"] == "agent"
    assert surface["edges"] == []
    assert surface["aggregate"]["tools"] == 0
    assert surface["aggregate"]["mcps"] == 0


def test_build_surface_classifies_three_tools_and_two_mcps(session):
    a = AgentModel(
        id="ag-full", name="FullBot", bu="banking",
        autonomy_tier="TIER_3",
        governance_config_json=json.dumps({
            "tool_permissions": {"allow_list": [
                "transfer_funds",   # financial
                "send_email",       # external_network
                "search_customer",  # pii_access
            ]}
        }),
        policies_json="[]",
        is_test_agent=False, canary_enabled=True,
    )
    session.add(a)
    session.add(MCPServerTrustModel(
        id="mcp-a", agent_id="ag-full", mcp_url="https://mcp1.example.com",
        status="trusted",
        first_seen_at=datetime.utcnow(), last_seen_at=datetime.utcnow(),
    ))
    session.add(MCPServerTrustModel(
        id="mcp-b", agent_id="ag-full", mcp_url="https://mcp2.example.com",
        status="drifted",
        first_seen_at=datetime.utcnow(), last_seen_at=datetime.utcnow(),
    ))
    session.commit()

    surface = cyber_attack_surface.build_surface(a, session)
    types = [n["type"] for n in surface["nodes"]]
    assert types.count("agent") == 1
    assert types.count("tool") == 3
    assert types.count("mcp") == 2

    # Drifted MCP should be tagged with destructive (elevated risk).
    drifted_node = next(n for n in surface["nodes"]
                        if n["type"] == "mcp" and "drifted" in (n.get("extra") or {}).values())
    assert "destructive" in drifted_node["exposure"]

    # Aggregate roll-up reflects per-node counts.
    agg = surface["aggregate"]
    assert agg["tools"] == 3
    assert agg["mcps"] == 2
    # Financial banking BU triggers external + financial inferred targets
    assert agg["financial"] >= 1
    assert agg["external_network"] >= 1
    assert agg["pii_access"] >= 1


def test_build_surface_picks_up_legacy_policies_field(session):
    """allow_list source is empty but legacy `policies` carries tool entries."""
    a = AgentModel(
        id="ag-legacy", name="LegacyBot", bu="lending",
        autonomy_tier="TIER_2",
        governance_config_json="{}",
        policies_json=json.dumps([
            {"tool": "approve_loan", "action": "allow"},
            {"tool": "delete_record", "action": "deny"},  # must not appear
        ]),
        is_test_agent=False, canary_enabled=True,
    )
    session.add(a)
    session.commit()

    surface = cyber_attack_surface.build_surface(a, session)
    tool_labels = [n["label"] for n in surface["nodes"] if n["type"] == "tool"]
    assert "approve_loan" in tool_labels
    assert "delete_record" not in tool_labels  # action=deny excluded
