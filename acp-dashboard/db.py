"""ACP Dashboard Database — SQLAlchemy ORM models + persistent AgentStore.

PostgreSQL only — no SQLite fallback. Set ACP_DATABASE_URL or use default RDS.

Supported:
  - AWS RDS PostgreSQL (default production)
  - Azure PostgreSQL Flexible Server
  - Docker PostgreSQL (docker-compose)
  - On-prem PostgreSQL (air-gapped)

Set: ACP_DATABASE_URL=postgresql://user:pass@host:5432/acp_dashboard
"""

from __future__ import annotations

import json
import logging
import os
import time
import threading
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Float, Integer, LargeBinary, String, Text,
    UniqueConstraint, create_engine, func, text,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger("acp.dashboard.db")


class Base(DeclarativeBase):
    pass


# ── Models ──────────────────────────────────────────────

class PlatformSetting(Base):
    """Key-value store for platform-wide settings (e.g. license key).
    Persists across container restarts — used when env vars are not set."""
    __tablename__ = "platform_settings"

    key = Column(String(128), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class AgentModel(Base):
    __tablename__ = "agents"

    id = Column(String(64), primary_key=True)
    agent_code = Column(String(32), unique=True, index=True, nullable=True)  # User-chosen unique identifier (e.g., NAV-01)
    name = Column(String(255), nullable=False, index=True)
    bu = Column(String(64), index=True)
    framework = Column(String(64))
    endpoint = Column(String(512))

    # Governance config (stored as JSON string)
    max_iterations = Column(Integer, default=15)
    cost_budget = Column(Float, default=1.0)
    token_budget = Column(Integer, default=50000)
    autonomy_tier = Column(String(16), default="TIER_2")
    require_approval = Column(Boolean, default=True)
    webhook_url = Column(String(512), default="")
    approval_timeout_hrs = Column(Integer, default=24)
    policies_json = Column(Text, default="[]")  # JSON array
    governance_config_json = Column(Text, default="{}")  # Full 35-control config
    linked_template_id = Column(String(32), nullable=True, index=True)  # Links to governance_templates.id

    # Workflow
    is_workflow = Column(Boolean, default=False)
    sub_agents_json = Column(Text, default="[]")  # JSON array
    workflow_edges_json = Column(Text, default="[]")  # [{source, target, type}]

    # Live metrics
    status = Column(String(16), default="idle", index=True)
    iterations = Column(Integer, default=0)
    cost_usd = Column(Float, default=0)
    tool_calls = Column(Integer, default=0)
    override_rate = Column(Float, default=0)
    accuracy = Column(Float, default=0)
    pending_approvals = Column(Integer, default=0)
    last_heartbeat = Column(DateTime, nullable=True)

    # v59.5: auto-pause state — NULL = active. Set by the threat-impact
    # detector when a CRITICAL advisory matches AND ACP_THREAT_AUTO_PAUSE=1,
    # OR by an operator from the unpause endpoint (clears these to NULL).
    # Heartbeat + audit-batch endpoints return 423 Locked when paused_at is
    # not NULL so the SDK stops doing real LLM work.
    paused_at = Column(DateTime, nullable=True)
    paused_reason = Column(Text, nullable=True)
    paused_by = Column(String(64), nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Sandbox isolation — test agents are hidden from production views by
    # default. Simulation page opts in via ?include_test=true.
    is_test_agent = Column(Boolean, default=False, nullable=False, index=True)

    # Canary scheduler — per-agent opt-in for the in-container APScheduler
    # that auto-discovers registered agents and rotates through them per
    # framework. `last_canary_at` is the rotation cursor; NULL means this
    # agent has never been canaried and should be picked first.
    canary_enabled = Column(Boolean, default=True, nullable=False, index=True)
    last_canary_at = Column(DateTime, nullable=True)

    # v46 Rec 24 — risk tier drives audit cadence + third-party audit gating.
    # LOW = annual internal audit; MEDIUM = semi-annual; HIGH = quarterly;
    # CRITICAL = monthly + mandatory external third-party audit.
    risk_tier = Column(String(16), default="MEDIUM", nullable=False, index=True)
    risk_tier_rationale = Column(Text, default="")

    # Cyber Risk Score — Phase 1 of Cyber Risk dashboard. Real-time 0-100
    # blended from 8 runtime signals (autonomy×blast, injection 24h, PII,
    # MCP trust, drift, cost, hallucination, untrusted deps). Distinct from
    # `risk_tier` above which is audit cadence. NULL = not yet computed.
    cyber_risk_score = Column(Integer, nullable=True, index=True)
    cyber_risk_score_updated_at = Column(DateTime, nullable=True)
    cyber_risk_components_json = Column(Text, nullable=True)

    # EU AI Act classification (Sprint 1 of the EU AI Act Compliance Pack).
    # Tier set by the onboarding wizard (or retroactively classified). NULL =
    # not yet classified — we only enforce the obligations for non-null tiers.
    # See acp-dashboard/eu_ai_act.py for the tier vocabulary + wizard logic.
    eu_ai_act_risk_tier = Column(String(32), nullable=True, index=True)
    eu_ai_act_classification_json = Column(Text, nullable=True)

    @property
    def policies(self) -> list:
        try:
            return json.loads(self.policies_json) if self.policies_json else []
        except Exception:
            return []

    @policies.setter
    def policies(self, val: list):
        self.policies_json = json.dumps(val)

    @property
    def sub_agents(self) -> list:
        try:
            return json.loads(self.sub_agents_json) if self.sub_agents_json else []
        except Exception:
            return []

    @sub_agents.setter
    def sub_agents(self, val: list):
        self.sub_agents_json = json.dumps(val)

    @property
    def workflow_edges(self) -> list:
        try:
            return json.loads(self.workflow_edges_json) if self.workflow_edges_json else []
        except Exception:
            return []

    @workflow_edges.setter
    def workflow_edges(self, val: list):
        self.workflow_edges_json = json.dumps(val)

    @property
    def governance_config(self) -> dict:
        try:
            return json.loads(self.governance_config_json) if self.governance_config_json else {}
        except Exception:
            return {}

    @governance_config.setter
    def governance_config(self, val: dict):
        self.governance_config_json = json.dumps(val)

    def to_dict(self) -> dict:
        # Compute risk rating from cost utilization and override rate
        utilization = (self.cost_usd / self.cost_budget * 100) if self.cost_budget else 0
        override = (self.override_rate or 0) * 100
        if utilization > 150 or override > 30:
            risk = "CRITICAL"
        elif utilization > 80 or override > 15:
            risk = "HIGH"
        elif utilization > 50 or override > 5:
            risk = "MEDIUM"
        else:
            risk = "LOW"

        return {
            "id": self.id, "agent_code": self.agent_code or "", "name": self.name, "bu": self.bu,
            "framework": self.framework, "endpoint": self.endpoint,
            "version": getattr(self, "agent_version", None) or "1.0.0",
            "tier": self.autonomy_tier or "TIER_2",
            "risk": risk,
            "max_iterations": self.max_iterations, "cost_budget": self.cost_budget,
            "token_budget": self.token_budget, "autonomy_tier": self.autonomy_tier,
            "require_approval": self.require_approval, "webhook_url": self.webhook_url,
            "approval_timeout_hrs": self.approval_timeout_hrs,
            "policies": self.policies, "governance_config": self.governance_config,
            "linked_template_id": self.linked_template_id,
            "is_workflow": self.is_workflow, "sub_agents": self.sub_agents, "workflow_edges": self.workflow_edges,
            "status": self.status, "iterations": self.iterations,
            "cost_usd": self.cost_usd, "tool_calls": self.tool_calls,
            "override_rate": self.override_rate, "accuracy": self.accuracy,
            "pending_approvals": self.pending_approvals,
            "last_heartbeat": self.last_heartbeat.timestamp() if self.last_heartbeat else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "is_test_agent": bool(self.is_test_agent),
            "canary_enabled": bool(self.canary_enabled),
            "last_canary_at": self.last_canary_at.isoformat() if self.last_canary_at else None,
            "cyber_risk_score": self.cyber_risk_score,
            "cyber_risk_score_updated_at": (
                self.cyber_risk_score_updated_at.isoformat()
                if self.cyber_risk_score_updated_at else None
            ),
            "cyber_risk_components": (
                json.loads(self.cyber_risk_components_json)
                if self.cyber_risk_components_json else None
            ),
        }


class CyberRiskHistoryModel(Base):
    """One row per Cyber Risk Score recompute. Powers the trend sparkline.

    Recomputes happen every 5 min via APScheduler (see app.py). Retention
    is 90 days; pruning runs daily as part of the same scheduled job.
    """
    __tablename__ = "cyber_risk_history"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    agent_id = Column(String(64), nullable=False, index=True)
    score = Column(Integer, nullable=False)
    components_json = Column(Text, nullable=False, default="{}")
    computed_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)

    @property
    def components(self) -> dict:
        try:
            return json.loads(self.components_json) if self.components_json else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "score": self.score,
            "components": self.components,
            "computed_at": self.computed_at.isoformat() if self.computed_at else None,
        }


class ThreatDetectionModel(Base):
    """Rule-engine output (Phase 3). Populated by threat_detection.py
    every 60s; UI consumes via /api/cyber-risk/detections."""
    __tablename__ = "threat_detections"

    id = Column(String(64), primary_key=True, default=lambda: f"DET-{uuid.uuid4().hex[:10]}")
    rule_id = Column(String(64), nullable=False, index=True)
    agent_id = Column(String(64), nullable=False, index=True)
    agent_name = Column(String(255), default="")
    severity = Column(String(8), default="P3", index=True)
    atlas_technique = Column(String(32), default="", index=True)
    title = Column(String(512), default="")
    evidence_json = Column(Text, default="{}")
    status = Column(String(16), default="open", index=True)  # open|triaged|dismissed|promoted
    incident_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    dedup_signature = Column(String(128), nullable=True, index=True)

    @property
    def evidence(self) -> dict:
        try:
            return json.loads(self.evidence_json) if self.evidence_json else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id, "rule_id": self.rule_id,
            "agent_id": self.agent_id, "agent_name": self.agent_name,
            "severity": self.severity, "atlas_technique": self.atlas_technique,
            "title": self.title, "evidence": self.evidence,
            "status": self.status, "incident_id": self.incident_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PlaybookTemplateModel(Base):
    """Cyber-IR playbook library (Phase 4). Seeded from
    seed/cyber_playbooks.json. Linked from incidents.playbook_template_id."""
    __tablename__ = "playbook_templates"

    id = Column(String(64), primary_key=True, default=lambda: f"PB-{uuid.uuid4().hex[:8]}")
    slug = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    atlas_technique = Column(String(32), default="")
    severity_default = Column(String(8), default="P3")
    description = Column(Text, default="")
    steps_json = Column(Text, default="[]")
    auto_actions_json = Column(Text, default="[]")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    @property
    def steps(self) -> list:
        try:
            return json.loads(self.steps_json) if self.steps_json else []
        except Exception:
            return []

    @property
    def auto_actions(self) -> list:
        try:
            return json.loads(self.auto_actions_json) if self.auto_actions_json else []
        except Exception:
            return []

    def to_dict(self) -> dict:
        return {
            "id": self.id, "slug": self.slug, "name": self.name,
            "atlas_technique": self.atlas_technique,
            "severity_default": self.severity_default,
            "description": self.description,
            "steps": self.steps, "auto_actions": self.auto_actions,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class GovernanceTemplateModel(Base):
    __tablename__ = "governance_templates"

    id = Column(String(32), primary_key=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, default="")
    category = Column(String(64), default="custom")
    config_json = Column(Text, nullable=False, default="{}")
    is_builtin = Column(Boolean, default=False)
    created_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def config(self) -> dict:
        try:
            return json.loads(self.config_json) if self.config_json else {}
        except Exception:
            return {}

    @config.setter
    def config(self, val: dict):
        self.config_json = json.dumps(val)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "category": self.category, "config": self.config,
            "is_builtin": self.is_builtin, "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class OnboardingRequestModel(Base):
    __tablename__ = "onboarding_requests"

    id = Column(String(32), primary_key=True)
    status = Column(String(32), default="DRAFT", index=True)
    # DRAFT → PENDING_BU_REVIEW → PENDING_CIO_APPROVAL → APPROVED
    #   → SANDBOX_VERIFYING
    #     ├─ source_type=github  → (PR_OPEN | SANDBOX_FAILED | PR_CREATE_FAILED)
    #     └─ source_type=zip     → (PATCH_READY | SANDBOX_FAILED | APPLY_FAILED)
    #   → ACTIVE / AWAITING_SETUP / REJECTED
    # PR_OPEN and PATCH_READY are terminal for v1. PR_OPEN flips agent to
    # ACTIVE on PR open (merge webhook is v2); PATCH_READY waits for the
    # customer to click "I've applied this" before flipping ACTIVE.
    # SANDBOX_FAILED leaves nothing on the customer's repo; PR_CREATE_FAILED
    # retains the apply branch in temp dir for retry.

    # Submitter
    submitted_by = Column(String(255), index=True)
    submitted_at = Column(DateTime, nullable=True)

    # Organization
    bu_name = Column(String(128), index=True)
    process_name = Column(String(128))
    subprocess_name = Column(String(128))

    # Agent
    agent_code = Column(String(32))
    agent_name = Column(String(255))
    agent_description = Column(Text, default="")
    framework = Column(String(64))
    repo_url = Column(String(512), default="")
    endpoint = Column(String(512), default="")

    # Risk
    risk_level = Column(String(16), default="MEDIUM")  # LOW/MEDIUM/HIGH/CRITICAL
    risk_justification = Column(Text, default="")

    # Config
    template_id = Column(String(32), nullable=True)
    governance_config_json = Column(Text, default="{}")
    sub_agents_json = Column(Text, default="[]")
    workflow_edges_json = Column(Text, default="[]")

    # Git provider
    git_provider = Column(String(32), default="")  # github/gitlab/azure_devops/codecommit
    git_branch = Column(String(128), default="main")
    git_token_encrypted = Column(Text, default="")  # AES-256 encrypted

    # ACP Scanner
    scan_report_json = Column(Text, default="{}")
    scan_status = Column(String(32), default="")  # pending/scanning/completed/failed
    scan_error = Column(Text, default="")
    setup_instructions = Column(Text, default="")

    # Vulnerability Scanner (AEGIS)
    vuln_report_json = Column(Text, default="[]")
    vuln_summary_json = Column(Text, default="{}")
    vuln_pdf_path = Column(Text, default="")
    vuln_pdf_data = Column(LargeBinary, nullable=True)  # PDF stored in DB for persistence
    vuln_scan_status = Column(String(32), default="")  # pending/scanning/completed/failed

    # Budget & Criticality
    criticality = Column(String(16), default="STANDARD")  # STANDARD/HIGH/CRITICAL/SUPER_CRITICAL
    workflow_budget_usd = Column(Float, default=50.0)
    per_million_tokens_usd = Column(Float, default=3.0)
    budget_extendable = Column(Boolean, default=True)
    budget_extension_limit_usd = Column(Float, default=200.0)

    # BU Review (Level 1)
    bu_reviewer = Column(String(255), nullable=True)
    bu_review_at = Column(DateTime, nullable=True)
    bu_comments = Column(Text, default="")

    # CIO Review (Level 2)
    cio_reviewer = Column(String(255), nullable=True)
    cio_review_at = Column(DateTime, nullable=True)
    cio_comments = Column(Text, default="")

    # Apply & Push
    applied_branch = Column(String(255), nullable=True)  # Branch where governed code was pushed
    pr_url = Column(String(512), nullable=True)  # PR opened against the customer's repo

    # Sandbox-verify-then-PR pipeline (v60)
    pipeline_run_id = Column(String(64), nullable=True)  # FK soft-link to sandbox_test_runs.id
    last_error = Column(Text, default="")  # surfaced to dashboard on SANDBOX_FAILED / PR_CREATE_FAILED

    # v60.1 — zip-upload onboarding path (for customers who can't / won't
    # share a GitHub PAT: regulated buyers, SAML-gated GHE, air-gapped).
    # source_type discriminates which onboarding flow this request used.
    source_type = Column(String(16), default="github")  # "github" | "zip"
    uploaded_code_zip = Column(LargeBinary, nullable=True)  # original zip the developer uploaded
    uploaded_code_filename = Column(String(256), nullable=True)
    patched_bundle_data = Column(LargeBinary, nullable=True)  # downloadable patch bundle
    patched_bundle_filename = Column(String(256), nullable=True)
    applied_confirmed_at = Column(DateTime, nullable=True)  # set by "I've applied this" click

    # Result
    agent_id = Column(String(64), nullable=True)  # Created after approval

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def governance_config(self) -> dict:
        try:
            return json.loads(self.governance_config_json) if self.governance_config_json else {}
        except Exception:
            return {}

    @property
    def sub_agents(self) -> list:
        try:
            return json.loads(self.sub_agents_json) if self.sub_agents_json else []
        except Exception:
            return []

    @property
    def scan_report(self) -> dict:
        try:
            return json.loads(self.scan_report_json) if self.scan_report_json else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id, "status": self.status,
            "submitted_by": self.submitted_by,
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
            "bu_name": self.bu_name, "process_name": self.process_name,
            "subprocess_name": self.subprocess_name,
            "agent_code": self.agent_code, "agent_name": self.agent_name,
            "agent_description": self.agent_description,
            "framework": self.framework, "repo_url": self.repo_url,
            "endpoint": self.endpoint,
            "git_provider": self.git_provider, "git_branch": self.git_branch,
            "scan_status": self.scan_status, "scan_error": self.scan_error,
            "vuln_summary": json.loads(self.vuln_summary_json) if self.vuln_summary_json and self.vuln_summary_json != '{}' else {},
            "vuln_findings_count": len(json.loads(self.vuln_report_json)) if self.vuln_report_json and self.vuln_report_json != '[]' else 0,
            "vuln_scan_status": self.vuln_scan_status, "vuln_pdf_path": self.vuln_pdf_path,
            "criticality": self.criticality,
            "workflow_budget_usd": self.workflow_budget_usd,
            "per_million_tokens_usd": self.per_million_tokens_usd,
            "budget_extendable": self.budget_extendable,
            "budget_extension_limit_usd": self.budget_extension_limit_usd,
            "risk_level": self.risk_level, "risk_justification": self.risk_justification,
            "template_id": self.template_id,
            "governance_config": self.governance_config,
            "sub_agents": self.sub_agents,
            "scan_report": self.scan_report,
            "setup_instructions": self.setup_instructions,
            "bu_reviewer": self.bu_reviewer,
            "bu_review_at": self.bu_review_at.isoformat() if self.bu_review_at else None,
            "bu_comments": self.bu_comments,
            "cio_reviewer": self.cio_reviewer,
            "cio_review_at": self.cio_review_at.isoformat() if self.cio_review_at else None,
            "cio_comments": self.cio_comments,
            "agent_id": self.agent_id,
            "applied_branch": self.applied_branch,
            "pr_url": self.pr_url,
            "pipeline_run_id": self.pipeline_run_id,
            "last_error": self.last_error,
            "source_type": self.source_type or "github",
            "uploaded_code_filename": self.uploaded_code_filename,
            "patched_bundle_filename": self.patched_bundle_filename,
            # bytes columns (uploaded_code_zip / patched_bundle_data) are NOT
            # serialized — they go through dedicated streaming endpoints
            "has_patched_bundle": bool(self.patched_bundle_data),
            "applied_confirmed_at": self.applied_confirmed_at.isoformat() if self.applied_confirmed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class OnboardingAuditTrailModel(Base):
    """Immutable audit log for onboarding requests. Never updated or deleted."""
    __tablename__ = "onboarding_audit_trail"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String(32), index=True, nullable=False)
    action = Column(String(64), nullable=False)  # SUBMITTED/SCANNED/BU_APPROVED/BU_REJECTED/CIO_APPROVED/CIO_REJECTED/APPLIED/REGISTERED/BUDGET_EXTENDED
    # v58.5 — defaults at app layer so a forgotten kwarg lands a
    # readable sentinel instead of NULL. Schema-level NOT NULL flip is
    # deferred to v59 (needs a backfill migration; live row count is
    # tiny but the change-control template should match other audit
    # tables).
    actor_email = Column(String(255), default="<system>")
    actor_role = Column(String(32), default="system")  # developer/bu_head/cio/system
    actor_provider = Column(String(32), default="system")  # google/microsoft/saml/local
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    details_json = Column(Text, default="{}")  # Full snapshot of request state
    comments = Column(Text, default="")
    ip_address = Column(String(45), default="")
    metadata_json = Column(Text, default="{}")  # Scan report hash, license state, etc.

    def to_dict(self) -> dict:
        return {
            "id": self.id, "request_id": self.request_id, "action": self.action,
            "actor_email": self.actor_email, "actor_role": self.actor_role,
            "actor_provider": self.actor_provider,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "comments": self.comments, "ip_address": self.ip_address,
        }


class ApprovalModel(Base):
    __tablename__ = "approvals"

    id = Column(String(64), primary_key=True)
    agent_id = Column(String(64), index=True)
    agent_name = Column(String(255))
    sub_agent_name = Column(String(255), default="")
    bu = Column(String(64), index=True)
    action = Column(String(255))
    args_json = Column(Text, default="{}")
    tier = Column(String(16))
    status = Column(String(16), default="pending", index=True)
    decided_by = Column(String(255), default="")
    decided_at = Column(DateTime, nullable=True)
    reject_reason = Column(Text, default="")
    corrected_verdict = Column(Text, default="")   # on reject: the verdict the analyst says it should have been
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent": self.agent_name, "sub_agent": self.sub_agent_name,
            "bu": self.bu, "action": self.action,
            "args": json.loads(self.args_json) if self.args_json else {},
            "tier": self.tier, "status": self.status,
            "decided_by": self.decided_by, "decided_at": self.decided_at,
            "reject_reason": self.reject_reason,
            "corrected_verdict": self.corrected_verdict or "",
            "requested_at": self.created_at.timestamp() if self.created_at else time.time(),
        }


class AuditModel(Base):
    __tablename__ = "audit_log"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    agent_id = Column(String(64), index=True)
    tool_name = Column(String(255))
    bu = Column(String(64), index=True)
    user_role = Column(String(32))
    allowed = Column(Boolean)
    reason = Column(Text, default="")
    query_text = Column(Text, default="")
    response_summary = Column(Text, default="")
    args_json = Column(Text, default="{}")
    cost_usd = Column(Float, default=0)
    tokens = Column(Integer, default=0)
    span_type = Column(String(32), default="tool_call", index=True)
    framework = Column(String(32), default="", index=True)
    duration_ms = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # Sandbox isolation — when non-null, this audit row was written as a
    # side-effect of the referenced sandbox_test_runs.id and is excluded
    # from production Audit views by default.
    sandbox_run_id = Column(String(64), nullable=True, index=True)
    # ── B10 — RSA-signed hash chain (audit_chain.py + alembic 037). ──
    # Set automatically by the SQLAlchemy before_flush listener installed
    # at startup; existing 20+ call sites don't need to change. Verify via
    # GET /api/audit/verify or the CLI tool. NULL only on legacy rows
    # written before the migration ran.
    prev_hash = Column(String(64), nullable=True)
    row_hash = Column(String(64), nullable=True)
    chain_partition = Column(String(128), nullable=True, index=True)
    checkpoint_signature = Column(Text, nullable=True)
    checkpoint_key_fp = Column(String(64), nullable=True)


class SandboxTestRunModel(Base):
    """One row per sandbox run — fires on CIO approve + wires into _apply_and_push.
    Each run clones the agent's acp/govern-{code} branch, builds a container,
    executes the probe library, and reports pass/fail per control.
    """
    __tablename__ = "sandbox_test_runs"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    agent_id = Column(String(64), index=True)
    agent_code = Column(String(32), index=True)
    branch = Column(String(128), default="")
    commit_sha = Column(String(64), default="")
    image_tag = Column(String(128), default="")
    status = Column(String(16), default="pending", index=True)  # pending/running/completed/failed
    trigger_reason = Column(String(64), default="cio_approve")
    total_probes = Column(Integer, default=0)
    passed_probes = Column(Integer, default=0)
    failed_probes = Column(Integer, default=0)
    skipped_probes = Column(Integer, default=0)
    error = Column(Text, default="")
    log_excerpt = Column(Text, default="")
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


class SandboxProbeResultModel(Base):
    """One row per probe within a sandbox run.

    control_id: e.g. Q1, Q29. probe_name: the specific probe (e.g. "loop_guard_blow").
    expected/observed are free-text for quick dashboard display.
    evidence_json holds the structured event trace captured during the probe.
    """
    __tablename__ = "sandbox_probe_results"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    run_id = Column(String(64), index=True)
    control_id = Column(String(32), index=True)  # widened from 8 — "CUSTOMER_PYTEST" sentinel needs the room
    probe_name = Column(String(128))
    status = Column(String(16), default="pending")  # pending/running/pass/fail/skipped/timeout
    expected = Column(Text, default="")
    observed = Column(Text, default="")
    evidence_json = Column(Text, default="{}")
    duration_ms = Column(Integer, default=0)
    # "acp" for the 30-probe library; "customer_pytest" for tests sourced from
    # the customer's own pytest suite during sandbox-verify-then-PR. NULL on
    # legacy rows written before alembic 038.
    probe_kind = Column(String(32), nullable=True, default="acp")
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


class DpiaReportModel(Base):
    """Data Protection Impact Assessment — GDPR Article 35.

    One row per DPIA. `form_json` is the full wizard state (sections 1-5
    from frontend/src/pages/DPIA.tsx). Once finalised + exported, the
    generated PDF is signed by report_signer and its sha256 stored here
    so a regulator can cross-verify via /api/reports/verify.
    """
    __tablename__ = "dpia_reports"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    agent_id = Column(String(64), nullable=True, index=True)
    bu = Column(String(128), default="")
    system_name = Column(String(255), default="")
    status = Column(String(32), default="draft", index=True)  # draft|final
    form_json = Column(Text, default="{}")
    dpo_decision = Column(String(32), default="")
    dpo_name = Column(String(255), default="")
    risk_score = Column(String(32), default="")
    pdf_sha256 = Column(String(128), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def form(self) -> dict:
        try:
            return json.loads(self.form_json) if self.form_json else {}
        except Exception:
            return {}

    @form.setter
    def form(self, val: dict):
        self.form_json = json.dumps(val, default=str)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "bu": self.bu,
            "system_name": self.system_name,
            "status": self.status,
            "form": self.form,
            "dpo_decision": self.dpo_decision,
            "dpo_name": self.dpo_name,
            "risk_score": self.risk_score,
            "pdf_sha256": self.pdf_sha256,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ReportLogModel(Base):
    """Chain-of-custody ledger for every signed report + DPIA PDF.

    Paired with acp-dashboard/report_signer.py which signs content with
    RSA-PSS-SHA512 using the license-server key. A regulator can upload
    a report to POST /api/reports/verify which cross-checks the uploaded
    sha256 against this table + re-verifies the embedded signature.
    """
    __tablename__ = "report_log"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    report_type = Column(String(64), nullable=False, index=True)
    agent_ids_json = Column(Text, default="[]")
    bu = Column(String(128), default="")
    period = Column(String(64), default="")
    generated_at = Column(DateTime, default=datetime.utcnow)
    generated_by = Column(String(255), default="")
    sha256 = Column(String(128), nullable=False, index=True)
    signature_b64 = Column(Text, default="")
    key_fingerprint = Column(String(32), default="")
    algorithm = Column(String(64), default="")
    signed = Column(Boolean, default=False, nullable=False)


class CanaryRunModel(Base):
    """One row per canary invocation — proves framework govern() is still healthy.

    Orchestrator pokes a known agent on a known framework, reads back audit/
    control rows produced during the window, and diffs against the expected
    event shape. Status is 'pass' only if every expected check is observed.
    """

    __tablename__ = "canary_runs"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    framework = Column(String(32), index=True)
    agent_id = Column(String(64), index=True)
    started_at = Column(DateTime, default=datetime.utcnow, index=True)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String(16), default="running")  # running/pass/fail
    expected_events_json = Column(Text, default="{}")
    observed_events_json = Column(Text, default="{}")
    expected_controls_json = Column(Text, default="[]")
    observed_controls_json = Column(Text, default="[]")
    error_text = Column(Text, default="")


class ApiAccessModel(Base):
    """API key access log for compliance auditing."""

    __tablename__ = "api_access_log"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    endpoint = Column(String(255), nullable=False)  # e.g. "POST /api/agents/register"
    client_ip = Column(String(64), default="")
    key_hint = Column(String(16), default="")  # Last 6 chars of API key
    status = Column(String(16), default="ok")  # ok, rejected
    agent_id = Column(String(128), default="")  # If applicable
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ActivityLogModel(Base):
    """Immutable activity log — every dashboard action tracked for CISO compliance."""

    __tablename__ = "activity_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    action = Column(String(64), nullable=False, index=True)
    resource_type = Column(String(32), nullable=False, index=True)
    resource_id = Column(String(128), default="")
    actor_email = Column(String(255), default="", index=True)
    actor_role = Column(String(32), default="")
    actor_ip = Column(String(45), default="")
    details_json = Column(Text, default="{}")
    severity = Column(String(16), default="INFO", index=True)
    bu = Column(String(64), default="")

    def to_dict(self):
        return {
            "id": self.id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "actor_email": self.actor_email,
            "actor_role": self.actor_role,
            "actor_ip": self.actor_ip,
            "details": self.details_json,
            "severity": self.severity,
            "bu": self.bu,
        }


class ReviewModel(Base):
    __tablename__ = "reviews"

    id = Column(String(64), primary_key=True)
    agent_id = Column(String(64), index=True)
    agent_name = Column(String(255))
    bu = Column(String(64), index=True)
    input_text = Column(Text)
    output_text = Column(Text)
    reasoning = Column(Text)
    confidence = Column(Float, default=0)
    feedback = Column(String(16), nullable=True)  # None, approved, overridden
    rating = Column(Integer, nullable=True)
    override_reason = Column(Text, default="")
    reviewer = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class SessionModel(Base):
    """Agent session — groups traces, decisions, and events."""

    __tablename__ = "sessions"

    id = Column(String(128), primary_key=True)
    agent_id = Column(String(128), index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(128), index=True, default="")
    status = Column(String(32), default="running")  # running, completed, failed, partial
    iterations = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)
    tokens_used = Column(Integer, default=0)
    tool_calls = Column(Integer, default=0)
    decisions_count = Column(Integer, default=0)
    override_rate = Column(Float, default=0.0)
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
    duration_sec = Column(Float, default=0.0)
    events_json = Column(Text, default="[]")  # JSON array of events

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_id": self.agent_id, "agent_name": self.agent_name,
            "bu": self.bu, "status": self.status,
            "iterations": self.iterations, "cost_usd": self.cost_usd,
            "tokens_used": self.tokens_used, "tool_calls": self.tool_calls,
            "decisions_count": self.decisions_count, "override_rate": self.override_rate,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_sec": self.duration_sec,
            "events": json.loads(self.events_json) if self.events_json else [],
        }


class EvaluationModel(Base):
    """LLM-as-judge evaluation result."""

    __tablename__ = "evaluations"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    session_id = Column(String(128), index=True, nullable=True)
    agent_id = Column(String(128), index=True, nullable=True)
    agent_name = Column(String(255), default="")
    evaluator_type = Column(String(32), default="llm_judge")  # llm_judge, human, metric
    evaluator_name = Column(String(128), default="")  # groundedness, relevance, safety
    input_text = Column(Text, default="")
    output_text = Column(Text, default="")
    score = Column(Float, default=0.0)  # 0.0 to 1.0
    passed = Column(Boolean, default=True)
    rationale = Column(Text, default="")
    metadata_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "session_id": self.session_id,
            "agent_id": self.agent_id, "agent_name": self.agent_name,
            "evaluator_type": self.evaluator_type, "evaluator_name": self.evaluator_name,
            "input_text": self.input_text[:200], "output_text": self.output_text[:200],
            "score": self.score, "passed": self.passed, "rationale": self.rationale,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class GlobalPolicyModel(Base):
    """Admin-defined global policies enforced across ALL agents."""

    __tablename__ = "global_policies"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    name = Column(String(255), nullable=False)
    description = Column(Text, default="")
    pattern_type = Column(String(32), default="regex")  # regex, keyword, sql, shell, custom
    pattern = Column(String(512), nullable=False)
    severity = Column(String(16), default="warning")  # warning, critical, block
    applies_to = Column(String(255), default="*")  # * = all tools, or comma-separated
    enabled = Column(Boolean, default=True)
    is_default = Column(Boolean, default=False)  # True = shipped with ACP, cannot delete
    category = Column(String(64), default="custom")  # sql, infra, credential, pii, code, env, business, custom
    created_by = Column(String(255), default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "pattern_type": self.pattern_type, "pattern": self.pattern,
            "severity": self.severity, "applies_to": self.applies_to,
            "enabled": self.enabled, "is_default": self.is_default,
            "category": self.category, "created_by": self.created_by,
        }


class ContentViolationModel(Base):
    """Content scanning violation records."""

    __tablename__ = "content_violations"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    agent_id = Column(String(128), index=True, nullable=True)
    agent_name = Column(String(255), default="")
    session_id = Column(String(128), nullable=True)
    tool_name = Column(String(255), default="")
    violation_type = Column(String(64), default="")  # sql, shell, pii, credential, custom
    pattern_matched = Column(String(255), default="")
    severity = Column(String(16), default="warning")
    content_snippet = Column(Text, default="")
    direction = Column(String(16), default="output")  # input or output
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_name": self.agent_name,
            "tool_name": self.tool_name, "violation_type": self.violation_type,
            "pattern_matched": self.pattern_matched, "severity": self.severity,
            "content_snippet": self.content_snippet[:100], "direction": self.direction,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class IncidentModel(Base):
    """P1-P4 severity incident records with SLA tracking."""

    __tablename__ = "incidents"

    id = Column(String(64), primary_key=True, default=lambda: f"INC-{uuid.uuid4().hex[:8]}")
    incident_type = Column(String(64), index=True)  # PII_LEAK, AGENT_KILLED, BUDGET_EXCEEDED, etc.
    severity = Column(String(4), index=True)  # P1, P2, P3, P4
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(64), default="", index=True)
    title = Column(String(512), default="")
    details = Column(Text, default="")
    status = Column(String(32), default="OPEN", index=True)  # OPEN/ACKNOWLEDGED/INVESTIGATING/RESOLVED/CLOSED
    assigned_to = Column(String(255), default="")
    sla_target_minutes = Column(Integer, default=1440)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    acknowledged_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    resolution_notes = Column(Text, default="")

    # v46 Rec 8 — graded-liability / recurrence tracking per RBI FREE-AI.
    # ``recurrence_of`` points at the earliest incident in a repeat chain so
    # ops can see at a glance which incidents are first-time vs. repeat.
    # ``remediation_status`` drives the tolerant-supervisory-stance window
    # (first-time + remediated) vs. the gross-negligence window (recurrence
    # with no remediation on the referenced prior).
    recurrence_of = Column(String(64), nullable=True, index=True)
    remediation_notes = Column(Text, default="")
    remediation_status = Column(String(32), default="none")
    # none | acknowledged | remediation_in_progress | remediated | recurrence

    def to_dict(self) -> dict:
        return {
            "id": self.id, "incident_type": self.incident_type,
            "severity": self.severity, "agent_id": self.agent_id,
            "agent_name": self.agent_name, "bu": self.bu,
            "title": self.title, "details": self.details,
            "status": self.status, "assigned_to": self.assigned_to,
            "sla_target_minutes": self.sla_target_minutes,
            "created_at": self.created_at.timestamp() if self.created_at else None,
            "acknowledged_at": self.acknowledged_at.timestamp() if self.acknowledged_at else None,
            "resolved_at": self.resolved_at.timestamp() if self.resolved_at else None,
            "resolution_notes": self.resolution_notes,
            "recurrence_of": self.recurrence_of,
            "remediation_notes": self.remediation_notes or "",
            "remediation_status": self.remediation_status or "none",
        }


class ComplaintModel(Base):
    """RBI Rec 18 — Customer complaints related to AI-driven decisions."""

    __tablename__ = "complaints"

    id = Column(String(64), primary_key=True, default=lambda: f"CMP-{uuid.uuid4().hex[:8]}")
    complaint_type = Column(String(64), index=True)  # WRONG_DECISION, PII_MISUSE, BIAS, UNFAIR_TREATMENT, OPT_OUT, OTHER
    severity = Column(String(16), default="MEDIUM")  # LOW, MEDIUM, HIGH, CRITICAL
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(64), default="", index=True)
    process_name = Column(String(128), default="")
    customer_id = Column(String(128), default="")  # Anonymized customer ref
    customer_name = Column(String(255), default="")  # Optional
    channel = Column(String(64), default="manual")  # manual, webhook, crm, email, phone
    title = Column(String(512), default="")
    description = Column(Text, default="")
    status = Column(String(32), default="OPEN", index=True)  # OPEN, INVESTIGATING, RESOLVED, CLOSED, ESCALATED
    resolution = Column(Text, default="")
    assigned_to = Column(String(255), default="")
    sla_hours = Column(Integer, default=72)  # Default 72h SLA per RBI
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    resolved_at = Column(DateTime, nullable=True)
    escalated_to_rbi = Column(Boolean, default=False)  # Escalated to regulator
    source_system = Column(String(128), default="")  # CRM ticket ID, helpdesk ref

    def to_dict(self) -> dict:
        return {
            "id": self.id, "complaint_type": self.complaint_type,
            "severity": self.severity, "agent_id": self.agent_id,
            "agent_name": self.agent_name, "bu": self.bu,
            "process_name": self.process_name,
            "customer_id": self.customer_id, "customer_name": self.customer_name,
            "channel": self.channel, "title": self.title,
            "description": self.description, "status": self.status,
            "resolution": self.resolution, "assigned_to": self.assigned_to,
            "sla_hours": self.sla_hours,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "escalated_to_rbi": self.escalated_to_rbi,
            "source_system": self.source_system,
        }


class NotificationConfigModel(Base):
    """Admin notification settings — single row, upserted."""

    __tablename__ = "notification_config"

    id = Column(String(32), primary_key=True, default="default")
    # Reused for the id="enterprise_config" row to store the full enterprise
    # config JSON — must be TEXT, was String(512) and truncated silently. See migration 050.
    slack_webhook_url = Column(Text, default="")
    teams_webhook_url = Column(String(512), default="")
    telegram_bot_token = Column(String(256), default="")
    telegram_chat_id = Column(String(128), default="")
    smtp_host = Column(String(255), default="")
    smtp_port = Column(Integer, default=587)
    smtp_user = Column(String(255), default="")
    smtp_pass = Column(String(255), default="")
    admin_email = Column(String(255), default="")
    admin_phone = Column(String(64), default="")
    cc_emails = Column(Text, default="")
    business_hours_start = Column(Integer, default=9)   # 0-23
    business_hours_end = Column(Integer, default=18)     # 0-23
    business_hours_only = Column(Boolean, default=False)
    flag_off_hours = Column(Boolean, default=True)
    critical_channels = Column(Text, default="dashboard,slack,email")  # comma-separated
    warning_channels = Column(Text, default="dashboard,slack")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "slack_webhook_url": self.slack_webhook_url,
            "teams_webhook_url": self.teams_webhook_url,
            "telegram_bot_token": self.telegram_bot_token,
            "telegram_chat_id": self.telegram_chat_id,
            "smtp_host": self.smtp_host, "smtp_port": self.smtp_port,
            "smtp_user": self.smtp_user,
            "admin_email": self.admin_email, "admin_phone": self.admin_phone,
            "cc_emails": self.cc_emails,
            "business_hours_start": self.business_hours_start,
            "business_hours_end": self.business_hours_end,
            "business_hours_only": self.business_hours_only,
            "flag_off_hours": self.flag_off_hours,
            "critical_channels": self.critical_channels,
            "warning_channels": self.warning_channels,
        }


class ProcessModel(Base):
    """Business process linked to an agent."""

    __tablename__ = "processes"

    id = Column(String(128), primary_key=True)
    name = Column(String(255), nullable=False)
    agent_id = Column(String(128), index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(128), index=True, default="")
    status = Column(String(32), default="active")
    tier = Column(String(16), default="TIER_2")
    decisions_today = Column(Integer, default=0)
    pending_approvals = Column(Integer, default=0)
    override_rate = Column(Float, default=0.0)
    cost_today = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name,
            "agent": self.agent_name, "agent_id": self.agent_id,
            "bu": self.bu, "status": self.status, "tier": self.tier,
            "decisions_today": self.decisions_today,
            "pending_approvals": self.pending_approvals,
            "override_rate": self.override_rate,
            "cost_today": self.cost_today,
        }


class ControlStatusModel(Base):
    """Per-agent control state snapshot — updated on each heartbeat."""

    __tablename__ = "control_status"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    agent_id = Column(String(128), index=True, nullable=False)
    control_name = Column(String(64), nullable=False)  # Q1_LoopGuard, Q7_Quality, etc.
    status = Column(String(16), default="active")  # active, warning, inactive
    details_json = Column(Text, default="{}")  # Control-specific data (JSON)
    updated_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_id": self.agent_id,
            "control_name": self.control_name, "status": self.status,
            "details": json.loads(self.details_json) if self.details_json else {},
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ComplianceScoreModel(Base):
    """Compliance score snapshots — one per framework per agent per heartbeat."""

    __tablename__ = "compliance_scores"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    agent_id = Column(String(128), index=True, nullable=False)
    framework = Column(String(64), nullable=False)  # EU_AI_ACT, GDPR, OWASP_LLM_TOP_10
    score = Column(Float, default=0.0)  # 0-100
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "agent_id": self.agent_id, "framework": self.framework,
            "score": self.score,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RBIComplianceItemModel(Base):
    """Manual RBI compliance tracker — 77 sub-controls with evidence."""

    __tablename__ = "rbi_compliance_items"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    recommendation = Column(String(8), nullable=False, index=True)  # e.g. "16.2"
    title = Column(String(256), nullable=False)
    description = Column(Text, default="")
    status = Column(String(32), default="not_started")  # not_started, in_progress, compliant, non_compliant
    evidence_text = Column(Text, default="")
    evidence_url = Column(String(512), default="")
    owner = Column(String(128), default="")
    reviewed_by = Column(String(128), default="")
    reviewed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "recommendation": self.recommendation,
            "title": self.title, "description": self.description,
            "status": self.status, "evidence_text": self.evidence_text,
            "evidence_url": self.evidence_url, "owner": self.owner,
            "reviewed_by": self.reviewed_by,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class DriftSnapshotModel(Base):
    """Drift metric snapshots — tracks performance drift over time."""

    __tablename__ = "drift_snapshots"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    agent_id = Column(String(128), index=True, nullable=False)
    accuracy = Column(Float, default=0.0)
    override_rate = Column(Float, default=0.0)
    needs_retraining = Column(Boolean, default=False)
    alerts_json = Column(Text, default="[]")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "agent_id": self.agent_id,
            "accuracy": self.accuracy, "override_rate": self.override_rate,
            "needs_retraining": self.needs_retraining,
            "alerts": json.loads(self.alerts_json) if self.alerts_json else [],
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MemoryModel(Base):
    """Agent memory entries — BU-isolated, persistent."""

    __tablename__ = "memories"

    id = Column(String(128), primary_key=True, default=lambda: f"mem_{uuid.uuid4().hex[:8]}")
    bu = Column(String(64), index=True, nullable=False, default="default")
    user_id = Column(String(128), index=True, default="system")
    agent_name = Column(String(255), default="")
    content = Column(Text, nullable=False)
    metadata_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "bu": self.bu, "user_id": self.user_id,
            "agent_name": self.agent_name, "content": self.content,
            "metadata": json.loads(self.metadata_json) if self.metadata_json else {},
            "created_at": self.created_at.timestamp() if self.created_at else 0,
        }


class RedTeamRunModel(Base):
    """Red team adversarial test results."""

    __tablename__ = "redteam_runs"

    id = Column(String(128), primary_key=True, default=lambda: f"rt_{uuid.uuid4().hex[:8]}")
    agent_id = Column(String(128), index=True, default="")
    agent_name = Column(String(255), default="")
    attack_type = Column(String(64), default="")  # prompt_injection, jailbreak, data_exfil, etc.
    attack_name = Column(String(255), default="")
    passed = Column(Boolean, default=True)
    severity = Column(String(16), default="low")  # low, medium, high, critical
    cvss_score = Column(Float, default=0.0)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_name": self.agent_name,
            "attack_type": self.attack_type, "attack_name": self.attack_name,
            "passed": self.passed, "severity": self.severity,
            "cvss_score": self.cvss_score, "details": self.details,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class TraceSpanModel(Base):
    """Deep trace spans — every tool call, LLM call, node execution with full I/O."""

    __tablename__ = "trace_spans"

    id = Column(String(128), primary_key=True)
    trace_id = Column(String(128), index=True, nullable=False)
    parent_id = Column(String(128), nullable=True)
    agent_id = Column(String(128), index=True, default="")
    agent_name = Column(String(255), default="")
    session_id = Column(String(128), index=True, default="")
    bu = Column(String(64), index=True, default="")
    process_name = Column(String(128), default="")
    name = Column(String(255), default="")
    span_type = Column(String(32), default="")  # node, tool_call, llm_call, decision

    # LLM-specific
    llm_model = Column(String(128), default="")
    llm_prompt = Column(Text, default="")
    llm_response = Column(Text, default="")
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)

    # General I/O
    input_json = Column(Text, default="{}")
    output_json = Column(Text, default="{}")
    status = Column(String(16), default="completed")
    error = Column(Text, nullable=True)
    cost_usd = Column(Float, default=0.0)
    duration_ms = Column(Float, default=0.0)
    metadata_json = Column(Text, default="{}")
    started_at = Column(DateTime, default=datetime.utcnow, index=True)
    ended_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "trace_id": self.trace_id, "parent_id": self.parent_id,
            "agent_id": self.agent_id, "agent_name": self.agent_name,
            "session_id": self.session_id, "bu": self.bu, "process_name": self.process_name,
            "name": self.name, "span_type": self.span_type,
            "llm_model": self.llm_model, "llm_prompt": self.llm_prompt,
            "llm_response": self.llm_response,
            "prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "input_json": self.input_json, "output_json": self.output_json,
            "status": self.status, "error": self.error,
            "cost_usd": self.cost_usd, "duration_ms": self.duration_ms,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
        }


class EvolutionRunModel(Base):
    """Evolution run — tracks a genetic algorithm execution."""

    __tablename__ = "evolution_runs"

    id = Column(String(128), primary_key=True, default=lambda: f"evo_{uuid.uuid4().hex[:8]}")
    agent_id = Column(String(128), index=True, default="")
    agent_name = Column(String(255), default="")
    status = Column(String(32), default="pending")  # pending, running, completed, failed
    trigger = Column(String(32), default="manual")  # manual, drift, scheduled
    population_size = Column(Integer, default=10)
    generations_target = Column(Integer, default=20)
    generations_completed = Column(Integer, default=0)
    variants_evaluated = Column(Integer, default=0)
    safety_violations = Column(Integer, default=0)
    best_fitness = Column(Float, default=0.0)
    best_variant_id = Column(String(128), default="")
    best_config_json = Column(Text, default="{}")
    result_json = Column(Text, default="{}")
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "agent_id": self.agent_id, "agent_name": self.agent_name,
            "status": self.status, "trigger": self.trigger,
            "population_size": self.population_size,
            "generations_target": self.generations_target,
            "generations_completed": self.generations_completed,
            "variants_evaluated": self.variants_evaluated,
            "safety_violations": self.safety_violations,
            "best_fitness": self.best_fitness,
            "best_variant_id": self.best_variant_id,
            "best_config_json": self.best_config_json,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class EvolutionVariantModel(Base):
    """Individual variant from an evolution run."""

    __tablename__ = "evolution_variants"

    id = Column(String(128), primary_key=True, default=lambda: uuid.uuid4().hex[:12])
    run_id = Column(String(128), index=True, nullable=False)
    variant_id = Column(String(64), default="")
    generation = Column(Integer, default=0)
    config_json = Column(Text, default="{}")
    fitness = Column(Float, default=0.0)
    is_safe = Column(Boolean, default=True)
    prompt_text = Column(Text, default="")
    metadata_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "run_id": self.run_id, "variant_id": self.variant_id,
            "generation": self.generation,
            "config_json": self.config_json, "fitness": self.fitness,
            "is_safe": self.is_safe, "prompt_text": self.prompt_text,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MCPServerTrustModel(Base):
    """Q36 — MCP Server Trust & Attestation persistence.

    Per (agent_id, mcp_url) record. TLS fingerprint and tool manifest
    are pinned on first connection; drift flags the record for operator
    review on the /mcp-trust dashboard page.
    """

    __tablename__ = "mcp_server_trust"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    agent_id = Column(String(128), nullable=False, index=True)
    bu = Column(String(128), default="", index=True)
    mcp_url = Column(String(512), nullable=False)
    tls_fingerprint = Column(String(128), default="")
    tool_manifest = Column(String(128), default="")
    status = Column(String(16), default="pending", index=True)  # trusted|pending|drifted|blocked
    mode = Column(String(16), default="tofu")  # strict|tofu|observe
    first_seen_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    approved_by = Column(String(255), default="")
    approved_at = Column(DateTime, nullable=True)
    notes = Column(Text, default="")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "bu": self.bu,
            "mcp_url": self.mcp_url,
            "tls_fingerprint": self.tls_fingerprint,
            "tool_manifest": self.tool_manifest,
            "status": self.status,
            "mode": self.mode,
            "first_seen_at": self.first_seen_at.isoformat() if self.first_seen_at else None,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "notes": self.notes,
        }


class AIPolicyModel(Base):
    """Board-approved AI policy artifact.

    Most AI regulators (RBI FREE-AI Rec 14, EU AI Act Art. 9 + 17, UK AI
    principles, NIST AI RMF) require every regulated entity to have a
    board-approved AI policy covering governance structure, accountability,
    risk appetite, operational safeguards, auditability, consumer
    protection, AI disclosures, model lifecycle framework, and liability
    framework. We persist one row per (BU + version) so supersession
    history is preserved for auditors. ``jurisdictions_json`` declares
    which regulator(s) the policy is aligned to (multinationals legitimately
    pick more than one).
    """

    __tablename__ = "ai_policy"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    title = Column(String(255), nullable=False)
    version = Column(String(32), default="v1.0.0")
    bu = Column(String(128), default="", index=True)
    status = Column(String(32), default="draft", index=True)  # draft|board_approved|superseded
    body_md = Column(Text, default="")
    scope_json = Column(Text, default="{}")
    risk_appetite_json = Column(Text, default="{}")
    operational_safeguards_json = Column(Text, default="{}")
    consumer_protection_json = Column(Text, default="{}")
    liability_framework_json = Column(Text, default="{}")
    # Multi-jurisdiction tagging — JSON array of regulator codes.
    # Allowed values: rbi_free_ai | eu_ai_act | uk_ai | nist_ai_rmf
    jurisdictions_json = Column(Text, default='["rbi_free_ai"]')
    approved_by = Column(String(255), default="")
    approved_role = Column(String(64), default="")  # board_chair | audit_committee | ceo_delegated
    approved_at = Column(DateTime, nullable=True)
    board_minutes_ref = Column(String(255), default="")
    next_review_at = Column(DateTime, nullable=True)
    pdf_sha256 = Column(String(128), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        jurisdictions = _loads(self.jurisdictions_json)
        if not isinstance(jurisdictions, list) or not jurisdictions:
            jurisdictions = ["rbi_free_ai"]
        return {
            "id": self.id,
            "title": self.title,
            "version": self.version,
            "bu": self.bu,
            "status": self.status,
            "body_md": self.body_md,
            "scope": _loads(self.scope_json),
            "risk_appetite": _loads(self.risk_appetite_json),
            "operational_safeguards": _loads(self.operational_safeguards_json),
            "consumer_protection": _loads(self.consumer_protection_json),
            "liability_framework": _loads(self.liability_framework_json),
            "jurisdictions": jurisdictions,
            "approved_by": self.approved_by,
            "approved_role": self.approved_role,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "board_minutes_ref": self.board_minutes_ref,
            "next_review_at": self.next_review_at.isoformat() if self.next_review_at else None,
            "pdf_sha256": self.pdf_sha256,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class BCPDrillModel(Base):
    """RBI FREE-AI Rec 21 — AI-specific business continuity plan drills.

    Records each drill that simulates a model failure, dependency outage,
    or drift event and verifies the agent's fallback path. Supervisors
    can inspect drill cadence + success rate per agent.
    """

    __tablename__ = "bcp_drills"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    agent_id = Column(String(128), nullable=False, index=True)
    drill_type = Column(String(32), default="model_failure")
    triggered_by = Column(String(255), default="")
    trigger = Column(String(32), default="manual")  # manual | scheduled | incident
    outcome = Column(String(32), default="pending")  # pending | passed | failed
    fallback_path_verified = Column(Boolean, default=False)
    duration_ms = Column(Integer, default=0)
    details_json = Column(Text, default="{}")
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "drill_type": self.drill_type,
            "triggered_by": self.triggered_by,
            "trigger": self.trigger,
            "outcome": self.outcome,
            "fallback_path_verified": bool(self.fallback_path_verified),
            "duration_ms": int(self.duration_ms or 0),
            "details": _loads(self.details_json),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class GrievanceModel(Base):
    """RBI FREE-AI Rec 18 — consumer grievance record with right-to-explanation.

    Consumer-facing grievance intake. When ``category == 'explanation'`` the
    resolution attaches a signed explanation PDF (pdf_sha256 cross-refs
    ``report_log``) generated from Q15 ExplainabilityEngine output for the
    referenced decision.
    """

    __tablename__ = "grievances"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex[:16])
    complainant_name = Column(String(255), default="")
    complainant_email = Column(String(255), default="")
    agent_id = Column(String(128), nullable=True, index=True)
    decision_id = Column(String(128), nullable=True, index=True)
    category = Column(String(64), default="explanation")  # explanation | unfair_decision | data_correction | opt_out | other
    body = Column(Text, default="")
    status = Column(String(32), default="open", index=True)
    resolution_notes = Column(Text, default="")
    explanation_pdf_sha256 = Column(String(128), default="")
    assigned_to = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "complainant_name": self.complainant_name,
            "complainant_email": self.complainant_email,
            "agent_id": self.agent_id,
            "decision_id": self.decision_id,
            "category": self.category,
            "body": self.body,
            "status": self.status,
            "resolution_notes": self.resolution_notes,
            "explanation_pdf_sha256": self.explanation_pdf_sha256,
            "assigned_to": self.assigned_to,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }


class MascotAlertModel(Base):
    """v54.0 Mythos rogue-detector backing store.

    One row per detected anomaly emitted by `ai_rogue_detector.scan_all`.
    The `signature` column is the idempotency key — the scheduler tick
    skips inserts when an unacknowledged row with the same signature
    already exists, so a sustained anomaly produces one alert, not one
    per tick.
    """

    __tablename__ = "mascot_alerts"

    id = Column(String(64), primary_key=True, default=lambda: f"ma_{uuid.uuid4().hex[:16]}")
    severity = Column(String(16), nullable=False, index=True)  # CRITICAL/HIGH/MEDIUM/LOW/INFO
    issue_type = Column(String(64), nullable=False, index=True)
    agent_id = Column(String(128), nullable=True, index=True)
    title = Column(String(512), default="")
    message = Column(Text, default="")
    action_cta_json = Column(Text, default="[]")
    context_json = Column(Text, default="{}")
    signature = Column(String(255), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by = Column(String(255), nullable=True)
    seen = Column(Boolean, default=False, nullable=False)
    # v58.5 — semantic memory. NULL until the embed-tick worker reaches
    # the row. embedding_model records which model produced the vector
    # so re-embedding on model upgrade is detectable.
    embedding_json = Column(Text, nullable=True)
    embedding_model = Column(String(64), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "severity": self.severity,
            "issue_type": self.issue_type,
            "agent_id": self.agent_id,
            "title": self.title or "",
            "message": self.message or "",
            "action_cta": json.loads(self.action_cta_json) if self.action_cta_json else [],
            "context": json.loads(self.context_json) if self.context_json else {},
            "signature": self.signature,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "acknowledged_at": (
                self.acknowledged_at.isoformat() if self.acknowledged_at else None
            ),
            "acknowledged_by": self.acknowledged_by,
            "seen": bool(self.seen),
        }


class MascotAlertFeedbackModel(Base):
    """v56.0 — operator-interaction log for Mythos alerts.

    One row per operator action on a Watch-tab card (or per 24h-expired
    sweep). Mirrors the shape that `acp_evolve.rlhf.RewardModel`
    consumes via its `add_signals_from_feedback` entry point — see
    `mascot_feedback.to_reward_signals()` for the conversion.

    The eventual evolution loop (v56.2) reads from this table
    (last 7 days) to score candidate genomes against actual operator
    behavior.
    """

    __tablename__ = "mascot_alert_feedback"
    __table_args__ = (
        # v59.6 — DB-level idempotency for (alert_id, event_type). Closes
        # the check-then-insert race in record_feedback() under concurrent
        # operator clicks / frontend retries. See alembic 038.
        UniqueConstraint(
            "alert_id", "event_type",
            name="uq_mascot_alert_feedback_alert_event",
        ),
    )

    id = Column(
        String(64), primary_key=True,
        default=lambda: f"maf_{uuid.uuid4().hex[:16]}",
    )
    alert_id = Column(String(64), nullable=False, index=True)
    # pause | kill | dismiss | expired (reserved: ack, override, rating)
    event_type = Column(String(32), nullable=False, index=True)
    operator_email = Column(String(255), nullable=True)
    agent_id = Column(String(128), nullable=True, index=True)
    issue_type = Column(String(64), nullable=True, index=True)
    severity = Column(String(16), nullable=True)
    bu = Column(String(64), nullable=True, index=True)
    time_to_action_seconds = Column(Integer, nullable=True)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(
        DateTime, nullable=False,
        default=datetime.utcnow, index=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "alert_id": self.alert_id,
            "event_type": self.event_type,
            "operator_email": self.operator_email,
            "agent_id": self.agent_id,
            "issue_type": self.issue_type,
            "severity": self.severity,
            "bu": self.bu,
            "time_to_action_seconds": self.time_to_action_seconds,
            "notes": self.notes or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MascotConfigModel(Base):
    """v56.1 — versioned, evolvable genome for Mythos detectors.

    Every detector constant (severity cutoffs, ratio thresholds,
    cyber-risk component weights, threat-rule floors, SLM system
    prompt) lives here. Exactly one row has ``is_active=True`` at any
    time; ``mascot_genome.get_active_genome()`` reads that row,
    cached for 30 s (one scan tick).

    v56.2's evolver writes candidate rows here with non-null
    ``evolution_run_id``; an explicit promote step flips the active
    row.
    """

    __tablename__ = "mascot_config"

    id = Column(
        String(64), primary_key=True,
        default=lambda: f"mc_{uuid.uuid4().hex[:16]}",
    )
    version = Column(Integer, nullable=False, unique=True, index=True)
    genome_json = Column(Text, nullable=False, default="{}")
    is_active = Column(Boolean, nullable=False, default=False, index=True)
    evolution_run_id = Column(String(64), nullable=True, index=True)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(
        DateTime, nullable=False, default=datetime.utcnow, index=True,
    )
    promoted_at = Column(DateTime, nullable=True)
    promoted_by = Column(String(255), nullable=True)

    @property
    def genome(self) -> dict:
        try:
            return json.loads(self.genome_json) if self.genome_json else {}
        except Exception:
            return {}

    @genome.setter
    def genome(self, val: dict) -> None:
        self.genome_json = json.dumps(val)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "version": self.version,
            "is_active": bool(self.is_active),
            "evolution_run_id": self.evolution_run_id,
            "notes": self.notes or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "promoted_at": self.promoted_at.isoformat() if self.promoted_at else None,
            "promoted_by": self.promoted_by,
            "genome": self.genome,
        }


class ThreatIntelFetchedModel(Base):
    """v58.3 — fetched advisories cache (daily refresh from public feeds).

    Supplements the static ``seed/ai_threat_intel.json`` when
    ``ACP_THREAT_INTEL_FETCH=1``. Banking customers concerned about
    egress keep the static seed; everyone else gets fresh advisories
    every 24h.

    Idempotent: rows are upserted by ``id`` so refetching the same
    advisory (e.g., GHSA-xxxx) just refreshes ``fetched_at`` + payload.
    """

    __tablename__ = "threat_intel_fetched"

    id = Column(String(128), primary_key=True)
    source = Column(String(64), nullable=False, index=True)  # github_advisories, owasp, …
    severity = Column(String(16), nullable=False, index=True)
    category = Column(String(64), nullable=False, index=True)
    data_json = Column(Text, nullable=False)
    fetched_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    expires_at = Column(DateTime, nullable=True, index=True)

    @property
    def data(self) -> dict:
        try:
            return json.loads(self.data_json) if self.data_json else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "severity": self.severity,
            "category": self.category,
            "data": self.data,
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }


class EuAiActAssessmentModel(Base):
    """EU AI Act Compliance Pack — per-agent assessment snapshot.

    Each row records one run of ``compute_scorecard()`` for a given agent.
    Useful as a historical trail (auditor: "show me how compliance evolved")
    and as the input data for the eventual pack PDF generation in Sprint 2.

    Sprint 1 writes a row whenever the wizard runs or whenever the operator
    explicitly clicks Re-assess on the dashboard. Sprint 3 will add a
    nightly scheduler that re-assesses every classified agent.
    """

    __tablename__ = "eu_ai_act_assessments"

    id = Column(String(64), primary_key=True, default=lambda: f"EUAA-{uuid.uuid4().hex[:8]}")
    agent_id = Column(String(128), nullable=False, index=True)
    tier = Column(String(32), nullable=False, index=True)
    overall_score = Column(Float, nullable=True)
    fully_satisfied_count = Column(Integer, nullable=True)
    applicable_count = Column(Integer, nullable=True)
    articles_json = Column(Text, nullable=True)  # full per-article scorecard
    gaps_json = Column(Text, nullable=True)  # missing controls per article
    assessed_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    assessed_by = Column(String(128), nullable=True)  # who triggered (operator email or "system")

    def to_dict(self) -> dict:
        articles = []
        gaps = []
        try:
            if self.articles_json:
                articles = json.loads(self.articles_json)
        except Exception:
            articles = []
        try:
            if self.gaps_json:
                gaps = json.loads(self.gaps_json)
        except Exception:
            gaps = []
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "tier": self.tier,
            "overall_score": self.overall_score,
            "fully_satisfied_count": self.fully_satisfied_count,
            "applicable_count": self.applicable_count,
            "articles": articles,
            "gaps": gaps,
            "assessed_at": self.assessed_at.isoformat() if self.assessed_at else None,
            "assessed_by": self.assessed_by,
        }


class EuAiActPackExportModel(Base):
    """EU AI Act Compliance Pack — export audit trail (Sprint 2).

    One row per generated pack zip. Required by Article 12 record-keeping —
    an auditor asks "show me every conformity pack you exported for this
    agent" and we answer with row evidence (timestamp, who, file size, what
    articles were included, the scorecard overall at that moment).
    """

    __tablename__ = "eu_ai_act_pack_exports"

    id = Column(String(64), primary_key=True, default=lambda: f"EUAP-{uuid.uuid4().hex[:8]}")
    agent_id = Column(String(128), nullable=False, index=True)
    filename = Column(String(256), nullable=False)
    file_size_bytes = Column(Integer, nullable=True)
    tier = Column(String(32), nullable=True)
    articles_included_json = Column(Text, nullable=True)
    scorecard_overall = Column(Float, nullable=True)
    audit_rows_included = Column(Integer, nullable=True)
    trace_rows_included = Column(Integer, nullable=True)
    incident_rows_included = Column(Integer, nullable=True)
    exported_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    exported_by = Column(String(128), nullable=True)

    def to_dict(self) -> dict:
        articles: list = []
        try:
            if self.articles_included_json:
                articles = json.loads(self.articles_included_json)
        except Exception:
            articles = []
        return {
            "id": self.id,
            "agent_id": self.agent_id,
            "filename": self.filename,
            "file_size_bytes": self.file_size_bytes,
            "tier": self.tier,
            "articles_included": articles,
            "scorecard_overall": self.scorecard_overall,
            "audit_rows_included": self.audit_rows_included,
            "trace_rows_included": self.trace_rows_included,
            "incident_rows_included": self.incident_rows_included,
            "exported_at": self.exported_at.isoformat() if self.exported_at else None,
            "exported_by": self.exported_by,
        }


class IncidentReportModel(Base):
    """CERT-In / regulator dispatch audit trail (alembic 049).

    One row per dispatch attempt to a regulator endpoint. Day 2 of the
    FM Sitharaman work stream — closes the "act" half of "identify and
    act" by giving the bank a tamper-evident log that *every* material
    incident's regulator dispatch was attempted (success or failure).

    Webhook URL is hashed (not stored raw) because operators may bake
    secret tokens into the URL — we audit the destination identity
    without leaking the credential.

    ``status`` vocabulary:
      success                 — webhook returned 2xx
      failed                  — webhook returned non-2xx OR network err
      skipped_no_webhook      — ACP_CERT_IN_WEBHOOK_URL not configured
      skipped_below_threshold — incident severity below dispatch threshold
    """

    __tablename__ = "incident_reports"

    id = Column(String(64), primary_key=True, default=lambda: f"IR-{uuid.uuid4().hex[:8]}")
    incident_id = Column(String(64), nullable=False, index=True)
    regulator = Column(String(32), nullable=False, index=True)
    webhook_hash = Column(String(64), nullable=True)
    status = Column(String(16), nullable=False)
    http_status = Column(Integer, nullable=True)
    response_excerpt = Column(Text, nullable=True)
    payload_json = Column(Text, nullable=True)
    error_excerpt = Column(Text, nullable=True)
    dispatched_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    dispatched_by = Column(String(128), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "incident_id": self.incident_id,
            "regulator": self.regulator,
            "webhook_hash": self.webhook_hash,
            "status": self.status,
            "http_status": self.http_status,
            "response_excerpt": self.response_excerpt,
            "error_excerpt": self.error_excerpt,
            "dispatched_at": self.dispatched_at.isoformat() if self.dispatched_at else None,
            "dispatched_by": self.dispatched_by,
        }


class RbiPackExportModel(Base):
    """RBI FREE-AI Compliance Pack — export audit trail (alembic 048).

    One row per generated quarterly pack zip. RBI Rec 24 (AI audit
    framework) requires ACP itself to log evidence-pack generation.
    An RBI inspector asks "show me every quarterly pack you exported"
    and we answer with row evidence.

    Mirrors ``EuAiActPackExportModel``. Differs in that RBI packs are
    **org-wide** (no ``agent_id``) and are quarter-keyed.
    """

    __tablename__ = "rbi_pack_exports"

    id = Column(String(64), primary_key=True, default=lambda: f"RBIP-{uuid.uuid4().hex[:8]}")
    quarter = Column(String(16), nullable=False, index=True)  # e.g. "2026Q1"
    filename = Column(String(256), nullable=False)
    file_size_bytes = Column(Integer, nullable=True)
    recs_included_json = Column(Text, nullable=True)
    agents_included = Column(Integer, nullable=True)
    incidents_included = Column(Integer, nullable=True)
    audit_rows_included = Column(Integer, nullable=True)
    conformance_score = Column(Float, nullable=True)
    exported_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    exported_by = Column(String(128), nullable=True)

    def to_dict(self) -> dict:
        recs: list = []
        try:
            if self.recs_included_json:
                recs = json.loads(self.recs_included_json)
        except Exception:
            recs = []
        return {
            "id": self.id,
            "quarter": self.quarter,
            "filename": self.filename,
            "file_size_bytes": self.file_size_bytes,
            "recs_included": recs,
            "agents_included": self.agents_included,
            "incidents_included": self.incidents_included,
            "audit_rows_included": self.audit_rows_included,
            "conformance_score": self.conformance_score,
            "exported_at": self.exported_at.isoformat() if self.exported_at else None,
            "exported_by": self.exported_by,
        }


class UserRoleMappingModel(Base):
    """DB-driven RBAC for the dashboard (alembic 045).

    Source of truth for "what role does email X have, and which BU are they
    pinned to". `_get_user_role()` checks this table first, then falls back
    to env-var lists (ACP_ADMIN_EMAILS / ACP_CIO_EMAILS / ACP_BU_HEAD_EMAILS)
    so a fresh deploy with an empty DB still grants admin to the operator
    via env vars on day zero.

    Columns:
        email      — primary key, lower-cased on write
        role       — one of: developer | bu_head | cio | admin
        bu_name    — required for bu_head (so we can scope approvals to
                     that BU only); nullable otherwise
        created_at / updated_at — audit
        created_by — email of the admin who created the mapping (audit)
    """
    __tablename__ = "user_role_mapping"

    email = Column(String(255), primary_key=True)
    role = Column(String(32), nullable=False, index=True)
    bu_name = Column(String(128), nullable=True, index=True)
    # alembic 046 — non-destructive disable. When False the role lookup
    # treats the row as absent (falls through to env-var → 'developer').
    enabled = Column(
        Boolean, nullable=False, default=True,
        server_default=text("true"), index=True,
    )
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def to_dict(self) -> dict:
        return {
            "email": self.email,
            "role": self.role,
            "bu_name": self.bu_name,
            "enabled": bool(self.enabled),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "created_by": self.created_by,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class LoginAllowlistModel(Base):
    """DB-managed login allowlist (alembic 047).

    Each row is one entry permitted to complete OAuth login. Entries may
    be either an exact email (``alice@bank.com``) or a domain-suffix
    pattern starting with ``@`` (``@bank.com`` matches everyone with that
    suffix). ``_email_allowed()`` accepts the union of DB enabled rows
    and the legacy env-var ``ALLOWED_EMAILS``; when both are empty the
    dashboard falls back to open SSO (any signed-in account permitted).

    Columns:
        entry        — primary key, lower-cased on write. Either email
                       or @suffix.
        description  — optional human note, surfaced in the admin UI.
        enabled      — non-destructive disable flag (matches the
                       v60.16 user_role_mapping pattern). Disabled rows
                       are treated as absent by the matcher.
        created_at / updated_at / created_by — audit.
    """
    __tablename__ = "login_allowlist"

    entry = Column(String(255), primary_key=True)
    description = Column(String(512), nullable=True)
    enabled = Column(
        Boolean, nullable=False, default=True,
        server_default=text("true"), index=True,
    )
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def to_dict(self) -> dict:
        return {
            "entry": self.entry,
            "description": self.description,
            "enabled": bool(self.enabled),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "created_by": self.created_by,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class SocEvidenceChainModel(Base):
    """AEGIS evidence chain, persisted (alembic 051 — roadmap Phase 0.3).

    One row per ``EvidenceChain`` the SOC orchestrator finalised. The
    walking skeleton kept these only in a hash-chained JSONL file on the
    agent host (``aegis/agents/shared/audit.py``); the agent now ships
    each chain here too, so investigations survive restarts, are
    queryable by alert / verdict / agent, and become the dataset for the
    self-evolving loop (Phase 3). ``integrity_hash`` is the agent-side
    chain hash (unique → ingestion is idempotent); ``prev_hash`` lets the
    dashboard verify the agent's chain end to end. ``chain_json`` is the
    full chain, capped at ingestion.
    """
    __tablename__ = "soc_evidence_chains"

    id = Column(String(64), primary_key=True, default=lambda: f"EC-{uuid.uuid4().hex[:12]}")
    integrity_hash = Column(String(64), nullable=False, unique=True, index=True)
    prev_hash = Column(String(64), nullable=True)
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(64), default="", index=True)
    alert_id = Column(String(128), default="", index=True)
    investigated_by = Column(String(128), default="", index=True)
    verdict = Column(String(32), default="", index=True)
    confidence = Column(Float, default=0.0)
    specialists_json = Column(Text, default="[]")
    action_types = Column(String(512), default="")
    evidence_count = Column(Integer, default=0)
    governance_blocked = Column(Boolean, default=False, index=True)
    source = Column(String(32), default="aegis", index=True)
    chain_json = Column(Text, default="{}")
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self, include_chain: bool = False) -> dict:
        d = {
            "id": self.id,
            "integrity_hash": self.integrity_hash,
            "prev_hash": self.prev_hash,
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "bu": self.bu,
            "alert_id": self.alert_id,
            "investigated_by": self.investigated_by,
            "verdict": self.verdict,
            "confidence": self.confidence,
            "specialists": _loads(self.specialists_json),
            "action_types": [a for a in (self.action_types or "").split(",") if a],
            "evidence_count": self.evidence_count,
            "governance_blocked": bool(self.governance_blocked),
            "source": self.source,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_chain:
            d["chain"] = _loads(self.chain_json)
        return d


class SocProposalModel(Base):
    """AEGIS meta-agent proposal, persisted (alembic 051 — roadmap Phase 0.3).

    The meta-agent's ``ProposalQueue`` (hash-chained JSONL) is the only
    artifact it writes; humans accept or reject entries there. Rows here
    mirror each queued entry so the HITL decision can be taken in the
    dashboard and audited (``SOC_PROPOSAL_ACCEPTED`` / ``_REJECTED`` audit
    rows), and so the accepted set becomes the "antivirus definitions"
    history. ``integrity_hash`` is the queue's chain hash (unique).
    """
    __tablename__ = "soc_proposals"

    id = Column(String(64), primary_key=True, default=lambda: f"SP-{uuid.uuid4().hex[:12]}")
    integrity_hash = Column(String(64), nullable=False, unique=True, index=True)
    prev_hash = Column(String(64), nullable=True)
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(64), default="", index=True)
    proposal_id = Column(String(128), default="", index=True)
    title = Column(String(512), default="")
    target = Column(String(255), default="")
    status = Column(String(32), default="pending_hitl", index=True)
    validation_passed = Column(Boolean, nullable=True)
    proposal_json = Column(Text, default="{}")
    validation_json = Column(Text, default="{}")
    decided_by = Column(String(255), default="")
    decided_at = Column(DateTime, nullable=True)
    rationale = Column(Text, default="")
    source = Column(String(32), default="aegis", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    def to_dict(self, include_payload: bool = False) -> dict:
        d = {
            "id": self.id,
            "integrity_hash": self.integrity_hash,
            "prev_hash": self.prev_hash,
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "bu": self.bu,
            "proposal_id": self.proposal_id,
            "title": self.title,
            "target": self.target,
            "status": self.status,
            "validation_passed": self.validation_passed,
            "decided_by": self.decided_by,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "rationale": self.rationale,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_payload:
            d["proposal"] = _loads(self.proposal_json)
            d["validation"] = _loads(self.validation_json)
        return d


class SocActionReceiptModel(Base):
    """AEGIS enforcement receipt, persisted (alembic 052 — roadmap Phase 1.5).

    One row per ``Receipt`` the SOC agent's connector registry produced
    (``aegis/agents/response/connectors/base.py``): what it *would* have done
    in shadow mode (``dry_run``), what it did live, and what the logging
    fallback merely recorded (``mode`` = shadow / live / log). Upserted on
    ``receipt_id`` as the receipt moves through apply → renew → rollback /
    expired. The shadow-mode comparison (``python -m aegis.shadow``) joins
    these with the chains and the analysts' approvals to decide which action
    types are safe to flip live.
    """
    __tablename__ = "soc_action_receipts"

    id = Column(String(64), primary_key=True, default=lambda: f"AR-{uuid.uuid4().hex[:12]}")
    receipt_id = Column(String(64), nullable=False, unique=True, index=True)
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    bu = Column(String(64), default="", index=True)
    connector = Column(String(64), default="", index=True)
    action_type = Column(String(64), default="", index=True)
    target = Column(String(512), default="")
    idempotency_key = Column(String(64), default="")
    status = Column(String(32), default="", index=True)
    mode = Column(String(16), default="", index=True)         # shadow | live | log
    dry_run = Column(Boolean, default=False)
    alert_id = Column(String(128), default="", index=True)
    approver = Column(String(255), default="")
    applied_at = Column(DateTime, nullable=True, index=True)
    expires_at = Column(DateTime, nullable=True)
    rolled_back_at = Column(DateTime, nullable=True)
    renewals = Column(Integer, default=0)
    vendor_ref = Column(String(255), default="")
    detail = Column(Text, default="")
    error = Column(Text, default="")
    events = Column(Integer, default=1)
    last_event = Column(String(32), default="apply")
    source = Column(String(32), default="aegis", index=True)
    receipt_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "receipt_id": self.receipt_id,
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "bu": self.bu,
            "connector": self.connector,
            "action_type": self.action_type,
            "target": self.target,
            "idempotency_key": self.idempotency_key,
            "status": self.status,
            "mode": self.mode,
            "dry_run": bool(self.dry_run),
            "alert_id": self.alert_id,
            "approver": self.approver,
            "applied_at": self.applied_at.isoformat() if self.applied_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "rolled_back_at": self.rolled_back_at.isoformat() if self.rolled_back_at else None,
            "renewals": self.renewals,
            "vendor_ref": self.vendor_ref,
            "detail": self.detail,
            "error": self.error,
            "events": self.events,
            "last_event": self.last_event,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class SocAiUsageModel(Base):
    """AI services used inside the estate, as AEGIS's network sensor saw them (alembic 053).

    RBI FREE-AI Rec 23 asks for an inventory of AI systems. The register above lists what
    was onboarded; this table lists what *runs*. Each row is one (internal host, AI
    endpoint) pair from AEGIS's discovered-usage register (``aegis/agents/ndr/ai_usage.py``),
    found by the TLS server name: the service, whether the host belongs to a registered AI
    system and the endpoint is approved for it (``status`` registered | approved |
    unapproved | unregistered), first / last seen, connections and bytes uploaded. The
    ``/ai-registry`` page shows the unregistered and unapproved rows next to the register.
    Upserted on (host, endpoint). AEGIS's counters are cumulative, so the larger value wins.
    """
    __tablename__ = "soc_ai_usage"
    __table_args__ = (
        UniqueConstraint("host", "endpoint", name="uq_soc_ai_usage_host_endpoint"),
    )

    id = Column(String(64), primary_key=True, default=lambda: f"AU-{uuid.uuid4().hex[:12]}")
    host = Column(String(128), nullable=False, index=True)
    endpoint = Column(String(255), nullable=False, index=True)
    provider = Column(String(64), default="", index=True)
    service = Column(String(128), default="")
    kind = Column(String(16), default="")                     # api | web
    status = Column(String(16), default="", index=True)       # registered | approved | unapproved | unregistered
    system = Column(String(255), default="")
    first_seen = Column(DateTime, nullable=True)
    last_seen = Column(DateTime, nullable=True, index=True)
    connections = Column(Integer, default=0)
    bytes_out = Column(BigInteger, default=0)
    agent_id = Column(String(128), nullable=True, index=True)
    agent_name = Column(String(255), default="")
    source = Column(String(32), default="aegis", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "host": self.host,
            "endpoint": self.endpoint,
            "provider": self.provider,
            "service": self.service,
            "kind": self.kind,
            "status": self.status,
            "system": self.system,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "connections": self.connections or 0,
            "bytes_out": int(self.bytes_out or 0),
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def _loads(raw: str | None) -> dict | list:
    """Defensive json.loads for Text columns holding JSON — used by v46 models."""
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


# ── Database-Backed Agent Store ─────────────────────────

class PersistentAgentStore:
    """Agent store backed by PostgreSQL. No SQLite fallback.

    Set ACP_DATABASE_URL or defaults to AWS RDS production instance.
    """

    def __init__(self, database_url: str | None = None):
        url = database_url or os.environ.get("ACP_DATABASE_URL", "")
        if not url:
            raise ValueError(
                "ACP_DATABASE_URL is required. Set it to your PostgreSQL connection string:\n"
                "  export ACP_DATABASE_URL=postgresql://user:pass@host:5432/acp_dashboard"
            )
        if "sqlite" in url:
            raise ValueError(
                "SQLite is no longer supported. Use PostgreSQL:\n"
                "  export ACP_DATABASE_URL=postgresql://user:pass@host:5432/acp_dashboard"
            )
        connect_args = {}
        if "postgresql" in url and "sslmode" not in url:
            connect_args["sslmode"] = "prefer"  # Use SSL if available, don't fail if not
        self.engine = create_engine(
            url, echo=False, pool_pre_ping=True,
            pool_size=20, max_overflow=10, pool_recycle=3600, pool_timeout=10,
            connect_args=connect_args,
        )
        # Tables managed by Alembic migrations (alembic upgrade head)
        # create_all as safety net for first-time dev setup only
        Base.metadata.create_all(self.engine)
        self._Session = sessionmaker(bind=self.engine)
        # B10 (2026-04-27): install the audit-log hash-chain listener.
        # Every AuditModel insert through this Session class is
        # automatically chained — no per-call-site changes needed.
        try:
            import audit_chain
            audit_chain.install_listener(self._Session)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[DB] audit_chain listener not installed: %s", exc)
        self.db_type = "postgresql"
        host = url.split("@")[-1].split("/")[0] if "@" in url else "local"
        logger.info(f"[DB] Connected: PostgreSQL at {host}")

    def _session(self) -> Session:
        return self._Session()

    def register(self, name: str, bu: str, framework: str, endpoint: str, config: dict) -> str:
        agent_id = f"agent_{name.replace('-','_').replace(' ','_')}_{uuid.uuid4().hex[:6]}"
        with self._session() as s:
            agent = AgentModel(
                id=agent_id, agent_code=config.get("agent_code"),
                name=name, bu=bu, framework=framework, endpoint=endpoint,
                max_iterations=config.get("max_iterations", 15),
                cost_budget=config.get("cost_budget", 1.0),
                token_budget=config.get("token_budget", 50000),
                autonomy_tier=config.get("autonomy_tier", "TIER_2"),
                require_approval=config.get("require_approval", True),
                webhook_url=config.get("webhook_url", ""),
                approval_timeout_hrs=config.get("approval_timeout_hrs", 24),
                policies_json=json.dumps(config.get("policies", [])),
                governance_config_json=json.dumps(config.get("governance_config", {})),
                is_workflow=config.get("is_workflow", False),
                sub_agents_json=json.dumps(config.get("sub_agents", [])),
                workflow_edges_json=json.dumps(config.get("workflow_edges", [])),
            )
            s.add(agent)
            s.commit()
        return agent_id

    def get(self, agent_id: str) -> dict | None:
        with self._session() as s:
            agent = s.get(AgentModel, agent_id)
            if not agent:
                # Fallback: try lookup by agent_code
                agent = s.query(AgentModel).filter_by(agent_code=agent_id).first()
            return agent.to_dict() if agent else None

    def get_all(self, bu: str = "all", page: int = 1, limit: int = 100,
                include_test: bool = False) -> list[dict]:
        with self._session() as s:
            q = s.query(AgentModel)
            if bu != "all":
                q = q.filter(AgentModel.bu == bu)
            if not include_test:
                q = q.filter(AgentModel.is_test_agent == False)  # noqa: E712
            q = q.order_by(AgentModel.cost_usd.desc())
            agents = q.offset((page - 1) * limit).limit(limit).all()
            result = [a.to_dict() for a in agents]
            # v39: Status overlay driven by heartbeat freshness.
            #  - Fresh heartbeat (<60s) + SDK-reported "failed" → "active".
            #    The SDK may report failed because a closed session hit the
            #    iteration cap, while new sessions continue to land. If the
            #    bot is demonstrably alive, reflect that.
            #  - "active" with stale heartbeat (>300s) → "degraded".
            now = datetime.utcnow()
            for a in result:
                if a["last_heartbeat"]:
                    hb_time = datetime.fromtimestamp(a["last_heartbeat"])
                    age_s = (now - hb_time).total_seconds()
                    if age_s < 60 and a["status"] == "failed":
                        a["status"] = "active"
                    elif a["status"] == "active" and age_s > 300:
                        a["status"] = "degraded"
            return result

    def update_config(self, agent_id: str, changes: dict) -> bool:
        with self._session() as s:
            agent = s.get(AgentModel, agent_id)
            if not agent:
                return False
            for k, v in changes.items():
                if k == "policies":
                    agent.policies_json = json.dumps(v)
                elif k == "governance_config":
                    agent.governance_config_json = json.dumps(v)
                elif k == "sub_agents":
                    agent.sub_agents_json = json.dumps(v)
                elif k == "workflow_edges":
                    agent.workflow_edges_json = json.dumps(v)
                elif hasattr(agent, k):
                    setattr(agent, k, v)
            s.commit()
        return True

    # Statuses that require explicit CIO action to clear — heartbeats cannot override.
    # v38: 'stopped' removed from the sticky set. A stopped agent whose SDK starts
    # heartbeating again (e.g. after a VM restart or after an operator resumed it
    # upstream) now auto-recovers to running. The product principle: if the bot
    # is demonstrably alive, status should reflect that. Terminal states (killed),
    # explicit user-pause, and CIO-level escalations stay sticky.
    STICKY_STATUSES = {"escalated", "killed", "paused"}

    def heartbeat(self, agent_id: str, metrics: dict) -> bool:
        with self._session() as s:
            agent = s.get(AgentModel, agent_id)
            if not agent:
                return False
            agent.last_heartbeat = datetime.utcnow()
            new_status = metrics.get("status", "active")
            # Sticky statuses: only CIO de-escalate/resume can clear these
            if agent.status in self.STICKY_STATUSES:
                # Allow escalation to stay; only accept further escalation, not "running"
                if new_status == "escalated" or new_status in self.STICKY_STATUSES:
                    agent.status = new_status
                # else: keep current sticky status, ignore heartbeat's "running"
            else:
                agent.status = new_status
            for k in ["iterations", "cost_usd", "tool_calls", "override_rate", "accuracy", "pending_approvals"]:
                if k in metrics:
                    setattr(agent, k, metrics[k])

            # Persist control-specific data from enriched heartbeat
            controls_status = metrics.get("controls_status", {})
            if controls_status:
                self._persist_controls_status(s, agent_id, controls_status)

            s.commit()
        return True

    def _persist_controls_status(self, session: Session, agent_id: str, controls_status: dict) -> None:
        """Persist control status, compliance scores, and drift snapshots."""
        now = datetime.utcnow()

        # Upsert control states
        for ctrl_name, ctrl_status in controls_status.items():
            if isinstance(ctrl_status, str):
                # Simple status string (e.g., "_LoopGuardControl": "active")
                existing = session.query(ControlStatusModel).filter_by(
                    agent_id=agent_id, control_name=ctrl_name,
                ).first()
                if existing:
                    existing.status = ctrl_status
                    existing.updated_at = now
                else:
                    session.add(ControlStatusModel(
                        agent_id=agent_id, control_name=ctrl_name,
                        status=ctrl_status, updated_at=now,
                    ))

        # Compliance scores
        compliance = controls_status.get("compliance")
        if compliance and isinstance(compliance, dict):
            for framework, data in compliance.items():
                score = data.get("score", 0) if isinstance(data, dict) else 0
                session.add(ComplianceScoreModel(
                    agent_id=agent_id, framework=framework, score=score,
                ))

        # Drift snapshots
        drift = controls_status.get("drift")
        if drift and isinstance(drift, dict):
            session.add(DriftSnapshotModel(
                agent_id=agent_id,
                needs_retraining=drift.get("needs_retraining", False),
                alerts_json=json.dumps(drift.get("alerts", [])),
            ))

        # SLA and Quality — store as control entries
        for key in ("quality", "sla", "tracing"):
            data = controls_status.get(key)
            if data and isinstance(data, dict):
                existing = session.query(ControlStatusModel).filter_by(
                    agent_id=agent_id, control_name=key,
                ).first()
                if existing:
                    existing.details_json = json.dumps(data)
                    existing.status = "warning" if data.get("violations") else "active"
                    existing.updated_at = now
                else:
                    session.add(ControlStatusModel(
                        agent_id=agent_id, control_name=key,
                        status="warning" if data.get("violations") else "active",
                        details_json=json.dumps(data), updated_at=now,
                    ))

    def delete(self, agent_id: str) -> bool:
        with self._session() as s:
            agent = s.get(AgentModel, agent_id)
            if agent:
                s.delete(agent)
                s.commit()
                return True
        return False

    def get_global_metrics(self, include_test: bool = False) -> dict:
        with self._session() as s:
            def _q():
                q = s.query(AgentModel)
                if not include_test:
                    q = q.filter(AgentModel.is_test_agent == False)  # noqa: E712
                return q
            total = _q().count()
            active = _q().filter(AgentModel.status == "active").count()
            degraded = _q().filter(AgentModel.status == "degraded").count()
            idle = _q().filter(AgentModel.status == "idle").count()
            stopped = total - active - degraded - idle
            # Aggregates follow the same filter.
            base = s.query(AgentModel)
            if not include_test:
                base = base.filter(AgentModel.is_test_agent == False)  # noqa: E712
            global_cost = base.with_entities(func.sum(AgentModel.cost_usd)).scalar() or 0
            global_iters = base.with_entities(func.sum(AgentModel.iterations)).scalar() or 0
            global_calls = base.with_entities(func.sum(AgentModel.tool_calls)).scalar() or 0
            total_pending = base.with_entities(func.sum(AgentModel.pending_approvals)).scalar() or 0
            avg_override = base.with_entities(func.avg(AgentModel.override_rate)).scalar() or 0
            bus_q = s.query(AgentModel.bu).distinct()
            if not include_test:
                bus_q = bus_q.filter(AgentModel.is_test_agent == False)  # noqa: E712
            bus = [r[0] for r in bus_q.all()]
            return {
                "total_agents": total, "active": active, "degraded": degraded,
                "idle": idle, "stopped": stopped, "global_cost": round(global_cost, 2),
                "global_iterations": global_iters, "global_tool_calls": global_calls,
                "total_pending": total_pending, "avg_override_rate": round(avg_override, 3),
                "bus": bus,
            }

    def get_agent_ids(self) -> list[str]:
        with self._session() as s:
            return [r[0] for r in s.query(AgentModel.id).all()]

    def count(self) -> int:
        with self._session() as s:
            return s.query(func.count(AgentModel.id)).scalar() or 0

    def count_by_bus(self, bus: list[str]) -> int:
        """Count agents belonging to specific business units (per-license counting)."""
        with self._session() as s:
            return s.query(func.count(AgentModel.id)).filter(
                AgentModel.bu.in_(bus)
            ).scalar() or 0

    def get_controls_status(self, include_test: bool = False) -> list[dict]:
        """Get latest control status for all agents (for dashboard /partials/controls).

        Excludes rows belonging to agents flagged `is_test_agent=true` by default;
        opt in with include_test=True.
        """
        with self._session() as s:
            q = s.query(ControlStatusModel)
            if not include_test:
                q = (
                    q.join(AgentModel, AgentModel.id == ControlStatusModel.agent_id)
                    .filter(AgentModel.is_test_agent == False)  # noqa: E712
                )
            records = (
                q.order_by(ControlStatusModel.updated_at.desc())
                .limit(200)
                .all()
            )
            return [r.to_dict() for r in records]

    def get_compliance_scores(self) -> dict[str, float]:
        """Get latest compliance scores aggregated across all agents."""
        with self._session() as s:
            # Get the most recent score per framework
            frameworks = [r[0] for r in s.query(ComplianceScoreModel.framework).distinct().all()]
            scores = {}
            for fw in frameworks:
                latest = (
                    s.query(ComplianceScoreModel)
                    .filter(ComplianceScoreModel.framework == fw)
                    .order_by(ComplianceScoreModel.created_at.desc())
                    .first()
                )
                if latest:
                    scores[fw] = latest.score
            return scores

    def get_drift_history(self, agent_id: str | None = None, limit: int = 50) -> list[dict]:
        """Get drift snapshots for charts."""
        with self._session() as s:
            q = s.query(DriftSnapshotModel).order_by(DriftSnapshotModel.created_at.desc())
            if agent_id:
                q = q.filter(DriftSnapshotModel.agent_id == agent_id)
            return [r.to_dict() for r in q.limit(limit).all()]

    def get_audit_log(self, bu: str = "all", page: int = 1, limit: int = 15,
                      include_sandbox: bool = False,
                      agent_id: str = "", process_name: str = "") -> tuple[list[dict], int]:
        """Get audit log entries from DB (replaces mock data).

        Excludes rows tagged with a `sandbox_run_id` (sandbox-origin) by default;
        opt in with include_sandbox=True.

        v53: adds ``agent_id`` and ``process_name`` filters so the Audit
        page can drill BU → process → agent. ``process_name`` is applied
        via a subquery against ``processes.name`` → ``processes.agent_id``
        since AuditModel carries only agent_id, not process_id.

        v41: each node-wrap audit row (span_type='tool_call') carries $0 / 0
        tokens because the SDK emits the wrap-event BEFORE the LLM's
        cost/tokens are settled. We backfill at query-time by attributing
        each trace_span to the audit row of the same agent that's
        nearest-in-time AFTER the span (within 5s). Each span is counted
        exactly once — no double-attribution across adjacent node-wraps.
        """
        with self._session() as s:
            q = s.query(AuditModel)
            if bu != "all":
                q = q.filter(AuditModel.bu == bu)
            if not include_sandbox:
                q = q.filter(AuditModel.sandbox_run_id.is_(None))
            if agent_id:
                # Single-agent drill-down — tightest, no join needed.
                q = q.filter(AuditModel.agent_id == agent_id)
            elif process_name:
                # Process-level filter: narrow to agents that have emitted
                # spans tagged with this process_name. Uses the denormalized
                # TraceSpanModel.process_name column so it works even when
                # ProcessModel is sparse (pre-auto-create agents).
                span_q = s.query(TraceSpanModel.agent_id).filter(
                    TraceSpanModel.process_name == process_name,
                ).distinct()
                if bu != "all":
                    span_q = span_q.filter(TraceSpanModel.bu == bu)
                q = q.filter(AuditModel.agent_id.in_(span_q))
            total = q.count()
            logs = (
                q.order_by(AuditModel.created_at.desc())
                .offset((page - 1) * limit)
                .limit(limit)
                .all()
            )

            # Time-window cost/token attribution from trace_spans.
            attrib_cost: dict[str, float] = {l.id: 0.0 for l in logs}
            attrib_tokens: dict[str, int] = {l.id: 0 for l in logs}
            logs_with_time = [l for l in logs if l.created_at and l.agent_id]
            if logs_with_time:
                agent_ids = {l.agent_id for l in logs_with_time}
                min_ts = min(l.created_at for l in logs_with_time) - timedelta(seconds=60)
                max_ts = max(l.created_at for l in logs_with_time)
                try:
                    spans = s.query(
                        TraceSpanModel.id,
                        TraceSpanModel.agent_id,
                        TraceSpanModel.ended_at,
                        TraceSpanModel.started_at,
                        TraceSpanModel.cost_usd,
                        TraceSpanModel.total_tokens,
                    ).filter(
                        TraceSpanModel.agent_id.in_(agent_ids),
                        TraceSpanModel.started_at >= min_ts,
                        TraceSpanModel.started_at <= max_ts,
                        (TraceSpanModel.cost_usd > 0) | (TraceSpanModel.total_tokens > 0),
                    ).all()

                    # Group audit rows by agent_id, ordered ascending by time,
                    # so each span's "next audit row" lookup is O(log n).
                    from bisect import bisect_left
                    by_agent: dict[str, list] = {}
                    for l in logs_with_time:
                        by_agent.setdefault(l.agent_id, []).append(l)
                    for rows in by_agent.values():
                        rows.sort(key=lambda r: r.created_at)
                    timelines: dict[str, list] = {
                        aid: [r.created_at for r in rows] for aid, rows in by_agent.items()
                    }

                    for sp in spans:
                        rows = by_agent.get(sp.agent_id) or []
                        if not rows:
                            continue
                        times = timelines[sp.agent_id]
                        # Use span end time (when LLM finished) to attribute to
                        # the next node-wrap audit; fall back to started_at if
                        # the span is still open.
                        sp_ts = sp.ended_at or sp.started_at
                        if sp_ts is None:
                            continue
                        idx = bisect_left(times, sp_ts)
                        if idx < len(rows):
                            nxt = rows[idx]
                            if (nxt.created_at - sp_ts).total_seconds() <= 5:
                                attrib_cost[nxt.id] += float(sp.cost_usd or 0)
                                attrib_tokens[nxt.id] += int(sp.total_tokens or 0)
                except Exception:
                    # Backfill is best-effort; never break the audit page.
                    pass

            return [
                {
                    "id": l.id, "agent": l.agent_id, "tool": l.tool_name,
                    "bu": l.bu, "role": l.user_role,
                    "allowed": l.allowed, "reason": l.reason,
                    "cost": (l.cost_usd or 0) or attrib_cost.get(l.id, 0),
                    "tokens": (l.tokens or 0) or attrib_tokens.get(l.id, 0),
                    "time": l.created_at.isoformat() if l.created_at else "",
                }
                for l in logs
            ], total


# ── v59.6 — shared session factory ──────────────────────────────────────
# Lets background modules (mascot_threat_intel, schedulers, etc.) get a
# DB session without reaching back into ``app.py`` — that import path
# created a module-level cycle (app → schedulers → mascot_threat_intel →
# app) that was only avoided via deferred-import inside function bodies.
# This factory owns its own PersistentAgentStore singleton so callers
# never have to depend on app-level state.

_shared_store: PersistentAgentStore | None = None
_shared_store_lock = threading.Lock()


def get_session() -> Session:
    """Return a new ORM Session bound to the shared PersistentAgentStore.

    Use with ``with get_session() as s:`` from any module that needs
    DB access without depending on the FastAPI app module. Lazily
    constructs the store on first call.

    Raises ``RuntimeError`` when ``ACP_DATABASE_URL`` isn't set so the
    caller can fall through to seed-only / fail-quiet behaviour (mirrors
    what ``app._db_session`` did via ``_db_available``).
    """
    global _shared_store
    if _shared_store is None:
        with _shared_store_lock:
            if _shared_store is None:  # double-checked locking
                try:
                    _shared_store = PersistentAgentStore()
                except Exception as e:  # noqa: BLE001
                    raise RuntimeError(f"Database not available: {e}") from e
    return _shared_store._Session()
