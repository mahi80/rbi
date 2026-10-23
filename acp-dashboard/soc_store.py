"""SOC persistence — evidence chains + meta-agent proposals (roadmap 0.3).

The AEGIS agent ships every finalised ``EvidenceChain`` and every queued
meta-agent proposal to the dashboard (``POST /api/soc/chains`` and
``/api/soc/proposals``). This module is the storage/decision logic those
endpoints call; it is unit-tested against in-memory SQLite like the rest
of the dashboard modules.

Rules
- Ingestion is **idempotent on the agent-side ``integrity_hash``**: a
  retried POST returns the existing row and ``created=False``.
- Bodies are **validated and capped**: a hostile or buggy agent cannot
  write a megabyte chain or an arbitrary verdict string.
- A proposal decision writes an ``AuditModel`` row
  (``SOC_PROPOSAL_ACCEPTED`` / ``SOC_PROPOSAL_REJECTED``) with decider,
  role and rationale — same shape as HITL approval rows (``hitl_audit``).
- Nothing here raises for a malformed body; it returns ``(None, error)``
  so the endpoint can answer 400.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import and_, or_

from db import ApprovalModel, AuditModel, SocActionReceiptModel, SocAiUsageModel, SocEvidenceChainModel, SocProposalModel

logger = logging.getLogger(__name__)

VERDICTS = ("benign", "suspicious", "malicious", "uncertain")
PROPOSAL_STATUSES = ("pending_hitl", "accepted", "rejected", "applied", "archived")
CHAIN_JSON_CAP = 256 * 1024        # 256 KB per chain
PROPOSAL_JSON_CAP = 128 * 1024
_HASH_LEN = 64

TOOL_PROPOSAL_ACCEPTED = "SOC_PROPOSAL_ACCEPTED"
TOOL_PROPOSAL_REJECTED = "SOC_PROPOSAL_REJECTED"
SPAN_TYPE = "soc_proposal"


# ----------------------------------------------------------------- helpers --

def _s(v: Any, cap: int) -> str:
    return str(v if v is not None else "")[:cap]


def _hash_ok(h: Any) -> bool:
    return isinstance(h, str) and len(h) == _HASH_LEN and all(c in "0123456789abcdef" for c in h.lower())


def _dt(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:  # noqa: BLE001
        return None


def _json_text(obj: Any, cap: int) -> tuple[str, bool]:
    """Serialise ``obj``; returns (text, truncated)."""
    text = json.dumps(obj, default=str, separators=(",", ":"))
    if len(text) <= cap:
        return text, False
    return json.dumps({"_truncated": True, "_original_bytes": len(text)}), True


# ------------------------------------------------------------------ chains --

def ingest_chain(session, body: dict, *, agent_id: str | None = None) -> tuple[Optional[SocEvidenceChainModel], Any]:
    """Store one evidence chain. Returns ``(row, created)`` or ``(None, error)``."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    chain = body.get("chain")
    if not isinstance(chain, dict):
        return None, "chain (object) is required"
    integrity_hash = str(chain.get("integrity_hash") or body.get("integrity_hash") or "").lower()
    if not _hash_ok(integrity_hash):
        return None, "integrity_hash must be a 64-hex sha256"
    prev_hash = str(body.get("prev_hash") or "").lower() or None
    if prev_hash is not None and not _hash_ok(prev_hash):
        return None, "prev_hash must be a 64-hex sha256"
    verdict = _s(chain.get("verdict"), 32).lower()
    if verdict not in VERDICTS:
        return None, f"verdict must be one of {VERDICTS}"
    try:
        confidence = float(chain.get("confidence") or 0.0)
    except (TypeError, ValueError):
        return None, "confidence must be a number"
    confidence = max(0.0, min(1.0, confidence))

    existing = session.query(SocEvidenceChainModel).filter(
        SocEvidenceChainModel.integrity_hash == integrity_hash
    ).first()
    if existing is not None:
        return existing, False

    specialists = chain.get("specialist_invocations") or []
    if not isinstance(specialists, list):
        specialists = []
    actions = chain.get("recommended_actions") or []
    action_types = [str(a.get("action_type", ""))[:32] for a in actions if isinstance(a, dict)]
    evidence = chain.get("evidence") or []
    metadata = chain.get("metadata") if isinstance(chain.get("metadata"), dict) else {}
    chain_text, truncated = _json_text(chain, CHAIN_JSON_CAP)
    if truncated:
        logger.warning("[soc] chain %s for alert %s exceeded %d bytes; stored truncated marker",
                       integrity_hash[:12], chain.get("alert_id"), CHAIN_JSON_CAP)

    row = SocEvidenceChainModel(
        integrity_hash=integrity_hash,
        prev_hash=prev_hash,
        agent_id=_s(agent_id or body.get("agent_id"), 128) or None,
        agent_name=_s(body.get("agent_name"), 255),
        bu=_s(body.get("bu"), 64),
        alert_id=_s(chain.get("alert_id"), 128),
        investigated_by=_s(chain.get("investigated_by"), 128),
        verdict=verdict,
        confidence=confidence,
        specialists_json=json.dumps([str(x)[:64] for x in specialists][:32]),
        action_types=",".join(action_types)[:512],
        evidence_count=len(evidence) if isinstance(evidence, list) else 0,
        governance_blocked=bool(metadata.get("governance_block")),
        source=_s(body.get("source") or "aegis", 32),
        chain_json=chain_text,
        started_at=_dt(chain.get("started_at")),
        completed_at=_dt(chain.get("completed_at")),
    )
    session.add(row)
    session.flush()
    return row, True


def list_chains(session, *, limit: int = 100, alert_id: str | None = None,
                verdict: str | None = None, agent_id: str | None = None,
                governance_blocked: bool | None = None) -> list[SocEvidenceChainModel]:
    q = session.query(SocEvidenceChainModel)
    if alert_id:
        q = q.filter(SocEvidenceChainModel.alert_id == alert_id)
    if verdict:
        q = q.filter(SocEvidenceChainModel.verdict == verdict.lower())
    if agent_id:
        q = q.filter(SocEvidenceChainModel.agent_id == agent_id)
    if governance_blocked is not None:
        q = q.filter(SocEvidenceChainModel.governance_blocked.is_(governance_blocked))
    return q.order_by(SocEvidenceChainModel.created_at.desc()).limit(max(1, min(int(limit), 500))).all()


def chain_stats(session) -> dict:
    rows = session.query(SocEvidenceChainModel.verdict, SocEvidenceChainModel.governance_blocked).all()
    by_verdict: dict[str, int] = {}
    blocked = 0
    for verdict, gb in rows:
        by_verdict[verdict or ""] = by_verdict.get(verdict or "", 0) + 1
        blocked += 1 if gb else 0
    return {"total": len(rows), "by_verdict": by_verdict, "governance_blocked": blocked}


# --------------------------------------------------------------- proposals --

def ingest_proposal(session, body: dict, *, agent_id: str | None = None) -> tuple[Optional[SocProposalModel], Any]:
    """Store one queued proposal entry. Returns ``(row, created)`` or ``(None, error)``."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    proposal = body.get("proposal")
    if not isinstance(proposal, dict):
        return None, "proposal (object) is required"
    validation = body.get("validation") if isinstance(body.get("validation"), dict) else {}
    integrity_hash = str(body.get("integrity_hash") or "").lower()
    if not _hash_ok(integrity_hash):
        return None, "integrity_hash must be a 64-hex sha256"
    prev_hash = str(body.get("prev_hash") or "").lower() or None
    if prev_hash is not None and not _hash_ok(prev_hash):
        return None, "prev_hash must be a 64-hex sha256"
    status = _s(body.get("status") or "pending_hitl", 32).lower()
    if status not in PROPOSAL_STATUSES:
        return None, f"status must be one of {PROPOSAL_STATUSES}"

    existing = session.query(SocProposalModel).filter(
        SocProposalModel.integrity_hash == integrity_hash
    ).first()
    if existing is not None:
        return existing, False

    passed = validation.get("passed", validation.get("ok"))
    proposal_text, _ = _json_text(proposal, PROPOSAL_JSON_CAP)
    validation_text, _ = _json_text(validation, PROPOSAL_JSON_CAP)
    row = SocProposalModel(
        integrity_hash=integrity_hash,
        prev_hash=prev_hash,
        agent_id=_s(agent_id or body.get("agent_id"), 128) or None,
        agent_name=_s(body.get("agent_name"), 255),
        bu=_s(body.get("bu"), 64),
        proposal_id=_s(proposal.get("id") or proposal.get("proposal_id"), 128),
        title=_s(proposal.get("title") or proposal.get("summary") or proposal.get("description"), 512),
        target=_s(proposal.get("target") or proposal.get("component") or proposal.get("file"), 255),
        status=status,
        validation_passed=None if passed is None else bool(passed),
        proposal_json=proposal_text,
        validation_json=validation_text,
        source=_s(body.get("source") or "aegis", 32),
    )
    session.add(row)
    session.flush()
    return row, True


def list_proposals(session, *, status: str | None = None, limit: int = 100) -> list[SocProposalModel]:
    q = session.query(SocProposalModel)
    if status:
        q = q.filter(SocProposalModel.status == status.lower())
    return q.order_by(SocProposalModel.created_at.desc()).limit(max(1, min(int(limit), 500))).all()


def decide_proposal(session, proposal_row_id: str, *, decision: str, decided_by: str,
                    role: str = "", rationale: str = "") -> tuple[Optional[SocProposalModel], Any]:
    """Accept or reject a proposal; writes the audit row. Returns ``(row, None)`` or ``(None, error)``."""
    decision = (decision or "").lower()
    if decision not in ("accepted", "rejected"):
        return None, "decision must be accepted|rejected"
    row = session.get(SocProposalModel, proposal_row_id)
    if row is None:
        return None, "not found"
    if row.status not in ("pending_hitl",):
        return None, f"proposal already {row.status}"
    rationale = _s(rationale, 500).strip()
    row.status = decision
    row.decided_by = _s(decided_by, 255)
    row.decided_at = datetime.utcnow()
    row.rationale = rationale
    session.add(AuditModel(
        agent_id=row.agent_id,
        tool_name=TOOL_PROPOSAL_ACCEPTED if decision == "accepted" else TOOL_PROPOSAL_REJECTED,
        bu=row.bu or "",
        user_role=_s(role, 32),
        allowed=decision == "accepted",
        reason=(f"Meta-agent proposal {row.proposal_id or row.id} {decision} by {decided_by}; "
                f"rationale: {rationale or '(none provided)'}")[:2000],
        query_text=_s(decided_by, 2000),
        response_summary=_s(f"{row.title} | target={row.target} | validation_passed={row.validation_passed}", 2000),
        args_json=json.dumps({
            "proposal_row_id": row.id, "proposal_id": row.proposal_id, "decision": decision,
            "decided_by": decided_by, "role": role, "rationale": rationale,
            "integrity_hash": row.integrity_hash,
        }, default=str),
        span_type=SPAN_TYPE,
    ))
    session.flush()
    return row, None


# ------------------------------------------------------------ rule feed --

def accepted_rules(session, *, limit: int = 500) -> dict:
    """The self-evolving loop's "definitions" feed (roadmap 3.1).

    Every proposal a human accepted (``SOC_PROPOSAL_ACCEPTED`` audit row
    behind it) becomes one rule the agents pull and apply at runtime.
    ``version`` changes whenever the accepted set changes, so agents can
    poll cheaply.
    """
    import hashlib
    rows = (session.query(SocProposalModel)
            .filter(SocProposalModel.status.in_(("accepted", "applied")))
            .order_by(SocProposalModel.decided_at.asc(), SocProposalModel.created_at.asc())
            .limit(max(1, min(int(limit), 2000))).all())
    rules = []
    digest = hashlib.sha256()
    for r in rows:
        try:
            proposal = json.loads(r.proposal_json or "{}")
        except Exception:  # noqa: BLE001
            proposal = {}
        rule = {
            "id": r.id,
            "proposal_id": r.proposal_id,
            "integrity_hash": r.integrity_hash,
            "change_type": str(proposal.get("change_type", "")),
            "target_module": str(proposal.get("target_module", "")),
            "change": proposal.get("change") if isinstance(proposal.get("change"), dict) else {},
            "title": r.title,
            "rationale": str(proposal.get("rationale", ""))[:500],
            "evidence_case_ids": proposal.get("evidence_case_ids") or [],
            "status": r.status,
            "decided_by": r.decided_by,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "decision_rationale": r.rationale,
        }
        rules.append(rule)
        digest.update(f"{r.id}:{r.status}:{r.integrity_hash}".encode())
    return {"version": digest.hexdigest()[:16] if rules else "empty", "count": len(rules), "rules": rules}



# ------------------------------------------------------------------ dataset --

DATASET_PAGE_MAX = 500
_HITL_SPAN_TYPE = "hitl_approval"


def _parse_cursor(cursor: Optional[str]) -> tuple[Optional[datetime], str]:
    """``"<created_at iso>|<row id>"`` → keyset tuple; malformed → start from the beginning."""
    if not cursor:
        return None, ""
    ts, _, rid = str(cursor).partition("|")
    dt = _dt(ts)
    if dt is None:
        return None, ""
    return dt, rid


def _cursor_for(row: SocEvidenceChainModel) -> str:
    return f"{(row.created_at or datetime.min).isoformat()}|{row.id}"


def _hitl_decisions_for(session, chains: list[SocEvidenceChainModel]) -> dict[str, list[dict]]:
    """Analyst approve/reject decisions per alert id, joined to their audit rows (role + rationale)."""
    alert_ids = {r.alert_id for r in chains if r.alert_id}
    if not alert_ids:
        return {}
    approvals = (session.query(ApprovalModel)
                 .filter(ApprovalModel.args_json.like('%"source": "aegis"%'))
                 .order_by(ApprovalModel.created_at.asc()).all())
    by_alert: dict[str, list[dict]] = {}
    wanted: dict[str, dict] = {}
    for a in approvals:
        try:
            args = json.loads(a.args_json or "{}")
        except Exception:  # noqa: BLE001
            continue
        aid = str(args.get("alert_id") or "")
        if aid not in alert_ids:
            continue
        entry = {
            "approval_id": a.id,
            "action_type": str(args.get("action_type") or a.action or ""),
            "target": str(args.get("target") or "")[:256],
            "decision": {"approved": "approved", "rejected": "rejected"}.get(str(a.status or ""), "pending"),
            "decided_by": a.decided_by or "",
            "decided_by_role": "",
            "rationale": (a.reject_reason or "") if a.status == "rejected" else "",
            "corrected_verdict": (getattr(a, "corrected_verdict", "") or "") if a.status == "rejected" else "",
            "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            "integrity_hash": str(args.get("integrity_hash") or ""),
        }
        by_alert.setdefault(aid, []).append(entry)
        wanted[a.id] = entry
    if wanted:
        rows = (session.query(AuditModel)
                .filter(AuditModel.span_type == _HITL_SPAN_TYPE)
                .order_by(AuditModel.created_at.asc()).all())
        for row in rows:
            try:
                args = json.loads(row.args_json or "{}")
            except Exception:  # noqa: BLE001
                continue
            entry = wanted.get(str(args.get("approval_id") or ""))
            if entry is None:
                continue
            entry["decided_by_role"] = str(args.get("role") or row.user_role or "")
            if args.get("rationale"):
                entry["rationale"] = str(args.get("rationale"))[:500]
    return by_alert


def dataset_records(session, *, since: Optional[str] = None, cursor: Optional[str] = None,
                    limit: int = 200, include_chain: bool = True) -> dict:
    """Chains + analyst decisions for the training-set exporter (roadmap 3.2).

    Keyset-paginated on ``(created_at, id)`` ascending so an exporter can
    walk the whole table without offsets drifting under inserts; ``since``
    restricts to rows created after an ISO timestamp (incremental exports).
    """
    limit = max(1, min(int(limit), DATASET_PAGE_MAX))
    q = session.query(SocEvidenceChainModel)
    since_dt = _dt(since) if since else None
    if since_dt is not None:
        q = q.filter(SocEvidenceChainModel.created_at > since_dt)
    c_dt, c_id = _parse_cursor(cursor)
    if c_dt is not None:
        q = q.filter(or_(SocEvidenceChainModel.created_at > c_dt,
                         and_(SocEvidenceChainModel.created_at == c_dt, SocEvidenceChainModel.id > c_id)))
    rows = (q.order_by(SocEvidenceChainModel.created_at.asc(), SocEvidenceChainModel.id.asc())
            .limit(limit + 1).all())
    more = len(rows) > limit
    rows = rows[:limit]
    human = _hitl_decisions_for(session, rows)
    records = []
    for r in rows:
        decisions = [h for h in human.get(r.alert_id or "", [])
                     if not h.get("integrity_hash") or h["integrity_hash"] == r.integrity_hash]
        records.append({"chain": r.to_dict(include_chain=include_chain), "human": decisions})
    return {
        "records": records,
        "count": len(records),
        "next_cursor": _cursor_for(rows[-1]) if more and rows else None,
    }


# ----------------------------------------------------------------- receipts --

RECEIPT_STATUSES = ("applied", "dry_run", "renewed", "rolled_back", "expired", "failed", "unsupported")
RECEIPT_MODES = ("shadow", "live", "log")
RECEIPT_EVENTS = ("apply", "rollback", "expired", "renew")
RECEIPT_JSON_CAP = 32 * 1024


def _ts(v: Any) -> Optional[datetime]:
    """Epoch seconds (the agent's receipts) or ISO text → naive UTC datetime."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        try:
            return datetime.utcfromtimestamp(float(v))
        except (OverflowError, OSError, ValueError):
            return None
    return _dt(v)


def ingest_receipt(session, body: dict, *, agent_id: str | None = None) -> tuple[Optional[SocActionReceiptModel], Any]:
    """Upsert one receipt event. Returns ``(row, created)`` or ``(None, error)``."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    receipt = body.get("receipt")
    if not isinstance(receipt, dict):
        return None, "receipt (object) is required"
    receipt_id = _s(receipt.get("receipt_id"), 64)
    if not receipt_id:
        return None, "receipt.receipt_id is required"
    status = _s(receipt.get("status"), 32).lower()
    if status not in RECEIPT_STATUSES:
        return None, f"receipt.status must be one of {RECEIPT_STATUSES}"
    event = _s(body.get("event"), 32).lower() or "apply"
    if event not in RECEIPT_EVENTS:
        return None, f"event must be one of {RECEIPT_EVENTS}"
    connector = _s(receipt.get("connector"), 64)
    dry_run = bool(receipt.get("dry_run"))
    mode = _s(body.get("mode") or receipt.get("mode"), 16).lower()
    if mode not in RECEIPT_MODES:
        mode = "log" if connector == "log" else ("shadow" if dry_run else "live")
    receipt_text, _ = _json_text(receipt, RECEIPT_JSON_CAP)

    row = session.query(SocActionReceiptModel).filter(SocActionReceiptModel.receipt_id == receipt_id).first()
    created = row is None
    if created:
        row = SocActionReceiptModel(
            receipt_id=receipt_id, agent_id=agent_id, agent_name=_s(body.get("agent_name"), 255),
            bu=_s(body.get("bu"), 64), connector=connector, action_type=_s(receipt.get("action_type"), 64),
            target=_s(receipt.get("target"), 512), idempotency_key=_s(receipt.get("idempotency_key"), 64),
            dry_run=dry_run, mode=mode, alert_id=_s(receipt.get("alert_id"), 128),
            applied_at=_ts(receipt.get("applied_at")), source=_s(body.get("source"), 32) or "aegis", events=0,
        )
        session.add(row)
    row.status = status
    row.approver = _s(receipt.get("approver"), 255) or row.approver or ""
    row.expires_at = _ts(receipt.get("expires_at"))
    row.rolled_back_at = _ts(receipt.get("rolled_back_at"))
    row.renewals = int(receipt.get("renewals") or 0)
    row.vendor_ref = _s(receipt.get("vendor_ref"), 255)
    row.detail = _s(receipt.get("detail"), 2000)
    row.error = _s(receipt.get("error"), 2000)
    row.events = int(row.events or 0) + 1
    row.last_event = event
    row.receipt_json = receipt_text
    row.updated_at = datetime.utcnow()
    session.flush()
    return row, created


def list_receipts(session, *, since: Optional[str] = None, cursor: Optional[str] = None, limit: int = 200,
                  connector: str | None = None, action_type: str | None = None, mode: str | None = None,
                  status: str | None = None, alert_id: str | None = None) -> dict:
    """Receipts, keyset-paginated on ``(created_at, id)`` ascending (same shape as ``dataset_records``)."""
    limit = max(1, min(int(limit), DATASET_PAGE_MAX))
    q = session.query(SocActionReceiptModel)
    since_dt = _dt(since) if since else None
    if since_dt is not None:
        q = q.filter(SocActionReceiptModel.created_at > since_dt)
    if connector:
        q = q.filter(SocActionReceiptModel.connector == connector)
    if action_type:
        q = q.filter(SocActionReceiptModel.action_type == action_type)
    if mode:
        q = q.filter(SocActionReceiptModel.mode == mode.lower())
    if status:
        q = q.filter(SocActionReceiptModel.status == status.lower())
    if alert_id:
        q = q.filter(SocActionReceiptModel.alert_id == alert_id)
    c_dt, c_id = _parse_cursor(cursor)
    if c_dt is not None:
        q = q.filter(or_(SocActionReceiptModel.created_at > c_dt,
                         and_(SocActionReceiptModel.created_at == c_dt, SocActionReceiptModel.id > c_id)))
    rows = (q.order_by(SocActionReceiptModel.created_at.asc(), SocActionReceiptModel.id.asc())
            .limit(limit + 1).all())
    more = len(rows) > limit
    rows = rows[:limit]
    last = rows[-1] if rows else None
    return {
        "receipts": [r.to_dict() for r in rows],
        "count": len(rows),
        "next_cursor": f"{(last.created_at or datetime.min).isoformat()}|{last.id}" if more and last else None,
    }


def receipt_stats(session) -> dict:
    rows = session.query(SocActionReceiptModel.mode, SocActionReceiptModel.action_type,
                         SocActionReceiptModel.status).all()
    by_mode: dict[str, int] = {}
    by_action: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for mode, action, status in rows:
        by_mode[mode or ""] = by_mode.get(mode or "", 0) + 1
        by_action[action or ""] = by_action.get(action or "", 0) + 1
        by_status[status or ""] = by_status.get(status or "", 0) + 1
    return {"total": len(rows), "by_mode": by_mode, "by_action_type": by_action, "by_status": by_status}


# ── AI usage seen by the network sensor (RBI FREE-AI Rec 23 — alembic 053) ──────

AI_USAGE_STATUSES = ("registered", "approved", "unapproved", "unregistered")
AI_USAGE_BATCH_MAX = 2000


def ingest_ai_usage(session, body: dict, *, agent_id: str | None = None) -> tuple[Optional[dict], Any]:
    """Upsert a batch of discovered-AI-usage rows on (host, endpoint).

    ``body``: ``{"rows": [{host, endpoint, provider, service, kind, status, system, first_seen,
    last_seen, connections, bytes_out}], "agent_name", "bu", "source"}``. A row whose status is
    unknown, or that has no host / endpoint, is skipped and counted. AEGIS's counters are
    cumulative, so the larger value wins (a re-delivered or older batch never lowers them).
    Returns ``({"created", "updated", "skipped"}, None)`` or ``(None, error)``."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    rows = body.get("rows")
    if not isinstance(rows, list) or not rows:
        return None, "rows (non-empty list) is required"
    if len(rows) > AI_USAGE_BATCH_MAX:
        return None, f"at most {AI_USAGE_BATCH_MAX} rows per batch"
    out = {"created": 0, "updated": 0, "skipped": 0}
    for r in rows:
        host = _s(r.get("host"), 128) if isinstance(r, dict) else ""
        endpoint = _s(r.get("endpoint"), 255).lower() if isinstance(r, dict) else ""
        status = _s(r.get("status"), 16).lower() if isinstance(r, dict) else ""
        if not host or not endpoint or status not in AI_USAGE_STATUSES:
            out["skipped"] += 1
            continue
        row = (session.query(SocAiUsageModel)
               .filter(SocAiUsageModel.host == host, SocAiUsageModel.endpoint == endpoint).first())
        if row is None:
            row = SocAiUsageModel(host=host, endpoint=endpoint, agent_id=agent_id, agent_name=_s(body.get("agent_name"), 255),
                                  source=_s(body.get("source"), 32) or "aegis", connections=0, bytes_out=0)
            session.add(row)
            out["created"] += 1
        else:
            out["updated"] += 1
        row.provider = _s(r.get("provider"), 64)
        row.service = _s(r.get("service"), 128)
        row.kind = _s(r.get("kind"), 16)
        row.status = status
        row.system = _s(r.get("system"), 255)
        first, last = _ts(r.get("first_seen")), _ts(r.get("last_seen"))
        if first and (row.first_seen is None or first < row.first_seen):
            row.first_seen = first
        if last and (row.last_seen is None or last > row.last_seen):
            row.last_seen = last
        row.connections = max(int(row.connections or 0), int(r.get("connections") or 0))
        row.bytes_out = max(int(row.bytes_out or 0), int(r.get("bytes_out") or 0))
        row.updated_at = datetime.utcnow()
        session.flush()
    return out, None


def list_ai_usage(session, *, status: str | None = None, limit: int = 500) -> dict:
    """Discovered AI usage, the gaps first (unregistered, unapproved), then most recently seen."""
    limit = max(1, min(int(limit), 5000))
    q = session.query(SocAiUsageModel)
    if status:
        q = q.filter(SocAiUsageModel.status.in_([x.strip().lower() for x in status.split(",") if x.strip()]))
    rows = q.order_by(SocAiUsageModel.last_seen.desc()).limit(limit).all()
    rank = {s: i for i, s in enumerate(("unregistered", "unapproved", "registered", "approved"))}
    rows.sort(key=lambda r: rank.get(r.status or "", 9))
    by_status: dict[str, int] = {}
    hosts: dict[str, set] = {}
    for st, host in session.query(SocAiUsageModel.status, SocAiUsageModel.host).all():
        by_status[st or ""] = by_status.get(st or "", 0) + 1
        hosts.setdefault(st or "", set()).add(host)
    return {"rows": [r.to_dict() for r in rows], "count": len(rows),
            "stats": {"total": sum(by_status.values()), "by_status": by_status,
                      "hosts_outside_register": len(hosts.get("unregistered", set()) | hosts.get("unapproved", set())),
                      "hosts": len(set().union(*hosts.values())) if hosts else 0}}


# ── HITL card: async investigation context (AEGIS roadmap 2.4b) ──────────────

INVESTIGATION_CAP = 64_000


def attach_investigation(session, approval_id: str, investigation: dict) -> tuple[Optional[str], Optional[str]]:
    """Merge the AEGIS async tier's result into ``ApprovalModel.args_json['investigation']``.

    Verdict-time fields in ``args`` are never touched; the block is replaced whole on each call
    (the tier re-sends the full card as the containment timeline grows). Returns
    ``(approval status, None)`` or ``(None, error)``.
    """
    from db import ApprovalModel
    raw = json.dumps(investigation)
    if len(raw) > INVESTIGATION_CAP:
        return None, f"too large ({len(raw)} B > {INVESTIGATION_CAP} B cap)"
    a = session.get(ApprovalModel, approval_id)
    if a is None:
        return None, "not found"
    try:
        args = json.loads(a.args_json or "{}")
    except Exception:  # noqa: BLE001
        args = {}
    if not isinstance(args, dict):
        args = {"_args": args}
    args["investigation"] = investigation
    a.args_json = json.dumps(args)
    session.add(a)
    return a.status, None


# ── Governance events for the SOC (AEGIS roadmap: Q ↔ AEGIS bridge) ─────────
#
# Q watches the governed agents (rogue detectors, Q37 blocks, pause-gate); AEGIS
# watches the outside. This feed lets AEGIS consume what Q saw as *alerts*, so a
# paused LangGraph agent gets a blast radius, a containment plan and a HITL card,
# and is correlated with external traffic from the same host — instead of being
# a card on the Watch tab that nobody triages.

EVENT_KINDS = ("rogue_alert", "governance_block", "agent_paused")
_SEV_RANK = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _iso(dt: Optional[datetime]) -> str:
    return dt.isoformat() if dt else ""


def governance_events(session, *, since: Optional[str] = None, limit: int = 200,
                      min_severity: str = "MEDIUM", kinds: tuple[str, ...] = EVENT_KINDS) -> dict:
    """Union of (rogue MascotAlerts, allowed=False governance audit rows, agent pause events)
    newer than ``since`` (ISO), oldest first, as one normalised event shape. ``next_since`` is the
    newest timestamp returned — the consumer stores it as its watermark."""
    from db import AgentModel, MascotAlertModel
    since_dt = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            since_dt = None
    limit = max(1, min(int(limit), 1000))
    min_rank = _SEV_RANK.get(str(min_severity).upper(), 2)
    agents = {a.id: a for a in session.query(AgentModel).all()}
    by_code = {a.agent_code: a for a in agents.values() if a.agent_code}

    def agent_bits(aid: Optional[str]) -> dict:
        a = agents.get(aid) or by_code.get(aid)
        if a is None:
            return {"agent_id": aid or "", "agent_name": "", "agent_code": "", "framework": "", "bu": "", "endpoint": ""}
        return {"agent_id": a.id, "agent_name": a.name or "", "agent_code": a.agent_code or "", "framework": (a.framework or "").lower(),
                "bu": a.bu or "", "endpoint": a.endpoint or "", "paused": bool(a.paused_at)}

    events: list[dict] = []
    if "rogue_alert" in kinds:
        q = session.query(MascotAlertModel)
        if since_dt:
            q = q.filter(MascotAlertModel.created_at > since_dt)
        for r in q.order_by(MascotAlertModel.created_at.asc()).limit(limit).all():
            if _SEV_RANK.get(str(r.severity).upper(), 0) < min_rank:
                continue
            ctx = {}
            try:
                ctx = json.loads(r.context_json or "{}")
            except Exception:  # noqa: BLE001
                ctx = {}
            events.append({"id": f"rogue:{r.id}", "kind": "rogue_alert", "ts": _iso(r.created_at), "severity": str(r.severity).upper(),
                           "issue_type": r.issue_type, "title": r.title or "", "message": (r.message or "")[:2000],
                           "context": ctx if isinstance(ctx, dict) else {}, "acknowledged": bool(r.acknowledged_at), **agent_bits(r.agent_id)})
    if "governance_block" in kinds:
        q = session.query(AuditModel).filter(AuditModel.allowed == False)  # noqa: E712
        q = q.filter(or_(AuditModel.span_type == "governance_block", AuditModel.span_type == "tool_call"))
        if since_dt:
            q = q.filter(AuditModel.created_at > since_dt)
        for r in q.order_by(AuditModel.created_at.asc()).limit(limit).all():
            args = {}
            try:
                args = json.loads(r.args_json or "{}")
            except Exception:  # noqa: BLE001
                args = {}
            code = ""
            for tok in str(r.reason or "").replace("(", " ").replace(")", " ").split():
                if tok.startswith("ACP-") and tok[4:7].isdigit():
                    code = tok[:7]; break
            sev = "CRITICAL" if code in ("ACP-737",) or "infra" in str(r.tool_name).lower() else "HIGH"
            if _SEV_RANK[sev] < min_rank:
                continue
            events.append({"id": f"block:{r.id}", "kind": "governance_block", "ts": _iso(r.created_at), "severity": sev,
                           "control_code": code, "tool_name": r.tool_name or "", "reason": (r.reason or "")[:1000],
                           "args": args if isinstance(args, dict) else {}, "span_type": r.span_type or "", **agent_bits(r.agent_id)})
    if "agent_paused" in kinds:
        q = session.query(AgentModel).filter(AgentModel.paused_at.isnot(None))
        if since_dt:
            q = q.filter(AgentModel.paused_at > since_dt)
        for a in q.order_by(AgentModel.paused_at.asc()).limit(limit).all():
            events.append({"id": f"pause:{a.id}:{_iso(a.paused_at)}", "kind": "agent_paused", "ts": _iso(a.paused_at), "severity": "CRITICAL",
                           "reason": (a.paused_reason or "")[:1000], "paused_by": a.paused_by or "", **agent_bits(a.id)})
    events.sort(key=lambda e: e["ts"])
    events = events[:limit]
    return {"events": events, "count": len(events), "next_since": events[-1]["ts"] if events else (since or "")}


# ── Threat-intel ingest from AEGIS (KEV / NVD → advisory library) ────────────

ADVISORY_FIELDS = ("id", "category", "title", "severity", "summary", "source", "url", "acp_control", "published",
                   "affects_frameworks", "affects_mcp_servers", "cve_ids", "cvss", "epss", "kev", "ransomware")


def ingest_advisories(session, advisories: list[dict], *, source: str = "aegis_cve_feeds", ttl_days: int = 14) -> dict:
    """Upsert AEGIS-published advisories into ``threat_intel_fetched`` so the hourly threat-impact
    scan and Q's intel pulse see live KEV/NVD knowledge with ``affects_frameworks`` filled in."""
    from datetime import timedelta
    from db import ThreatIntelFetchedModel
    now = datetime.utcnow(); n_new = n_upd = n_bad = 0
    for adv in advisories[:2000]:
        if not isinstance(adv, dict) or not adv.get("id") or not adv.get("category") or not adv.get("title"):
            n_bad += 1; continue
        clean = {k: adv[k] for k in ADVISORY_FIELDS if k in adv}
        clean["severity"] = str(clean.get("severity", "MEDIUM")).upper()
        clean.setdefault("affects_frameworks", []); clean.setdefault("affects_mcp_servers", [])
        row = session.get(ThreatIntelFetchedModel, str(adv["id"])[:128])
        if row is None:
            row = ThreatIntelFetchedModel(id=str(adv["id"])[:128], source=source, severity=clean["severity"].lower()[:16],
                                          category=str(clean["category"])[:64], data_json=json.dumps(clean), fetched_at=now,
                                          expires_at=now + timedelta(days=ttl_days))
            session.add(row); n_new += 1
        else:
            row.severity = clean["severity"].lower()[:16]; row.category = str(clean["category"])[:64]
            row.data_json = json.dumps(clean); row.fetched_at = now; row.expires_at = now + timedelta(days=ttl_days); row.source = source
            n_upd += 1
    return {"created": n_new, "updated": n_upd, "rejected": n_bad}
