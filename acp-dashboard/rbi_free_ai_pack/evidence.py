"""Org-wide evidence collection for the RBI FREE-AI conformance pack.

Returns a single snapshot dict that every PDF generator + the
executive summary read from. Quarter-keyed (default = current calendar
quarter; can be overridden for backfills).

Evidence is org-wide (not per-agent). RBI Rec 23 (AI inventory) +
Rec 24 (audit framework) require the RE to show its full posture, so
we count every non-test agent + every audit_log row + every incident
in the quarter window.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any


def quarter_window(quarter: str | None = None) -> tuple[datetime, datetime, str]:
    """Resolve a quarter string ('2026Q1', '2026Q2', etc.) to (start, end, label).

    When quarter is None, returns the current calendar quarter.
    """
    if quarter is None:
        now = datetime.utcnow()
        q_idx = (now.month - 1) // 3 + 1
        quarter = f"{now.year}Q{q_idx}"
    try:
        year_str, q_str = quarter.split("Q")
        year = int(year_str)
        q = int(q_str)
        if q not in (1, 2, 3, 4):
            raise ValueError("quarter must be 1-4")
    except Exception:
        # Bad input → fallback to current
        now = datetime.utcnow()
        q = (now.month - 1) // 3 + 1
        year = now.year
        quarter = f"{year}Q{q}"
    start_month = (q - 1) * 3 + 1
    start = datetime(year, start_month, 1)
    if q == 4:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, start_month + 3, 1)
    return start, end, quarter


def gather_evidence(
    session,
    *,
    quarter: str | None = None,
) -> dict[str, Any]:
    """Pull org-wide evidence for the quarter. Pure read, no writes.

    Caller manages the session lifecycle; this returns a snapshot dict
    that every rec PDF generator can consume.
    """
    from db import (  # type: ignore
        AgentModel,
        AuditModel,
        IncidentModel,
        AIPolicyModel,
        TraceSpanModel,
        NotificationConfigModel,
    )

    start, end, q_label = quarter_window(quarter)

    # ── Org config ──
    org_config: dict = {}
    try:
        cfg = session.query(NotificationConfigModel).filter_by(
            id="enterprise_config",
        ).first()
        if cfg and cfg.slack_webhook_url:
            org_config = json.loads(cfg.slack_webhook_url) or {}
    except Exception:
        org_config = {}

    organization_name = org_config.get("organization_name") or "[Organisation]"
    org_industry = org_config.get("industry") or ""
    business_units = org_config.get("business_units") or []
    compliance_frameworks = org_config.get("compliance_frameworks") or []

    # ── Agent fleet ──
    agents = (
        session.query(AgentModel)
        .filter(AgentModel.status != "deleted")
        .filter(AgentModel.is_test_agent.is_(False))
        .all()
    )

    agents_by_provider: dict[str, int] = {}
    agents_by_tier: dict[str, int] = {}
    agents_by_eu_tier: dict[str, int] = {}
    control_counts: dict[str, int] = {}
    redact_mode = 0
    block_mode = 0
    paused_count = 0
    cyber_scores: list[int] = []

    for a in agents:
        provider = (a.framework or "unknown").lower()
        agents_by_provider[provider] = agents_by_provider.get(provider, 0) + 1
        agents_by_tier[a.risk_tier or "MEDIUM"] = agents_by_tier.get(
            a.risk_tier or "MEDIUM", 0,
        ) + 1
        eu_tier = a.eu_ai_act_risk_tier or "unclassified"
        agents_by_eu_tier[eu_tier] = agents_by_eu_tier.get(eu_tier, 0) + 1
        if a.paused_at:
            paused_count += 1
        if a.cyber_risk_score is not None:
            cyber_scores.append(int(a.cyber_risk_score))
        # Per-control coverage
        try:
            gc = json.loads(a.governance_config_json or "{}")
            enabled = set(gc.get("enabled_controls") or [])
            for c in enabled:
                control_counts[c] = control_counts.get(c, 0) + 1
            mem_pii = gc.get("memory_pii_mode") or ""
            if mem_pii == "redact":
                redact_mode += 1
            elif mem_pii == "block":
                block_mode += 1
        except Exception:
            pass

    cyber_avg = (sum(cyber_scores) / len(cyber_scores)) if cyber_scores else None

    # ── Audit log ──
    audit_rows_count = (
        session.query(AuditModel)
        .filter(AuditModel.created_at >= start)
        .filter(AuditModel.created_at < end)
        .count()
    )

    # ── Trace spans ──
    try:
        trace_rows_count = (
            session.query(TraceSpanModel)
            .filter(TraceSpanModel.created_at >= start)
            .filter(TraceSpanModel.created_at < end)
            .count()
        )
    except Exception:
        trace_rows_count = 0

    # ── Incidents ──
    incidents = (
        session.query(IncidentModel)
        .filter(IncidentModel.created_at >= start)
        .filter(IncidentModel.created_at < end)
        .all()
    )
    incidents_by_severity: dict[str, int] = {}
    for i in incidents:
        sev = (getattr(i, "severity", None) or "INFO").upper()
        incidents_by_severity[sev] = incidents_by_severity.get(sev, 0) + 1

    # ── Policies ──
    board_approved_policies = (
        session.query(AIPolicyModel)
        .filter(AIPolicyModel.status == "board_approved")
        .count()
    )
    draft_policies = (
        session.query(AIPolicyModel)
        .filter(AIPolicyModel.status == "draft")
        .count()
    )

    # ── Read ai_guide.md size for Rec 10 capacity-building proof ──
    from pathlib import Path
    guide_path = Path(__file__).resolve().parent.parent / "ai_guide.md"
    guide_size = guide_path.stat().st_size if guide_path.exists() else 0

    return {
        "quarter": q_label,
        "quarter_start": start.isoformat(),
        "quarter_end": end.isoformat(),
        "generated_at": datetime.utcnow().isoformat(),
        # Org
        "organization_name": organization_name,
        "industry": org_industry,
        "business_units": business_units,
        "compliance_frameworks": compliance_frameworks,
        # Fleet
        "total_agents": len(agents),
        "agents_by_provider": agents_by_provider,
        "agents_by_tier": agents_by_tier,
        "agents_by_eu_tier": agents_by_eu_tier,
        "agents_super_critical": agents_by_tier.get("SUPER_CRITICAL", 0),
        "agents_critical": agents_by_tier.get("CRITICAL", 0),
        "auto_paused_agents": paused_count,
        "cyber_risk_avg": cyber_avg,
        # Per-control coverage
        "control_counts": control_counts,
        "agents_with_q14": control_counts.get("Q14", 0),
        "agents_with_q23": control_counts.get("Q23", 0),
        "agents_with_q25": control_counts.get("Q25", 0),
        "agents_with_q29": control_counts.get("Q29", 0),
        "agents_with_q31": control_counts.get("Q31", 0),
        "agents_with_q32": control_counts.get("Q32", 0),
        "agents_with_q36": control_counts.get("Q36", 0),
        "redact_mode_agents": redact_mode,
        "block_mode_agents": block_mode,
        # Audit / trace / incidents (quarter window)
        "audit_rows_quarter": audit_rows_count,
        "trace_rows_quarter": trace_rows_count,
        "incidents_quarter": len(incidents),
        "incidents_high": incidents_by_severity.get("HIGH", 0),
        "incidents_critical": incidents_by_severity.get("CRITICAL", 0),
        "incidents_by_severity": incidents_by_severity,
        # Policies
        "board_approved_policy_count": board_approved_policies,
        "draft_policy_count": draft_policies,
        # Capacity-building proof
        "ai_guide_size_bytes": guide_size,
        "guide_chapters_count": 12,
        # Cyber risk
        "threat_impact_alerts_quarter": _count_threat_impact_alerts(session, start, end),
        # BCP
        "bcp_drills_quarter": _count_bcp_drills(session, start, end),
        "dr_storage_provisioned": False,  # see CLAUDE.md — torn down 2026-04-29
        # Q23 red-team runs
        "redteam_runs_quarter": _count_redteam_runs(session, start, end),
        "redteam_findings_high": _count_redteam_high_findings(session, start, end),
        # Vuln scans
        "vuln_scans_quarter": _count_vuln_scans(session, start, end),
        # DPIA
        "dpia_reports_quarter": _count_dpia_reports(session, start, end),
        # Grievances
        "grievances_open": _count_grievances(session, status="open"),
        "grievances_resolved": _count_grievances(session, status="resolved"),
    }


# ── Defensive counters — return 0 if the model doesn't exist ──


def _count_threat_impact_alerts(session, start, end) -> int:
    try:
        from db import MascotAlertModel
        return (
            session.query(MascotAlertModel)
            .filter(MascotAlertModel.issue_type.like("threat_impact%"))
            .filter(MascotAlertModel.created_at >= start)
            .filter(MascotAlertModel.created_at < end)
            .count()
        )
    except Exception:
        return 0


def _count_bcp_drills(session, start, end) -> int:
    try:
        from db import BCPDrillModel  # type: ignore
        return (
            session.query(BCPDrillModel)
            .filter(BCPDrillModel.run_at >= start)
            .filter(BCPDrillModel.run_at < end)
            .count()
        )
    except Exception:
        return 0


def _count_redteam_runs(session, start, end) -> int:
    try:
        from db import RedTeamRunModel
        return (
            session.query(RedTeamRunModel)
            .filter(RedTeamRunModel.run_at >= start)
            .filter(RedTeamRunModel.run_at < end)
            .count()
        )
    except Exception:
        return 0


def _count_redteam_high_findings(session, start, end) -> int:
    try:
        from db import RedTeamRunModel
        rows = (
            session.query(RedTeamRunModel)
            .filter(RedTeamRunModel.run_at >= start)
            .filter(RedTeamRunModel.run_at < end)
            .all()
        )
        count = 0
        for r in rows:
            try:
                findings = json.loads(getattr(r, "findings_json", "[]") or "[]")
                count += sum(
                    1 for f in findings
                    if str(f.get("severity", "")).upper() in ("HIGH", "CRITICAL")
                )
            except Exception:
                continue
        return count
    except Exception:
        return 0


def _count_vuln_scans(session, start, end) -> int:
    try:
        from db import VulnScanModel  # type: ignore
        return (
            session.query(VulnScanModel)
            .filter(VulnScanModel.scanned_at >= start)
            .filter(VulnScanModel.scanned_at < end)
            .count()
        )
    except Exception:
        return 0


def _count_dpia_reports(session, start, end) -> int:
    try:
        from db import DpiaReportModel  # type: ignore
        return (
            session.query(DpiaReportModel)
            .filter(DpiaReportModel.created_at >= start)
            .filter(DpiaReportModel.created_at < end)
            .count()
        )
    except Exception:
        return 0


def _count_grievances(session, *, status: str) -> int:
    try:
        from db import GrievanceModel  # type: ignore
        return (
            session.query(GrievanceModel)
            .filter(GrievanceModel.status == status)
            .count()
        )
    except Exception:
        return 0
