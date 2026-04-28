#!/usr/bin/env python3
"""Seed sample data for ACP Governance Dashboard — Loan Origination Scenario.

Populates: DLP/PII, Incidents, Agents (AI Registry), Audit, Traces, Control Status.
Run once: python seed_sample_data.py

Scenario: A bank's loan origination process with 5 AI agents across 3 BUs,
demonstrating PII handling (Aadhaar, PAN, SSN), incident escalation (P1-P4),
and full governance control coverage.
"""
import os, sys, json, uuid, time
from datetime import datetime, timedelta

# Add parent for imports
sys.path.insert(0, os.path.dirname(__file__))

from db import (
    Base, AgentModel, ContentViolationModel, IncidentModel,
    AuditModel, TraceSpanModel, ControlStatusModel,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DB_URL = os.environ.get("ACP_DATABASE_URL", "sqlite:///acp_dashboard.db")
engine = create_engine(DB_URL)

# Create tables if they don't exist (handles new incidents table)
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)
s = Session()

now = datetime.utcnow()
hr = lambda h: now - timedelta(hours=h)
mn = lambda m: now - timedelta(minutes=m)

print("Seeding ACP sample data — Loan Origination Scenario...")

# ═══════════════════════════════════════════════════════════
# 1. AGENTS (AI Registry) — 5 agents, 3 BUs
# ═══════════════════════════════════════════════════════════

agents_data = [
    {
        "id": "agent_loan_orig_001",
        "agent_code": "LND-01",
        "name": "loan-originator",
        "bu": "lending",
        "framework": "langgraph",
        "autonomy_tier": "TIER_2",
        "max_iterations": 25,
        "cost_budget": 10.0,
        "token_budget": 200000,
        "is_workflow": True,
        "sub_agents_json": json.dumps([
            {"name": "kyc-verifier", "role": "KYC document extraction + validation", "status": "active", "tier": "TIER_2", "calls": 45, "cost": 1.2, "budget": 3.0},
            {"name": "credit-scorer", "role": "Credit score computation + risk model", "status": "active", "tier": "TIER_1", "calls": 30, "cost": 0.8, "budget": 2.0},
            {"name": "fraud-detector", "role": "Transaction fraud pattern analysis", "status": "warning", "tier": "TIER_3", "calls": 22, "cost": 2.5, "budget": 3.0},
            {"name": "doc-generator", "role": "Loan document + offer letter generation", "status": "active", "tier": "TIER_1", "calls": 15, "cost": 0.3, "budget": 2.0},
        ]),
        "status": "running",
        "iterations": 18,
        "cost_usd": 4.8,
        "tool_calls": 112,
        "override_rate": 0.08,
        "accuracy": 0.94,
    },
    {
        "id": "agent_fraud_det_002",
        "agent_code": "RSK-01",
        "name": "fraud-detector",
        "bu": "risk",
        "framework": "crewai",
        "autonomy_tier": "TIER_3",
        "max_iterations": 50,
        "cost_budget": 8.0,
        "token_budget": 150000,
        "is_workflow": False,
        "status": "escalated",
        "iterations": 47,
        "cost_usd": 6.2,
        "tool_calls": 89,
        "override_rate": 0.22,
        "accuracy": 0.87,
    },
    {
        "id": "agent_compliance_003",
        "agent_code": "REG-01",
        "name": "compliance-checker",
        "bu": "regulatory",
        "framework": "langgraph",
        "autonomy_tier": "TIER_1",
        "max_iterations": 10,
        "cost_budget": 2.0,
        "token_budget": 50000,
        "is_workflow": False,
        "status": "active",
        "iterations": 5,
        "cost_usd": 0.3,
        "tool_calls": 18,
        "override_rate": 0.0,
        "accuracy": 0.99,
    },
]

for ad in agents_data:
    existing = s.query(AgentModel).filter_by(id=ad["id"]).first()
    if not existing:
        agent = AgentModel(**{k: v for k, v in ad.items() if k != "sub_agents_json"})
        if "sub_agents_json" in ad:
            agent.sub_agents_json = ad["sub_agents_json"]
        s.add(agent)
        print(f"  + Agent: {ad['name']} ({ad['agent_code']})")
    else:
        print(f"  ~ Agent exists: {ad['name']}")

s.commit()

# ═══════════════════════════════════════════════════════════
# 2. DLP / PII VIOLATIONS — 12 entries
# ═══════════════════════════════════════════════════════════

dlp_data = [
    # Lending BU — PII is authorized (LOG mode)
    {"agent_name": "kyc-verifier", "tool_name": "extract_aadhaar", "violation_type": "pii", "pattern_matched": "AADHAAR", "severity": "info", "content_snippet": "Aadhaar: ****-****-1234 (masked)", "direction": "output", "created_at": mn(5)},
    {"agent_name": "kyc-verifier", "tool_name": "extract_aadhaar", "violation_type": "pii", "pattern_matched": "AADHAAR", "severity": "info", "content_snippet": "Aadhaar: ****-****-5678 (masked)", "direction": "output", "created_at": mn(12)},
    {"agent_name": "kyc-verifier", "tool_name": "extract_aadhaar", "violation_type": "pii", "pattern_matched": "AADHAAR", "severity": "info", "content_snippet": "Aadhaar: ****-****-9012 (masked)", "direction": "output", "created_at": mn(30)},
    {"agent_name": "credit-scorer", "tool_name": "fetch_pan", "violation_type": "pii", "pattern_matched": "PAN", "severity": "info", "content_snippet": "PAN: ABCDE****F (masked)", "direction": "output", "created_at": mn(8)},
    {"agent_name": "credit-scorer", "tool_name": "fetch_pan", "violation_type": "pii", "pattern_matched": "PAN", "severity": "info", "content_snippet": "PAN: FGHIJ****K (masked)", "direction": "output", "created_at": mn(20)},
    # Credit card — REDACTED
    {"agent_name": "loan-originator", "tool_name": "process_payment", "violation_type": "pii", "pattern_matched": "CREDIT_CARD", "severity": "warning", "content_snippet": "Card: ****-****-****-5678 (redacted)", "direction": "input", "created_at": mn(15)},
    # Email + Phone — LOG
    {"agent_name": "compliance-checker", "tool_name": "send_notification", "violation_type": "pii", "pattern_matched": "EMAIL", "severity": "info", "content_snippet": "Email: k****@gmail.com", "direction": "output", "created_at": mn(25)},
    {"agent_name": "compliance-checker", "tool_name": "send_notification", "violation_type": "pii", "pattern_matched": "EMAIL", "severity": "info", "content_snippet": "Email: a****@sbi.co.in", "direction": "output", "created_at": mn(40)},
    {"agent_name": "kyc-verifier", "tool_name": "extract_phone", "violation_type": "pii", "pattern_matched": "PHONE", "severity": "info", "content_snippet": "Phone: +91 98****1234", "direction": "output", "created_at": mn(18)},
    {"agent_name": "loan-originator", "tool_name": "sms_verify", "violation_type": "pii", "pattern_matched": "PHONE", "severity": "info", "content_snippet": "Phone: +91 87****5678", "direction": "input", "created_at": mn(35)},
    # BLOCKED — credential leak
    {"agent_name": "fraud-detector", "tool_name": "query_external_api", "violation_type": "credential", "pattern_matched": "API_KEY", "severity": "critical", "content_snippet": "Authorization: Bearer sk-****LEAKED", "direction": "output", "created_at": mn(3)},
    # BLOCKED — data residency violation
    {"agent_name": "loan-originator", "tool_name": "cross_border_check", "violation_type": "pii", "pattern_matched": "SSN", "severity": "critical", "content_snippet": "SSN: ***-**-1234 sent to IN endpoint (blocked)", "direction": "output", "created_at": mn(45)},
]

for d in dlp_data:
    v = ContentViolationModel(id=uuid.uuid4().hex[:12], **d)
    s.add(v)
print(f"  + DLP violations: {len(dlp_data)}")

s.commit()

# ═══════════════════════════════════════════════════════════
# 3. INCIDENTS — 6 entries (P1-P4)
# ═══════════════════════════════════════════════════════════

incidents_data = [
    # P1 — OPEN (API key leaked)
    {"id": "INC-P1-001", "incident_type": "CREDENTIAL_LEAK", "severity": "P1",
     "agent_name": "fraud-detector", "bu": "risk",
     "title": "API key leaked in fraud-detector output",
     "details": "Q25 PII Scanner detected API key (sk-****) in tool output to external API. Agent auto-paused. CISO notified.",
     "status": "OPEN", "assigned_to": "CISO", "sla_target_minutes": 5, "created_at": mn(3)},
    # P1 — RESOLVED (data residency)
    {"id": "INC-P1-002", "incident_type": "DATA_RESIDENCY_VIOLATION", "severity": "P1",
     "agent_name": "loan-originator", "bu": "lending",
     "title": "SSN data sent to India endpoint — residency violation",
     "details": "Q26 Data Residency blocked SSN (US jurisdiction) from being transmitted to IN-region endpoint. Action blocked, no data leaked.",
     "status": "RESOLVED", "assigned_to": "DPO", "sla_target_minutes": 5,
     "created_at": mn(45), "resolved_at": mn(42), "resolution_notes": "Cross-border routing rule updated. SSN now routed only to US-region endpoint."},
    # P2 — ACKNOWLEDGED (budget exceeded)
    {"id": "INC-P2-001", "incident_type": "BUDGET_EXCEEDED_200PCT", "severity": "P2",
     "agent_name": "fraud-detector", "bu": "risk",
     "title": "Fraud-detector cost exceeded 200% of budget ($6.20 / $3.00)",
     "details": "Q11 Cost Gate triggered hard block at 200% utilization. Agent was running complex pattern analysis across 50 iterations. BU head notified for budget extension approval.",
     "status": "ACKNOWLEDGED", "assigned_to": "BU Head - Risk", "sla_target_minutes": 30, "created_at": mn(60), "acknowledged_at": mn(55)},
    # P2 — RESOLVED (agent killed)
    {"id": "INC-P2-002", "incident_type": "AGENT_KILLED", "severity": "P2",
     "agent_name": "fraud-detector", "bu": "risk",
     "title": "Fraud-detector killed after 47/50 iterations — loop suspected",
     "details": "Q1 Loop Guard detected potential infinite loop. Agent killed by operator after manual review. Root cause: recursive retry logic in cross-reference check.",
     "status": "RESOLVED", "assigned_to": "Platform Ops", "sla_target_minutes": 30,
     "created_at": hr(2), "resolved_at": hr(2) + timedelta(minutes=15), "resolution_notes": "Retry logic fixed. Max retries set to 3 per tool call."},
    # P3 — INVESTIGATING (SLA breach)
    {"id": "INC-P3-001", "incident_type": "SLA_BREACH_5X", "severity": "P3",
     "agent_name": "credit-scorer", "bu": "lending",
     "title": "Credit-scorer SLA breached 5x — response time > 30s",
     "details": "Q22 SLA Monitor detected p95 latency at 32s (target: 6s). 5 consecutive breaches in 1 hour. External credit bureau API is slow.",
     "status": "INVESTIGATING", "assigned_to": "Platform Ops", "sla_target_minutes": 240, "created_at": hr(3)},
    # P4 — OPEN (model drift)
    {"id": "INC-P4-001", "incident_type": "MODEL_DRIFT", "severity": "P4",
     "agent_name": "credit-scorer", "bu": "lending",
     "title": "Credit-scorer accuracy drifted from 95% to 87% over 7 days",
     "details": "Q10 Drift Monitor detected 8% accuracy drop. Override rate increased from 5% to 12%. Model may need retraining on updated bureau data.",
     "status": "OPEN", "assigned_to": "", "sla_target_minutes": 1440, "created_at": hr(6)},
]

for d in incidents_data:
    existing = s.query(IncidentModel).filter_by(id=d["id"]).first()
    if not existing:
        inc = IncidentModel(**d)
        s.add(inc)
        print(f"  + Incident: {d['id']} ({d['severity']}) — {d['title'][:50]}")
    else:
        print(f"  ~ Incident exists: {d['id']}")

s.commit()

# ═══════════════════════════════════════════════════════════
# 4. AUDIT ENTRIES — 20 tool calls
# ═══════════════════════════════════════════════════════════

audit_data = [
    {"agent_id": "agent_loan_orig_001", "tool_name": "extract_aadhaar", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.05, "tokens": 250, "created_at": mn(5)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "fetch_pan", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.03, "tokens": 180, "created_at": mn(8)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "credit_bureau_query", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.12, "tokens": 520, "created_at": mn(10)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "calculate_emi", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.02, "tokens": 100, "created_at": mn(12)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "generate_offer_letter", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.08, "tokens": 800, "created_at": mn(15)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "process_payment", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "Credit card redacted by Q25", "cost_usd": 0.04, "tokens": 200, "created_at": mn(15)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "cross_border_check", "bu": "lending", "user_role": "TIER_2", "allowed": False, "reason": "Q26: SSN (US) cannot be sent to IN-region endpoint", "cost_usd": 0.0, "tokens": 0, "created_at": mn(45)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "sms_verify", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.01, "tokens": 50, "created_at": mn(35)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "query_external_api", "bu": "risk", "user_role": "TIER_3", "allowed": False, "reason": "Q25: API key detected in output — blocked", "cost_usd": 0.0, "tokens": 0, "created_at": mn(3)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "analyze_pattern", "bu": "risk", "user_role": "TIER_3", "allowed": True, "reason": "", "cost_usd": 0.15, "tokens": 1200, "created_at": mn(6)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "flag_suspicious", "bu": "risk", "user_role": "TIER_3", "allowed": True, "reason": "", "cost_usd": 0.08, "tokens": 400, "created_at": mn(9)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "cross_reference_db", "bu": "risk", "user_role": "TIER_3", "allowed": True, "reason": "", "cost_usd": 0.20, "tokens": 900, "created_at": mn(12)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "escalate_to_human", "bu": "risk", "user_role": "TIER_3", "allowed": True, "reason": "Q6: TIER_3 action escalated", "cost_usd": 0.01, "tokens": 80, "created_at": mn(15)},
    {"agent_id": "agent_compliance_003", "tool_name": "check_rbi_compliance", "bu": "regulatory", "user_role": "TIER_1", "allowed": True, "reason": "", "cost_usd": 0.02, "tokens": 150, "created_at": mn(20)},
    {"agent_id": "agent_compliance_003", "tool_name": "verify_gdpr_consent", "bu": "regulatory", "user_role": "TIER_1", "allowed": True, "reason": "", "cost_usd": 0.03, "tokens": 200, "created_at": mn(22)},
    {"agent_id": "agent_compliance_003", "tool_name": "audit_trail_export", "bu": "regulatory", "user_role": "TIER_1", "allowed": True, "reason": "", "cost_usd": 0.01, "tokens": 100, "created_at": mn(25)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "verify_employment", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.06, "tokens": 350, "created_at": mn(28)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "property_valuation", "bu": "lending", "user_role": "TIER_2", "allowed": True, "reason": "", "cost_usd": 0.10, "tokens": 600, "created_at": mn(30)},
    {"agent_id": "agent_fraud_det_002", "tool_name": "velocity_check", "bu": "risk", "user_role": "TIER_3", "allowed": True, "reason": "", "cost_usd": 0.05, "tokens": 300, "created_at": mn(32)},
    {"agent_id": "agent_loan_orig_001", "tool_name": "disbursement_init", "bu": "lending", "user_role": "TIER_2", "allowed": False, "reason": "Q6: Disbursement requires CIO approval (TIER_2 limit)", "cost_usd": 0.0, "tokens": 0, "created_at": mn(2)},
]

for d in audit_data:
    a = AuditModel(id=uuid.uuid4().hex[:12], **d)
    s.add(a)
print(f"  + Audit entries: {len(audit_data)}")

s.commit()

# ═══════════════════════════════════════════════════════════
# 5. TRACE SPANS — 15 entries
# ═══════════════════════════════════════════════════════════

trace_data = [
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "extract_aadhaar", "span_type": "tool_call", "total_tokens": 250, "cost_usd": 0.05, "duration_ms": 1200, "status": "completed", "started_at": mn(5)},
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "kyc-verifier", "bu": "lending", "name": "claude-3-haiku-call", "span_type": "llm_call", "llm_model": "claude-3-haiku", "prompt_tokens": 150, "completion_tokens": 100, "total_tokens": 250, "cost_usd": 0.02, "duration_ms": 800, "status": "completed", "started_at": mn(5)},
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "credit-scorer", "bu": "lending", "name": "credit_bureau_query", "span_type": "tool_call", "total_tokens": 520, "cost_usd": 0.12, "duration_ms": 3200, "status": "completed", "started_at": mn(10)},
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "calculate_emi", "span_type": "node", "total_tokens": 100, "cost_usd": 0.02, "duration_ms": 200, "status": "completed", "started_at": mn(12)},
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "doc-generator", "bu": "lending", "name": "gpt-4o-mini-call", "span_type": "llm_call", "llm_model": "gpt-4o-mini", "prompt_tokens": 500, "completion_tokens": 300, "total_tokens": 800, "cost_usd": 0.08, "duration_ms": 2500, "status": "completed", "started_at": mn(15)},
    {"trace_id": "tr-loan-001", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "disbursement_decision", "span_type": "decision", "total_tokens": 200, "cost_usd": 0.03, "duration_ms": 500, "status": "completed", "started_at": mn(2)},
    {"trace_id": "tr-fraud-001", "agent_id": "agent_fraud_det_002", "agent_name": "fraud-detector", "bu": "risk", "name": "analyze_pattern", "span_type": "tool_call", "total_tokens": 1200, "cost_usd": 0.15, "duration_ms": 4500, "status": "completed", "started_at": mn(6)},
    {"trace_id": "tr-fraud-001", "agent_id": "agent_fraud_det_002", "agent_name": "fraud-detector", "bu": "risk", "name": "claude-3-opus-call", "span_type": "llm_call", "llm_model": "claude-3-opus", "prompt_tokens": 800, "completion_tokens": 400, "total_tokens": 1200, "cost_usd": 0.15, "duration_ms": 5200, "status": "completed", "started_at": mn(6)},
    {"trace_id": "tr-fraud-001", "agent_id": "agent_fraud_det_002", "agent_name": "fraud-detector", "bu": "risk", "name": "query_external_api", "span_type": "tool_call", "total_tokens": 0, "cost_usd": 0.0, "duration_ms": 150, "status": "failed", "error": "Q25: API key in output — blocked", "started_at": mn(3)},
    {"trace_id": "tr-fraud-001", "agent_id": "agent_fraud_det_002", "agent_name": "fraud-detector", "bu": "risk", "name": "cross_reference_db", "span_type": "tool_call", "total_tokens": 900, "cost_usd": 0.20, "duration_ms": 6000, "status": "completed", "started_at": mn(12)},
    {"trace_id": "tr-comply-001", "agent_id": "agent_compliance_003", "agent_name": "compliance-checker", "bu": "regulatory", "name": "check_rbi_compliance", "span_type": "tool_call", "total_tokens": 150, "cost_usd": 0.02, "duration_ms": 900, "status": "completed", "started_at": mn(20)},
    {"trace_id": "tr-comply-001", "agent_id": "agent_compliance_003", "agent_name": "compliance-checker", "bu": "regulatory", "name": "verify_gdpr_consent", "span_type": "tool_call", "total_tokens": 200, "cost_usd": 0.03, "duration_ms": 1100, "status": "completed", "started_at": mn(22)},
    {"trace_id": "tr-loan-002", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "cross_border_check", "span_type": "tool_call", "total_tokens": 0, "cost_usd": 0.0, "duration_ms": 80, "status": "failed", "error": "Q26: Data residency violation — SSN to IN endpoint blocked", "started_at": mn(45)},
    {"trace_id": "tr-loan-002", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "property_valuation", "span_type": "tool_call", "total_tokens": 600, "cost_usd": 0.10, "duration_ms": 2800, "status": "completed", "started_at": mn(30)},
    {"trace_id": "tr-loan-002", "agent_id": "agent_loan_orig_001", "agent_name": "loan-originator", "bu": "lending", "name": "verify_employment", "span_type": "tool_call", "total_tokens": 350, "cost_usd": 0.06, "duration_ms": 1800, "status": "completed", "started_at": mn(28)},
]

for d in trace_data:
    t = TraceSpanModel(id=f"sp_{uuid.uuid4().hex[:10]}", **d)
    s.add(t)
print(f"  + Trace spans: {len(trace_data)}")

s.commit()

# ═══════════════════════════════════════════════════════════
# 6. CONTROL STATUS — per-agent control states
# ═══════════════════════════════════════════════════════════

controls = [
    # Loan originator — most controls active
    ("agent_loan_orig_001", "Q1_LoopGuard", "active", {"iterations": 18, "max": 25}),
    ("agent_loan_orig_001", "Q11_Cost", "active", {"utilization_pct": 48, "budget": 10.0, "spent": 4.8}),
    ("agent_loan_orig_001", "Q25_PII", "active", {"mode": "log", "detections": 8, "blocked": 1}),
    ("agent_loan_orig_001", "Q26_Residency", "warning", {"violations": 1, "region": "IN"}),
    ("agent_loan_orig_001", "Q6_Autonomy", "active", {"tier": "TIER_2", "approvals_pending": 1}),
    ("agent_loan_orig_001", "Q4_Tracing", "active", {"spans": 8, "decisions": 1}),
    ("agent_loan_orig_001", "Q22_SLA", "active", {"p95_ms": 2500, "target_ms": 6000}),
    ("agent_loan_orig_001", "Q19_Consent", "active", {"consents_verified": 3}),
    # Fraud detector — warnings
    ("agent_fraud_det_002", "Q1_LoopGuard", "warning", {"iterations": 47, "max": 50}),
    ("agent_fraud_det_002", "Q11_Cost", "warning", {"utilization_pct": 207, "budget": 3.0, "spent": 6.2}),
    ("agent_fraud_det_002", "Q25_PII", "warning", {"mode": "block", "detections": 1, "blocked": 1}),
    ("agent_fraud_det_002", "Q8_Security", "warning", {"credential_leak_detected": True}),
    ("agent_fraud_det_002", "Q6_Autonomy", "active", {"tier": "TIER_3", "all_actions_require_approval": True}),
    ("agent_fraud_det_002", "Q10_Drift", "warning", {"accuracy_current": 0.87, "accuracy_baseline": 0.95}),
    # Compliance — all green
    ("agent_compliance_003", "Q1_LoopGuard", "active", {"iterations": 5, "max": 10}),
    ("agent_compliance_003", "Q13_Compliance", "active", {"frameworks": ["RBI", "GDPR", "EU_AI_ACT"]}),
    ("agent_compliance_003", "Q4_Tracing", "active", {"spans": 2}),
    ("agent_compliance_003", "Q15_Explainability", "active", {"cot_logs": 5}),
    # Q28-Q35: Loan originator — all healthy
    ("agent_loan_orig_001", "Q28_Hallucination", "active", {"threshold": 0.7, "claims_checked": 14, "ungrounded": 0}),
    ("agent_loan_orig_001", "Q29_InjectionFW", "active", {"scans": 112, "injections_blocked": 0}),
    ("agent_loan_orig_001", "Q30_ToolPerms", "active", {"policy_source": "agent_policy", "denials": 0}),
    ("agent_loan_orig_001", "Q31_MemoryGov", "active", {"entries": 8, "pii_entries": 2, "expired": 0}),
    ("agent_loan_orig_001", "Q32_Provenance", "active", {"tagged_outputs": 18, "chain_length": 4}),
    ("agent_loan_orig_001", "Q33_RateLimiter", "active", {"current_rate": 45, "limit": 100}),
    ("agent_loan_orig_001", "Q34_Confidentiality", "active", {"classifications": 18, "restricted_blocked": 1}),
    ("agent_loan_orig_001", "Q35_DataFlow", "active", {"total_flows": 12, "blocked": 0, "tainted": 2}),
    # Q28-Q35: Fraud detector — some warnings
    ("agent_fraud_det_002", "Q28_Hallucination", "warning", {"threshold": 0.7, "claims_checked": 47, "ungrounded": 5}),
    ("agent_fraud_det_002", "Q29_InjectionFW", "warning", {"scans": 92, "injections_blocked": 2}),
    ("agent_fraud_det_002", "Q30_ToolPerms", "active", {"policy_source": "bu_policy", "denials": 1}),
    ("agent_fraud_det_002", "Q31_MemoryGov", "active", {"entries": 22, "pii_entries": 8, "expired": 0}),
    ("agent_fraud_det_002", "Q32_Provenance", "active", {"tagged_outputs": 35, "chain_length": 6}),
    ("agent_fraud_det_002", "Q33_RateLimiter", "warning", {"current_rate": 88, "limit": 100, "burst_detected": True}),
    ("agent_fraud_det_002", "Q34_Confidentiality", "active", {"classifications": 35, "restricted_blocked": 3}),
    ("agent_fraud_det_002", "Q35_DataFlow", "warning", {"total_flows": 8, "blocked": 2, "tainted": 4}),
    # Q28-Q35: Compliance — all green
    ("agent_compliance_003", "Q28_Hallucination", "active", {"threshold": 0.8, "claims_checked": 6, "ungrounded": 0}),
    ("agent_compliance_003", "Q29_InjectionFW", "active", {"scans": 15, "injections_blocked": 0}),
    ("agent_compliance_003", "Q34_Confidentiality", "active", {"classifications": 6, "restricted_blocked": 0}),
    ("agent_compliance_003", "Q35_DataFlow", "active", {"total_flows": 3, "blocked": 0, "tainted": 0}),
]

for agent_id, name, status, details in controls:
    cs = ControlStatusModel(
        id=f"{agent_id}_{name}",
        agent_id=agent_id,
        control_name=name,
        status=status,
        details_json=json.dumps(details),
        updated_at=now,
    )
    existing = s.query(ControlStatusModel).filter_by(id=cs.id).first()
    if existing:
        existing.status = status
        existing.details_json = json.dumps(details)
        existing.updated_at = now
    else:
        s.add(cs)
print(f"  + Control statuses: {len(controls)}")

s.commit()
s.close()

print("\nSample data seeded successfully!")
print("  Agents: 3 new (+ 2 existing = 5 total)")
print("  DLP violations: 12")
print("  Incidents: 6 (P1:2, P2:2, P3:1, P4:1)")
print("  Audit entries: 20")
print("  Trace spans: 15")
print("  Control statuses: 38 (Q1-Q36, 36 active)")
print("\nRefresh the dashboard to see populated pages:")
print("  /dlp         — 12 PII violations")
print("  /incidents   — 6 incidents with SLA timers")
print("  /ai-registry — 5 agents")
print("  /vulnops     — scan stats")
print("  /agents      — 5 agents with sub-agents + workflow")
