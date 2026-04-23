"""Q36 MCP Server Trust — unit tests covering all three enforcement modes.

Plan reference: docs/plans/q36-mcp-server-trust.md (Day 1 deliverable).

Covered:
  - TOFU pins fingerprint + manifest on first call
  - Fingerprint drift blocks + pages MCP_SERVER_UNTRUSTED
  - Manifest drift blocks + pages MCP_MANIFEST_DRIFT
  - Strict rejects non-allowlisted URL
  - Observe never blocks but still records
  - Allowlist wildcard matches subdomain globs
  - Operator approve transitions drifted → trusted
  - Hot mode-switch
  - Same MCP server shared across two agents keeps separate pins
  - Re-pin after intentional server upgrade
  - Q27 incident auto-raised on block
  - Q36 appears in CONTROL_REGISTRY with RBI + EU-AI-Act mapping
  - Audit row emitted for every state transition
  - Malformed URL → controlled rejection
  - TOFU without manifest_sha256 → block with ``missing_manifest``
  - compute_manifest_sha256 is deterministic across ordering
"""
from __future__ import annotations

import pytest

from acp.controls import CONTROL_REGISTRY
from acp.controls.mcp_trust import (
    MCPServerBlocked,
    MCPServerTrust,
    compute_manifest_sha256,
)

from ._fakeguard import _FakeGuardWithIncidents


MCP_URL = "https://mcp.example.com"
FP1 = "ab" * 32  # 64-char fake SHA-256
FP2 = "cd" * 32
MANIFEST1 = "1" * 64
MANIFEST2 = "2" * 64


def _make(mode: str = "tofu", allowlist: dict | None = None) -> tuple[MCPServerTrust, _FakeGuardWithIncidents]:
    guard = _FakeGuardWithIncidents()
    trust = MCPServerTrust(mode=mode, allowlist=allowlist, guard=guard)
    return trust, guard


# ── 1. TOFU first-use pinning ────────────────────────────────


def test_q36_tofu_first_call_pins_fingerprint_and_manifest():
    trust, _ = _make(mode="tofu")
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    assert rec.tls_fingerprint == FP1
    assert rec.tool_manifest == MANIFEST1
    assert rec.status == "pending"  # TOFU without explicit allowlist stays pending
    assert rec.first_seen_at > 0


def test_q36_tofu_allowlisted_first_call_goes_trusted():
    trust, _ = _make(mode="tofu", allowlist={"fin": [MCP_URL]})
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    assert rec.status == "trusted"


# ── 2 & 3. Drift detection ───────────────────────────────────


def test_q36_tofu_fingerprint_drift_blocks_and_pages_incident():
    trust, guard = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    with pytest.raises(MCPServerBlocked) as exc:
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP2, tool_manifest_sha256=MANIFEST1,
        )
    assert exc.value.reason == "fingerprint_drift"
    incidents = guard._incident_manager.reported
    assert any(i["incident_type"] == "MCP_SERVER_UNTRUSTED" for i in incidents)


def test_q36_tofu_manifest_drift_blocks_and_pages_drift_incident():
    trust, guard = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    with pytest.raises(MCPServerBlocked) as exc:
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
        )
    assert exc.value.reason == "manifest_drift"
    incidents = guard._incident_manager.reported
    assert any(i["incident_type"] == "MCP_MANIFEST_DRIFT" for i in incidents)


# ── 4. Strict mode ───────────────────────────────────────────


def test_q36_strict_mode_rejects_non_allowlisted_url():
    trust, _ = _make(mode="strict", allowlist={"fin": ["https://good.example.com"]})
    with pytest.raises(MCPServerBlocked) as exc:
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
        )
    assert exc.value.reason == "not_on_allowlist"


def test_q36_strict_mode_accepts_allowlisted_url():
    trust, _ = _make(mode="strict", allowlist={"fin": [MCP_URL]})
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    assert rec.status == "trusted"


# ── 5. Observe mode ──────────────────────────────────────────


def test_q36_observe_mode_never_blocks_even_on_drift():
    trust, _ = _make(mode="observe")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # Same URL, totally different state — must not raise.
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP2, tool_manifest_sha256=MANIFEST2,
    )
    assert rec.status == "trusted"  # observe never demotes


# ── 6. Wildcard allowlist ────────────────────────────────────


def test_q36_allowlist_wildcard_matches_subdomains():
    trust, _ = _make(mode="strict", allowlist={"fin": ["https://*.internal.acme.com"]})
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url="https://mcp-01.internal.acme.com",
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    assert rec.status == "trusted"
    # Non-matching host still blocks.
    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url="https://evil.example.com",
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
        )


# ── 7. Operator approval ─────────────────────────────────────


def test_q36_operator_approve_transitions_pending_to_trusted():
    trust, _ = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    assert trust.get("a1", MCP_URL).status == "pending"
    ok = trust.approve("a1", MCP_URL, operator_email="sec@acme.com", notes="Manually verified")
    assert ok
    rec = trust.get("a1", MCP_URL)
    assert rec.status == "trusted"
    assert rec.approved_by == "sec@acme.com"
    assert rec.approved_at > 0


# ── 8. Hot mode-switch ───────────────────────────────────────


def test_q36_hot_mode_switch_applies_to_subsequent_calls():
    trust, _ = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # Flip to observe — a drift that would have blocked in tofu now does not.
    trust.set_mode("observe")
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP2, tool_manifest_sha256=MANIFEST2,
    )
    assert rec.status == "trusted"

    with pytest.raises(ValueError):
        trust.set_mode("not-a-mode")


# ── 9. Per-agent isolation ───────────────────────────────────


def test_q36_same_mcp_server_different_agents_keep_separate_pins():
    trust, _ = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # Agent 2 is first-use again — pins what it saw, no drift check.
    rec2 = trust.check_connection(
        agent_id="a2", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP2, tool_manifest_sha256=MANIFEST2,
    )
    assert rec2.tls_fingerprint == FP2
    assert rec2.tool_manifest == MANIFEST2
    # Agent 1's pin is untouched.
    assert trust.get("a1", MCP_URL).tls_fingerprint == FP1


# ── 10. Re-pin flow ──────────────────────────────────────────


def test_q36_re_pin_after_intentional_upgrade_resets_baseline():
    trust, _ = _make(mode="tofu")
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # Manifest rev — server shipped a legit new tool, operator approves.
    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
        )
    assert trust.re_pin("a1", MCP_URL, new_manifest=MANIFEST2)
    # Subsequent call with the new manifest no longer raises.
    rec = trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
    )
    assert rec.status == "trusted"


# ── 11. Incident auto-wire (Q27) ─────────────────────────────


def test_q36_strict_block_pages_q27_incident():
    trust, guard = _make(mode="strict", allowlist={"fin": ["https://good.com"]})
    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
        )
    assert guard._incident_manager.reported
    inc = guard._incident_manager.reported[0]
    assert inc["incident_type"] == "MCP_SERVER_UNTRUSTED"
    assert inc["agent_id"] == "a1"


# ── 12. Compliance-matrix wiring ─────────────────────────────


def test_q36_registered_in_control_registry_with_rbi_and_eu_mapping():
    assert "Q36" in CONTROL_REGISTRY
    meta = CONTROL_REGISTRY["Q36"]
    assert meta.class_name == "MCPServerTrust"
    assert meta.rbi_recommendation  # non-empty
    assert meta.eu_ai_act_article
    assert meta.owasp_llm  # supply-chain slot


# ── 13. Audit row per state transition ───────────────────────


def test_q36_emits_audit_row_for_every_state_transition():
    trust, guard = _make(mode="tofu")
    # tofu_pinned
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # allow (same state)
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # approve
    trust.approve("a1", MCP_URL, operator_email="sec@acme.com")
    # Inspect the captured events — at least 3 distinct q36_mcp_trust.* tool_names.
    tool_names = {ev.data.get("tool", "") for ev in guard.events}
    assert "q36_mcp_trust.tofu_pinned" in tool_names
    assert "q36_mcp_trust.allow" in tool_names
    assert "q36_mcp_trust.approve" in tool_names


# ── 14 & 15. Negative paths ──────────────────────────────────


def test_q36_malformed_url_is_rejected_with_reason():
    trust, _ = _make(mode="tofu")
    with pytest.raises(MCPServerBlocked) as exc:
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url="not-a-url",
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
        )
    assert exc.value.reason == "malformed_url"


def test_q36_tofu_without_manifest_hash_blocks_with_missing_manifest():
    trust, _ = _make(mode="tofu")
    with pytest.raises(MCPServerBlocked) as exc:
        trust.check_connection(
            agent_id="a1", bu="fin", mcp_url=MCP_URL,
            tls_fingerprint_sha256=FP1, tool_manifest_sha256="",
        )
    assert exc.value.reason == "missing_manifest"


# ── 16. Canonical manifest hash is order-stable ──────────────


def test_q36_compute_manifest_sha256_is_order_independent():
    tools_a = [
        {"name": "b_tool", "params": {"x": 1}},
        {"name": "a_tool", "params": {"y": 2}},
    ]
    tools_b = [
        {"name": "a_tool", "params": {"y": 2}},
        {"name": "b_tool", "params": {"x": 1}},
    ]
    assert compute_manifest_sha256(tools_a) == compute_manifest_sha256(tools_b)
    # Changing a nested arg changes the hash.
    tools_c = [
        {"name": "a_tool", "params": {"y": 3}},
        {"name": "b_tool", "params": {"x": 1}},
    ]
    assert compute_manifest_sha256(tools_a) != compute_manifest_sha256(tools_c)


# ── 17. pending_approvals helper ─────────────────────────────


def test_q36_pending_approvals_surfaces_both_pending_and_drifted():
    trust, _ = _make(mode="tofu")
    # a1 — pending after first use (no allowlist)
    trust.check_connection(
        agent_id="a1", bu="fin", mcp_url=MCP_URL,
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    # a2 — first-use + manifest drift on second call → drifted
    trust.check_connection(
        agent_id="a2", bu="fin", mcp_url="https://second.mcp.com",
        tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST1,
    )
    with pytest.raises(MCPServerBlocked):
        trust.check_connection(
            agent_id="a2", bu="fin", mcp_url="https://second.mcp.com",
            tls_fingerprint_sha256=FP1, tool_manifest_sha256=MANIFEST2,
        )
    pending = trust.pending_approvals()
    statuses = {r.status for r in pending}
    assert "pending" in statuses
    assert "drifted" in statuses
