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

