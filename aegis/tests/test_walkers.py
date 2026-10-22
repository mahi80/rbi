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
    assert chain.reasoning[-1].action == "investigate_blast_radius" and "Verdict unchanged" in chain.reasoning[-1].conclusion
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
