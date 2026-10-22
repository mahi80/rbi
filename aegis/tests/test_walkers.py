"""Blast-radius walkers, graph scoring, choke edges and the async investigation tier (roadmap 2.4b / 2.5)."""

from __future__ import annotations

import json

from aegis.agents.orchestrator.walkers import BlastGraph, Edge, Investigator, MockTenant, investigate, run_walkers
from aegis.agents.orchestrator.walkers.walk import seeds_from
from aegis.agents.shared.evidence_chain import EvidenceChain
from aegis.eval.run import HERE


def _cases():
    return json.loads((HERE / "historical_alerts" / "cases.json").read_text())


def test_seeds_cover_vendor_vocabularies():
    s = dict(seeds_from({"id": "x", "user_id": "u1", "source_ip": "203.0.113.5", "device_fingerprint": {"ua": "x"},
                         "identity": {"actor_id": "u2"}, "account": "ACC1", "session_id": "s1"}))
    assert s == {"u1": "account", "203.0.113.5": "ip", "u2": "account", "ACC1": "bank_account", "s1": "session"}


def test_graph_distance_sensitivity_and_choke_edges():
    g = BlastGraph(); g.seed("u1", "account")
    g.add([Edge("u1", "holds_session", "s1", "2026-10-01T09:00:00+00:00", 1.0, "identity", "session"),
           Edge("s1", "lateral_to", "JMP-1", "2026-10-01T09:05:00+00:00", 1.0, "endpoint", "jump_host"),
           Edge("JMP-1", "connected_to", "cbs-db", "2026-10-01T09:07:00+00:00", 1.0, "network", "core_banking_db"),
           Edge("u1", "logged_on", "LT-1", "2026-10-01T08:00:00+00:00", 1.0, "endpoint", "host")])
    n = g.nodes
    assert n["s1"].distance == 1 and n["JMP-1"].distance == 2 and n["cbs-db"].distance == 3 and n["LT-1"].distance == 1
    assert [x.id for x in g.critical_reached()] == ["JMP-1", "cbs-db"]
    assert n["cbs-db"].score < n["JMP-1"].score                        # farther = lower impact-weighted score
    assert g.earliest_touch() == "2026-10-01T08:00:00+00:00"
    cuts = g.choke_edges()
    assert cuts[0]["edge"] in ("u1 -holds_session-> s1", "s1 -lateral_to-> JMP-1") and cuts[0]["n"] == 2
    assert "Blast radius" in g.signal() and "2 critical asset(s)" in g.signal()
    g2 = BlastGraph(); assert g2.add([Edge("a", "r", "b")]) == 1 and g2.add([Edge("a", "r", "b")]) == 0   # dedup


def test_walkers_are_deterministic_time_boxed_and_governed():
    alert = _cases()[29]["alert"]
    a = run_walkers(alert, MockTenant(spread=.6)); b = run_walkers(alert, MockTenant(spread=.6))
    assert a.graph.to_dict()["edges"] == b.graph.to_dict()["edges"] and a.graph.summary()["nodes_reached"] > 5
    assert set(a.graph.walkers_run) == {"identity", "endpoint", "network", "cloud", "data", "transaction"}
    tight = run_walkers(alert, MockTenant(spread=.9), max_seconds=0.0)
    assert tight.graph.truncated                                                        # wall clock honoured
    quiet = run_walkers({"id": "q", "user_id": "u_quiet"}, MockTenant(spread=0.0))
    assert not quiet.graph.critical_reached()

    class Guard:
        calls = []
        def pre_tool_call(self, tool, meta):
            self.calls.append(tool)
            if tool == "walker.transaction":
                raise RuntimeError("paused")
        def post_tool_call(self, tool, **kw): pass
    g = Guard(); rep = run_walkers(alert, MockTenant(), guard=g)
    assert "walker.identity" in g.calls and rep.per_walker["transaction"]["skipped"].startswith("governance")
    assert "transaction" not in rep.graph.walkers_run


def test_investigate_attaches_graph_never_changes_verdict_and_records():
    alert = _cases()[4]["alert"]
    chain = EvidenceChain(alert_id=alert["id"], verdict="suspicious", confidence=0.6, investigated_by="test")
    recorded = []
    s = investigate(alert, chain, MockTenant(spread=.7), record=lambda a, c: recorded.append(c.alert_id))
    assert chain.verdict == "suspicious" and recorded == [alert["id"]]
    assert "blast_graph" in chain.metadata and chain.metadata["investigation"]["tier"] == "async"
    assert any(ev.source == "investigation.blast_graph" for ev in chain.evidence)
    steps = [r.action for r in chain.reasoning]
    assert "investigate_blast_radius" in steps and steps[-1] == "plan_mitigation"
    assert "Verdict unchanged" in next(r for r in chain.reasoning if r.action == "investigate_blast_radius").conclusion
    assert s["nodes_reached"] == chain.metadata["blast_graph"]["summary"]["nodes_reached"]


def test_investigator_background_tier_only_for_triggering_verdicts():
    inv = Investigator(MockTenant(spread=.5), max_workers=1)
    alert = _cases()[4]["alert"]
    benign = EvidenceChain(alert_id="b1", verdict="benign", confidence=0.9, investigated_by="t")
    assert inv.submit(alert, benign) is None and inv.status("b1") == {"state": "none"}
    chain = EvidenceChain(alert_id=alert["id"], verdict="malicious", confidence=0.9, investigated_by="t")
    fut = inv.submit(alert, chain); fut2 = inv.submit(alert, chain)
    assert fut is fut2                                                                   # idempotent per alert id
    inv.drain(); st = inv.status(alert["id"])
    assert st["state"] == "done" and st["summary"]["edges"] >= 1 and chain.verdict == "malicious"


# ---------------- 2.6 mitigation = minimum cut ----------------
def test_plan_prefers_one_cheap_cut_over_many_expensive_ones():
    from aegis.agents.orchestrator.walkers import plan_mitigation
    g = BlastGraph(); g.seed("u1", "account")
    # one session fans out to three critical assets; locking the account would also work but costs more
    g.add([Edge("u1", "holds_session", "s1", source="identity", b_type="session"),
           Edge("s1", "lateral_to", "JMP-1", source="endpoint", b_type="jump_host"),
           Edge("s1", "lateral_to", "DC-1", source="endpoint", b_type="domain_controller"),
           Edge("s1", "connected_to", "cbs-db", source="network", b_type="core_banking_db"),
           Edge("u1", "member_of", "role-admin", source="identity", b_type="admin_role")])
    p = plan_mitigation(g)
    assert p.steps and p.steps[0].action_type == "revoke_sessions" and p.steps[0].target == "u1"
    assert set(p.steps[0].protects) == {"JMP-1", "DC-1", "cbs-db"} and p.steps[0].radius_reduction == 3
    assert p.steps[0].requires_hitl and p.steps[0].rollback
    assert "role-admin" not in p.protected                      # admin_role (0.8) sits below the critical line; not a target
    assert len(p.steps) == 1 and not p.unprotected and p.efficiency > 1.0   # one action, not three
    assert "Mitigation plan" in p.signal()


def test_plan_fallback_isolates_host_when_no_cut_exists_and_empty_when_nothing_critical():
    from aegis.agents.orchestrator.walkers import plan_mitigation
    g = BlastGraph(); g.seed("LT-9", "host")
    g.add([Edge("LT-9", "resolved", "cbs-db", source="network", b_type="core_banking_db")])   # 'resolved' severs the domain, not the path
    p = plan_mitigation(g)
    assert any(s.action_type in ("block", "isolate") for s in p.steps) and p.protected == ["cbs-db"] or p.unprotected == ["cbs-db"]
    quiet = BlastGraph(); quiet.seed("u2", "account"); quiet.add([Edge("u2", "logged_on", "LT-1", b_type="host")])
    assert plan_mitigation(quiet).steps == [] and "nothing to cut" in plan_mitigation(quiet).note


def test_investigate_attaches_plan_and_actions_under_hitl_policy():
    alert = _cases()[4]["alert"]
    chain = EvidenceChain(alert_id=alert["id"], verdict="malicious", confidence=0.9, investigated_by="t")
    before = len(chain.recommended_actions)
    investigate(alert, chain, MockTenant(spread=.7))
    assert "mitigation_plan" in chain.metadata and chain.verdict == "malicious"
    added = chain.recommended_actions[before:]
    assert added and added[0].action_type in ("throttle", "challenge") and not added[0].requires_hitl   # immediate auto-safe first
    for a in added:
        if a.action_type in ("block", "isolate", "lock_account", "revoke_sessions", "hold", "rotate_credential", "block_export"):
            assert a.requires_hitl
    assert len({(a.action_type, a.target) for a in chain.recommended_actions}) == len(chain.recommended_actions)   # deduplicated
    assert chain.reasoning[-1].action == "plan_mitigation"


def test_q30_allowlist_includes_walkers():
    from aegis.governance import _walker_tools
    assert set(_walker_tools()) == {"walker.identity", "walker.endpoint", "walker.network", "walker.cloud", "walker.data", "walker.transaction"}
