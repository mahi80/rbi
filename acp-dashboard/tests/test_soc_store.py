"""AEGIS roadmap 0.3 — evidence chains + proposals persisted (in-memory SQLite)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_DASHBOARD = Path(__file__).resolve().parent.parent
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))

import soc_store  # noqa: E402
from db import AuditModel, Base, SocEvidenceChainModel, SocProposalModel  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, future=True)()
    yield s
    s.close()


def _h(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def _chain_body(alert_id="EVAL-005", verdict="malicious", seed="a", **extra):
    chain = {
        "alert_id": alert_id, "investigated_by": "auth", "verdict": verdict, "confidence": 0.92,
        "started_at": "2026-10-21T00:00:00+00:00", "completed_at": "2026-10-21T00:00:03+00:00",
        "evidence": [{"source": "okta", "detail": "impossible travel"}],
        "reasoning": [{"step": 1, "action": "x", "observation": "y", "conclusion": "z"}],
        "recommended_actions": [{"action_type": "lock_account", "target": "user_id", "requires_hitl": True}],
        "specialist_invocations": ["auth"],
        "metadata": {},
        "integrity_hash": _h(seed),
    }
    chain.update(extra)
    return {"chain": chain, "prev_hash": "0" * 64, "agent_name": "aegis-soc-orchestrator", "bu": "Security"}


def test_ingest_chain_is_idempotent_on_integrity_hash(session):
    row, created = soc_store.ingest_chain(session, _chain_body(), agent_id="ag-soc")
    assert created is True and row.id.startswith("EC-")
    again, created2 = soc_store.ingest_chain(session, _chain_body(), agent_id="ag-soc")
    assert created2 is False and again.id == row.id
    session.commit()
    assert session.query(SocEvidenceChainModel).count() == 1
    d = row.to_dict(include_chain=True)
    assert d["alert_id"] == "EVAL-005" and d["verdict"] == "malicious" and d["confidence"] == 0.92
    assert d["specialists"] == ["auth"] and d["action_types"] == ["lock_account"]
    assert d["evidence_count"] == 1 and d["governance_blocked"] is False
    assert d["agent_id"] == "ag-soc" and d["bu"] == "Security" and d["prev_hash"] == "0" * 64
    assert d["chain"]["recommended_actions"][0]["action_type"] == "lock_account"
    assert d["started_at"].startswith("2026-10-21T00:00:00")


def test_governance_block_is_flagged_and_bad_bodies_are_refused(session):
    body = _chain_body(seed="g", verdict="uncertain", metadata={"governance_block": {"control": "AGENT_PAUSED"}})
    row, created = soc_store.ingest_chain(session, body)
    assert created and row.governance_blocked is True
    assert soc_store.ingest_chain(session, {"chain": "nope"})[0] is None
    assert soc_store.ingest_chain(session, {"chain": {"integrity_hash": "short", "verdict": "malicious"}})[1].startswith("integrity_hash")
    assert soc_store.ingest_chain(session, _chain_body(seed="v", verdict="weird"))[1].startswith("verdict")
    assert soc_store.ingest_chain(session, {**_chain_body(seed="p"), "prev_hash": "zz"})[1].startswith("prev_hash")


def test_oversized_chain_stores_a_marker_not_the_blob(session):
    body = _chain_body(seed="big", evidence=[{"blob": "x" * 300_000}])
    row, created = soc_store.ingest_chain(session, body)
    assert created and json.loads(row.chain_json)["_truncated"] is True
    assert row.evidence_count == 1  # summary columns still filled


def test_list_and_stats(session):
    soc_store.ingest_chain(session, _chain_body(seed="1", verdict="malicious"), agent_id="ag-soc")
    soc_store.ingest_chain(session, _chain_body(seed="2", verdict="benign", alert_id="EVAL-001"), agent_id="ag-soc")
    soc_store.ingest_chain(session, _chain_body(seed="3", verdict="uncertain",
                                                metadata={"governance_block": {"control": "Q37_INFRA_GUARD"}}))
    session.commit()
    assert len(soc_store.list_chains(session)) == 3
    assert [r.alert_id for r in soc_store.list_chains(session, alert_id="EVAL-001")] == ["EVAL-001"]
    assert len(soc_store.list_chains(session, verdict="malicious")) == 1
    assert len(soc_store.list_chains(session, governance_blocked=True)) == 1
    assert len(soc_store.list_chains(session, agent_id="ag-soc")) == 2
    stats = soc_store.chain_stats(session)
    assert stats == {"total": 3, "by_verdict": {"malicious": 1, "benign": 1, "uncertain": 1}, "governance_blocked": 1}


def _proposal_body(seed="p1", **extra):
    body = {
        "proposal": {"id": "PROP-SQLI-001", "title": "Add union-based SQLi signature",
                     "target": "aegis/agents/perimeter/tools.py", "patch": "..."},
        "validation": {"passed": True, "score": 0.9},
        "status": "pending_hitl",
        "integrity_hash": _h(seed), "prev_hash": "0" * 64,
        "agent_name": "aegis-meta-agent", "bu": "Security",
    }
    body.update(extra)
    return body


def test_ingest_proposal_and_decide_writes_audit_row(session):
    row, created = soc_store.ingest_proposal(session, _proposal_body(), agent_id="ag-meta")
    assert created and row.id.startswith("SP-") and row.status == "pending_hitl"
    assert row.proposal_id == "PROP-SQLI-001" and row.validation_passed is True
    assert soc_store.ingest_proposal(session, _proposal_body())[1] is False  # idempotent
    assert len(soc_store.list_proposals(session, status="pending_hitl")) == 1

    decided, err = soc_store.decide_proposal(
        session, row.id, decision="accepted", decided_by="ciso@bank.in", role="ciso",
        rationale="matches 3 incidents last week",
    )
    session.commit()
    assert err is None and decided.status == "accepted" and decided.decided_by == "ciso@bank.in"
    audit = session.query(AuditModel).one()
    assert audit.tool_name == "SOC_PROPOSAL_ACCEPTED" and audit.allowed is True
    assert audit.user_role == "ciso" and "matches 3 incidents" in audit.reason
    assert json.loads(audit.args_json)["proposal_id"] == "PROP-SQLI-001"
    assert soc_store.decide_proposal(session, row.id, decision="rejected", decided_by="x")[1].startswith("proposal already")
    assert soc_store.decide_proposal(session, "SP-missing", decision="accepted", decided_by="x")[1] == "not found"
    assert soc_store.decide_proposal(session, row.id, decision="maybe", decided_by="x")[1].startswith("decision must")


def test_rejected_proposal_audit_row_is_denied(session):
    row, _ = soc_store.ingest_proposal(session, _proposal_body(seed="p2"))
    soc_store.decide_proposal(session, row.id, decision="rejected", decided_by="soc-lead")
    session.commit()
    audit = session.query(AuditModel).one()
    assert audit.tool_name == "SOC_PROPOSAL_REJECTED" and audit.allowed is False
    assert "(none provided)" in audit.reason
    assert session.get(SocProposalModel, row.id).status == "rejected"


def test_accepted_rules_feed_is_versioned_and_only_accepted(session):
    assert soc_store.accepted_rules(session) == {"version": "empty", "count": 0, "rules": []}
    a, _ = soc_store.ingest_proposal(session, _proposal_body(seed="r1", proposal={
        "id": "PROP-SQLI-PRIMITIVE-RESTORE-version", "target_module": "aegis.agents.perimeter.tools._SQLI_PRIMITIVES",
        "change_type": "heuristic_primitive", "change": {"add": "@@version"}, "rationale": "3 misses",
        "evidence_case_ids": ["EVAL-014"], "metadata": {}}))
    b, _ = soc_store.ingest_proposal(session, _proposal_body(seed="r2"))
    soc_store.decide_proposal(session, a.id, decision="accepted", decided_by="ciso@bank.in", role="ciso", rationale="ok")
    session.commit()
    feed = soc_store.accepted_rules(session)
    assert feed["count"] == 1 and feed["version"] not in ("empty", "")
    rule = feed["rules"][0]
    assert rule["change_type"] == "heuristic_primitive" and rule["change"] == {"add": "@@version"}
    assert rule["target_module"] == "aegis.agents.perimeter.tools._SQLI_PRIMITIVES"
    assert rule["decided_by"] == "ciso@bank.in" and rule["decision_rationale"] == "ok"
    v1 = feed["version"]
    soc_store.decide_proposal(session, b.id, decision="rejected", decided_by="x")
    session.commit()
    assert soc_store.accepted_rules(session)["version"] == v1  # rejected proposals never enter the feed



# ------------------------------------------------------------ dataset feed --

def _approval(session, approval_id, alert_id, integrity_hash, status, action="block", reject_reason="", corrected_verdict=""):
    from datetime import datetime
    from db import ApprovalModel
    row = ApprovalModel(
        id=approval_id, agent_id="ag-soc", agent_name="aegis-soc-orchestrator", bu="Security", action=action,
        args_json=json.dumps({"source": "aegis", "alert_id": alert_id, "action_type": action, "target": "1.2.3.4",
                              "integrity_hash": integrity_hash}),
        tier="TIER_2", status=status, decided_by="ciso@bank.test",
        decided_at=datetime(2026, 10, 21, 1, 0, 0) if status != "pending" else None, reject_reason=reject_reason,
        corrected_verdict=corrected_verdict,
    )
    session.add(row)
    return row


def test_dataset_records_join_decisions_and_paginate(session):
    import hitl_audit
    from datetime import datetime, timedelta
    t0 = datetime(2026, 10, 21, 0, 0, 0)
    rows = []
    for i in range(5):
        row, _ = soc_store.ingest_chain(session, _chain_body(alert_id=f"AL-{i}", seed=f"s{i}"), agent_id="ag-soc")
        row.created_at = t0 + timedelta(seconds=i)
        rows.append(row)
    # AL-0: approved with rationale (audit row carries role + rationale); AL-1: rejected; AL-2: pending
    a0 = _approval(session, "aegis_al0", "AL-0", rows[0].integrity_hash, "approved")
    hitl_audit.record_decision(session, a0, decision="approved", decided_by="ciso@bank.test", role="admin",
                               rationale="confirmed by SOC lead")
    _approval(session, "aegis_al1", "AL-1", rows[1].integrity_hash, "rejected", action="lock_account",
              reject_reason="known pentest", corrected_verdict="benign")
    _approval(session, "aegis_al2", "AL-2", rows[2].integrity_hash, "pending")
    # an approval for AL-3 filed against a *different* chain hash (older row) must not attach
    _approval(session, "aegis_al3", "AL-3", "f" * 64, "approved")
    session.commit()

    page1 = soc_store.dataset_records(session, limit=2)
    assert page1["count"] == 2 and page1["next_cursor"] and [r["chain"]["alert_id"] for r in page1["records"]] == ["AL-0", "AL-1"]
    assert "chain" in page1["records"][0]["chain"] and page1["records"][0]["chain"]["chain"]["verdict"] == "malicious"
    h0 = page1["records"][0]["human"]
    assert len(h0) == 1 and h0[0]["decision"] == "approved" and h0[0]["decided_by_role"] == "admin"
    assert h0[0]["rationale"] == "confirmed by SOC lead" and h0[0]["action_type"] == "block"
    h1 = page1["records"][1]["human"]
    assert h1[0]["decision"] == "rejected" and h1[0]["rationale"] == "known pentest"
    assert h1[0]["corrected_verdict"] == "benign"   # the correction surfaces for the retrain export

    page2 = soc_store.dataset_records(session, limit=2, cursor=page1["next_cursor"])
    assert [r["chain"]["alert_id"] for r in page2["records"]] == ["AL-2", "AL-3"] and page2["next_cursor"]
    assert page2["records"][0]["human"][0]["decision"] == "pending"
    assert page2["records"][1]["human"] == []                                   # hash mismatch → not joined
    page3 = soc_store.dataset_records(session, limit=2, cursor=page2["next_cursor"])
    assert [r["chain"]["alert_id"] for r in page3["records"]] == ["AL-4"] and page3["next_cursor"] is None

    # incremental: only rows created after `since`
    inc = soc_store.dataset_records(session, since=(t0 + timedelta(seconds=2)).isoformat(), limit=10)
    assert [r["chain"]["alert_id"] for r in inc["records"]] == ["AL-3", "AL-4"]
    # malformed cursor → start from the beginning; include_chain=False drops the payload
    lite = soc_store.dataset_records(session, cursor="garbage", limit=1, include_chain=False)
    assert lite["records"][0]["chain"]["alert_id"] == "AL-0" and "chain" not in lite["records"][0]["chain"]


# ---------------------------------------------------------------- receipts --

def _receipt_body(rid="rcpt_1", status="dry_run", event="apply", connector="waf", action="throttle", dry_run=True, **extra):
    r = {"receipt_id": rid, "connector": connector, "action_type": action, "target": "203.0.113.9",
         "idempotency_key": "k" * 24, "status": status, "dry_run": dry_run, "applied_at": 1_760_000_000.5,
         "expires_at": 1_760_003_600.5, "alert_id": "AL-9", "approver": "", "renewals": 0, "detail": "[shadow] would throttle"}
    r.update(extra)
    return {"receipt": r, "event": event, "agent_name": "aegis-soc-orchestrator", "bu": "Security", "source": "aegis"}


def test_receipt_upsert_lifecycle_and_listing(session):
    from db import SocActionReceiptModel
    row, created = soc_store.ingest_receipt(session, _receipt_body(), agent_id="ag-soc")
    assert created is True and row.id.startswith("AR-") and row.mode == "shadow" and row.events == 1
    assert row.applied_at.year == 2025 and row.expires_at > row.applied_at
    # same receipt moves on: renew → rollback (upsert, events counted, status follows)
    again, created2 = soc_store.ingest_receipt(session, _receipt_body(status="renewed", event="renew", renewals=1), agent_id="ag-soc")
    assert created2 is False and again.id == row.id and again.status == "renewed" and again.renewals == 1 and again.events == 2
    done, _ = soc_store.ingest_receipt(session, _receipt_body(status="rolled_back", event="rollback", rolled_back_at=1_760_000_900.0))
    assert done.status == "rolled_back" and done.last_event == "rollback" and done.rolled_back_at is not None
    session.commit()
    assert session.query(SocActionReceiptModel).count() == 1
    # mode derivation: logging fallback → log; live vendor call → live
    soc_store.ingest_receipt(session, _receipt_body(rid="rcpt_2", connector="log", status="applied", dry_run=False, action="block"))
    soc_store.ingest_receipt(session, _receipt_body(rid="rcpt_3", connector="zscaler", status="applied", dry_run=False))
    session.commit()
    rows = {r.receipt_id: r for r in session.query(SocActionReceiptModel).all()}
    assert rows["rcpt_2"].mode == "log" and rows["rcpt_3"].mode == "live"
    # validation
    assert soc_store.ingest_receipt(session, {"receipt": {"status": "dry_run"}})[0] is None
    assert soc_store.ingest_receipt(session, _receipt_body(status="nope"))[0] is None
    assert soc_store.ingest_receipt(session, _receipt_body(event="nope"))[0] is None
    assert soc_store.ingest_receipt(session, "x")[0] is None
    # listing + filters + stats + pagination
    page = soc_store.list_receipts(session, limit=2)
    assert page["count"] == 2 and page["next_cursor"]
    page2 = soc_store.list_receipts(session, limit=2, cursor=page["next_cursor"])
    assert page2["count"] == 1 and page2["next_cursor"] is None
    assert [r["receipt_id"] for r in page["receipts"]] + [r["receipt_id"] for r in page2["receipts"]] == ["rcpt_1", "rcpt_2", "rcpt_3"]
    assert soc_store.list_receipts(session, mode="shadow")["count"] == 1
    assert soc_store.list_receipts(session, action_type="block")["receipts"][0]["connector"] == "log"
    assert soc_store.list_receipts(session, status="applied")["count"] == 2
    assert soc_store.list_receipts(session, alert_id="AL-9")["count"] == 3
    stats = soc_store.receipt_stats(session)
    assert stats == {"total": 3, "by_mode": {"shadow": 1, "log": 1, "live": 1},
                     "by_action_type": {"throttle": 2, "block": 1}, "by_status": {"rolled_back": 1, "applied": 2}}


# ── HITL card: async investigation context ───────────────────────────────────

def test_attach_investigation_merges_into_args_and_keeps_verdict_fields(session):
    import json as _json
    import soc_store
    from db import ApprovalModel
    a = ApprovalModel(id="aegis_web-001_block_abc", agent_name="aegis", bu="Security", action="block -> 203.0.113.7",
                      args_json=_json.dumps({"verdict": "malicious", "reasoning": "stuffing"}), tier="TIER_2", status="pending")
    session.add(a); session.commit()
    status, err = soc_store.attach_investigation(session, a.id, {"blast_radius": {"nodes_reached": 4}, "plan": {"steps": []}})
    session.commit()
    assert (status, err) == ("pending", None)
    args = _json.loads(session.get(ApprovalModel, a.id).args_json)
    assert args["verdict"] == "malicious" and args["investigation"]["blast_radius"]["nodes_reached"] == 4
    # the block is replaced whole as the containment timeline grows
    soc_store.attach_investigation(session, a.id, {"containment": [{"step": 1}]}); session.commit()
    args = _json.loads(session.get(ApprovalModel, a.id).args_json)
    assert "blast_radius" not in args["investigation"] and args["investigation"]["containment"][0]["step"] == 1
    assert args["reasoning"] == "stuffing"
    assert soc_store.attach_investigation(session, "nope", {}) == (None, "not found")
    big = {"x": "y" * (soc_store.INVESTIGATION_CAP + 1)}
    assert soc_store.attach_investigation(session, a.id, big)[1].startswith("too large")


# ── Q ↔ AEGIS bridge: governance events feed + threat-intel ingest ───────────

def _agent(session, aid="ag_1", code="LEN-LOA-01", fw="LangGraph", paused=False):
    from datetime import datetime, timedelta
    from db import AgentModel
    a = AgentModel(id=aid, agent_code=code, name="loan originator", bu="Lending", framework=fw, endpoint="https://loan.example")
    if paused:
        a.paused_at = datetime.utcnow() - timedelta(minutes=1); a.paused_reason = "infra_attack: metadata endpoint"; a.paused_by = "rogue_auto_pause"
    session.add(a); session.commit(); return a


def test_governance_events_unions_rogue_blocks_and_pauses_with_watermark(session):
    import json as _json
    from datetime import datetime, timedelta
    import soc_store
    from db import AuditModel, MascotAlertModel
    _agent(session, paused=True)
    t0 = datetime.utcnow() - timedelta(minutes=5)
    session.add(MascotAlertModel(id="ma_1", severity="CRITICAL", issue_type="infra_attack", agent_id="ag_1", title="Agent attacked infra",
                                 message="link-local metadata", context_json=_json.dumps({"destination": "169.254.169.254"}), signature="s1", created_at=t0))
    session.add(MascotAlertModel(id="ma_2", severity="LOW", issue_type="budget", agent_id="ag_1", title="low", message="", signature="s2", created_at=t0))
    session.add(AuditModel(id="au_1", agent_id="ag_1", tool_name="http.get", bu="Lending", allowed=False, span_type="governance_block",
                           reason="Q37_INFRA_GUARD (ACP-737): cloud metadata endpoint denied", args_json=_json.dumps({"url": "http://169.254.169.254/"}),
                           created_at=t0 + timedelta(seconds=10)))
    session.add(AuditModel(id="au_2", agent_id="ag_1", tool_name="db.query", bu="Lending", allowed=True, span_type="tool_call", created_at=t0 + timedelta(seconds=20)))
    session.commit()
    out = soc_store.governance_events(session)
    kinds = [e["kind"] for e in out["events"]]
    assert kinds == ["rogue_alert", "governance_block", "agent_paused"]          # oldest first; LOW alert and allowed row excluded
    rogue, block, pause = out["events"]
    assert rogue["framework"] == "langgraph" and rogue["agent_code"] == "LEN-LOA-01" and rogue["context"]["destination"] == "169.254.169.254"
    assert block["control_code"] == "ACP-737" and block["severity"] == "CRITICAL" and block["args"]["url"].startswith("http://169.254")
    assert pause["reason"].startswith("infra_attack") and pause["paused_by"] == "rogue_auto_pause" and pause["paused"]
    assert out["next_since"] == pause["ts"]
    # watermark: nothing new after next_since
    again = soc_store.governance_events(session, since=out["next_since"])
    assert again["count"] == 0 and again["next_since"] == out["next_since"]
    only = soc_store.governance_events(session, kinds=("governance_block",), min_severity="LOW")
    assert [e["kind"] for e in only["events"]] == ["governance_block"]


def test_ingest_advisories_upserts_and_scan_reads_them(session):
    import soc_store
    import cyber_threat_impact as cti
    from db import ThreatIntelFetchedModel
    advs = [{"id": "KEV-CVE-2026-0001", "category": "supply_chain", "title": "LangGraph RCE", "severity": "critical", "summary": "x",
             "source": "cisa.kev", "url": "https://nvd.nist.gov/vuln/detail/CVE-2026-0001", "acp_control": "Q37", "published": "2026-10-20",
             "affects_frameworks": ["langgraph"], "cve_ids": ["CVE-2026-0001"], "kev": True},
            {"id": "bad"}, "not-a-dict"]
    res = soc_store.ingest_advisories(session, advs); session.commit()
    assert res == {"created": 1, "updated": 0, "rejected": 2}
    row = session.get(ThreatIntelFetchedModel, "KEV-CVE-2026-0001")
    assert row.severity == "critical" and row.source == "aegis_cve_feeds" and row.data["affects_frameworks"] == ["langgraph"]
    res = soc_store.ingest_advisories(session, advs[:1]); session.commit()
    assert res["updated"] == 1
    merged = cti._load_advisories(session)
    assert any(a["id"] == "KEV-CVE-2026-0001" for a in merged) and len(merged) > 1          # seed + fetched
    assert len(cti._load_advisories()) == len(merged) - 1                                   # pure path: seed only


# ── AI usage seen by AEGIS's network sensor (alembic 053, RBI FREE-AI Rec 23) ──

def _usage(host="10.20.0.33", endpoint="api.openai.com", status="unregistered", **extra):
    return {"host": host, "endpoint": endpoint, "provider": "openai", "service": "OpenAI API", "kind": "api",
            "status": status, "system": "", "first_seen": 1792648800.0, "last_seen": 1792652400.0,
            "connections": 30, "bytes_out": 15_000_000, **extra}


def test_ai_usage_upsert_keeps_the_larger_counters_and_widest_window(session):
    out, err = soc_store.ingest_ai_usage(session, {"rows": [_usage(), _usage(host="10.30.0.5", endpoint="ACMEBANK-PROD.openai.azure.com",
                                                                             status="registered", system="SOC-AGENTQ-01")],
                                                   "agent_name": "SOC-AGENTQ-01"})
    session.commit()
    assert err is None and out == {"created": 2, "updated": 0, "skipped": 0}
    # a re-delivered, older batch never lowers counters or narrows the window
    out, _ = soc_store.ingest_ai_usage(session, {"rows": [_usage(connections=5, bytes_out=1, first_seen=1792648900.0,
                                                                 last_seen=1792656000.0)]})
    session.commit()
    assert out == {"created": 0, "updated": 1, "skipped": 0}
    page = soc_store.list_ai_usage(session)
    row = next(r for r in page["rows"] if r["host"] == "10.20.0.33")
    assert row["connections"] == 30 and row["bytes_out"] == 15_000_000
    assert row["first_seen"].startswith("2026-10-22T06:00") and row["last_seen"].startswith("2026-10-22T08:00")
    assert page["rows"][1]["endpoint"] == "acmebank-prod.openai.azure.com"          # endpoints are lower-cased
    assert page["stats"] == {"total": 2, "by_status": {"unregistered": 1, "registered": 1}, "hosts_outside_register": 1, "hosts": 2}


def test_ai_usage_lists_gaps_first_filters_and_refuses_bad_batches(session):
    rows = [_usage(host=f"10.20.0.{i}", status=s) for i, s in enumerate(("approved", "registered", "unapproved", "unregistered"))]
    soc_store.ingest_ai_usage(session, {"rows": rows + [{"host": "", "endpoint": "x", "status": "unregistered"},
                                                        _usage(status="maybe")]})
    session.commit()
    page = soc_store.list_ai_usage(session)
    assert [r["status"] for r in page["rows"]] == ["unregistered", "unapproved", "registered", "approved"]
    assert [r["status"] for r in soc_store.list_ai_usage(session, status="unregistered,unapproved")["rows"]] == ["unregistered", "unapproved"]
    for bad in ({}, {"rows": []}, {"rows": "x"}, {"rows": [_usage()] * (soc_store.AI_USAGE_BATCH_MAX + 1)}, []):
        got, err = soc_store.ingest_ai_usage(session, bad)
        assert got is None and err
