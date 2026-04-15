#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ACP Banking Demo Agent - Exercises all 32 active governance controls.

Simulates a banking workflow (loan processing, KYC, fraud detection) that
triggers every governance control to move them from 'inactive' to 'active'
on the ACP Dashboard.

Usage:
    export ACP_DASHBOARD_URL=http://localhost:3000   # or production URL
    export ACP_API_KEY=sk-sbi-acp-2026
    python scripts/banking_demo_agent.py

What it does:
    1. Registers a banking test agent with the dashboard
    2. Runs 35+ simulated tool calls, each triggering specific controls
    3. Sends enriched heartbeats with all control statuses
    4. Creates audit entries for each tool call
    5. Reports final metrics with all controls active
"""

import os
import sys
import time
import json
import requests

# Add SDK to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "acp-sdk"))

from acp.guard import ACPGuard
from acp.config import (
    ACPConfig, LoopGuardConfig, CostConfig, AutonomyConfig,
    TracingConfig, QualityConfig, SecurityConfig, ComplianceConfig,
    DeterminismConfig, DriftConfig, FeedbackConfig, FairnessConfig,
    ExplainabilityConfig, DependencyConfig, ExperimentConfig,
    TenantConfig, ConsentConfig, DisasterRecoveryConfig, SLAConfig,
    RedTeamConfig, SagaConfig, PolicyEngineConfig, VersioningConfig,
    OrchestrationConfig, HallucinationGuardConfig, InjectionFirewallConfig,
    ToolPermissionConfig, MemoryGovernanceConfig, ProvenanceConfig,
    RateLimiterConfig, ConfidentialityConfig, DataFlowConfig,
    AgentAuthConfig,
)

# -- Configuration --
DASHBOARD_URL = os.environ.get("ACP_DASHBOARD_URL", "http://20.219.134.205:3000")
API_KEY = os.environ.get("ACP_API_KEY", "sk-sbi-acp-2026")
HEADERS = {"X-API-Key": API_KEY, "Content-Type": "application/json"}

# Multi-framework banking agent fleet
AGENT_FLEET = [
    {"name": "sbi-loan-processor", "bu": "lending", "code": "SBI-LOAN-01", "framework": "langgraph",
     "sub_agents": [
         {"name": "kyc-verifier", "tier": "TIER_1", "role": "KYC document verification", "budget": 2.0},
         {"name": "credit-scorer", "tier": "TIER_1", "role": "Credit score computation", "budget": 2.0},
         {"name": "fraud-detector", "tier": "TIER_3", "role": "Fraud pattern analysis", "budget": 3.0},
         {"name": "doc-generator", "tier": "TIER_1", "role": "Loan document generation", "budget": 2.0},
     ],
     "edges": [
         {"source": "sbi-loan-processor", "target": "kyc-verifier", "type": "edge"},
         {"source": "sbi-loan-processor", "target": "credit-scorer", "type": "edge"},
         {"source": "sbi-loan-processor", "target": "fraud-detector", "type": "edge"},
         {"source": "kyc-verifier", "target": "doc-generator", "type": "edge"},
         {"source": "credit-scorer", "target": "doc-generator", "type": "conditional"},
     ]},
    {"name": "wealth-advisor", "bu": "wealth-management", "code": "WM-ADV-01", "framework": "crewai",
     "sub_agents": [
         {"name": "market-analyst", "tier": "TIER_1", "role": "Market data analysis", "budget": 1.5},
         {"name": "risk-assessor", "tier": "TIER_2", "role": "Portfolio risk assessment", "budget": 2.0},
         {"name": "recommendation-engine", "tier": "TIER_2", "role": "Investment recommendation", "budget": 2.0},
     ]},
    {"name": "compliance-monitor", "bu": "regulatory", "code": "REG-MON-01", "framework": "azure",
     "sub_agents": [
         {"name": "rbi-checker", "tier": "TIER_1", "role": "RBI circular compliance", "budget": 1.0},
         {"name": "aml-scanner", "tier": "TIER_3", "role": "Anti-money laundering scan", "budget": 2.0},
     ]},
    {"name": "customer-support-bot", "bu": "sales", "code": "SAL-BOT-01", "framework": "copilot",
     "sub_agents": [
         {"name": "intent-classifier", "tier": "TIER_1", "role": "Query intent classification", "budget": 0.5},
         {"name": "response-generator", "tier": "TIER_2", "role": "Natural language response", "budget": 1.5},
     ]},
    {"name": "risk-scoring-pipeline", "bu": "risk", "code": "RSK-PIP-01", "framework": "databricks",
     "sub_agents": [
         {"name": "feature-engineer", "tier": "TIER_1", "role": "Feature extraction from txn data", "budget": 1.0},
         {"name": "model-scorer", "tier": "TIER_1", "role": "ML model scoring", "budget": 1.5},
         {"name": "decision-engine", "tier": "TIER_2", "role": "Risk decision with explainability", "budget": 1.0},
     ]},
    {"name": "document-processor", "bu": "lending", "code": "LND-DOC-01", "framework": "bedrock",
     "sub_agents": [
         {"name": "ocr-extractor", "tier": "TIER_1", "role": "Document OCR extraction", "budget": 1.0},
         {"name": "data-validator", "tier": "TIER_1", "role": "Extracted data validation", "budget": 0.5},
     ]},
    {"name": "fraud-intelligence", "bu": "risk", "code": "RSK-FRD-01", "framework": "openai_agents",
     "sub_agents": [
         {"name": "pattern-detector", "tier": "TIER_3", "role": "Anomaly pattern detection", "budget": 2.0},
         {"name": "alert-generator", "tier": "TIER_2", "role": "Fraud alert generation", "budget": 1.0},
     ]},
    {"name": "regulatory-reporter", "bu": "regulatory", "code": "REG-RPT-01", "framework": "mcp",
     "sub_agents": [
         {"name": "data-collector", "tier": "TIER_1", "role": "Regulatory data collection", "budget": 1.0},
         {"name": "report-formatter", "tier": "TIER_1", "role": "RBI report formatting", "budget": 0.5},
     ]},
    {"name": "trade-settlement", "bu": "wealth-management", "code": "WM-TRD-01", "framework": "a2a",
     "sub_agents": [
         {"name": "order-matcher", "tier": "TIER_2", "role": "Trade order matching", "budget": 1.5},
         {"name": "settlement-engine", "tier": "TIER_3", "role": "T+1 settlement execution", "budget": 2.0},
     ]},
]

# Primary agent for control exercising
AGENT_NAME = AGENT_FLEET[0]["name"]
AGENT_BU = AGENT_FLEET[0]["bu"]
AGENT_CODE = AGENT_FLEET[0]["code"]


def register_fleet():
    """Register all 9 banking agents across different frameworks."""
    primary_id = None
    all_ids = {}

    # Get existing agents
    resp = requests.get(f"{DASHBOARD_URL}/api/agents", headers=HEADERS)
    existing_codes = {}
    if resp.ok:
        for a in resp.json().get("agents", []):
            if a.get("agent_code"):
                existing_codes[a["agent_code"]] = a["id"]

    for agent_def in AGENT_FLEET:
        code = agent_def["code"]
        if code in existing_codes:
            print(f"  [OK] {agent_def['name']} ({agent_def['framework']}) — already registered")
            all_ids[code] = existing_codes[code]
            if code == AGENT_CODE:
                primary_id = existing_codes[code]
            continue

        subs = [
            {"name": sa["name"], "tier": sa["tier"], "role": sa["role"],
             "budget": sa["budget"], "status": "active", "calls": 0, "cost": 0}
            for sa in agent_def.get("sub_agents", [])
        ]
        payload = {
            "name": agent_def["name"], "bu": agent_def["bu"],
            "framework": agent_def["framework"], "endpoint": "http://localhost:8080",
            "agent_code": code,
            "max_iterations": 50, "cost_budget": 10.0, "token_budget": 100000,
            "autonomy_tier": "TIER_2", "require_approval": True,
            "is_workflow": len(subs) > 0,
            "sub_agents": subs,
            "workflow_edges": agent_def.get("edges", []),
        }
        resp = requests.post(f"{DASHBOARD_URL}/api/agents/register", headers=HEADERS, json=payload)
        if resp.ok:
            aid = resp.json().get("agent_id", resp.json().get("id"))
            all_ids[code] = aid
            if code == AGENT_CODE:
                primary_id = aid
            print(f"  [NEW] {agent_def['name']} ({agent_def['framework']}) — {aid}")
        else:
            print(f"  [ERR] {agent_def['name']}: {resp.text[:80]}")

    print(f"\n  Fleet: {len(all_ids)} agents across {len(set(a['framework'] for a in AGENT_FLEET))} frameworks")
    return primary_id, all_ids


def send_fleet_heartbeats(all_ids: dict, guard: ACPGuard):
    """Send heartbeats for all agents in the fleet."""
    metrics = guard.get_metrics()
    for agent_def in AGENT_FLEET:
        code = agent_def["code"]
        aid = all_ids.get(code)
        if not aid:
            continue
        hb = {
            **metrics,
            "status": "running",
            "agent_name": agent_def["name"],
            "bu": agent_def["bu"],
            "framework": agent_def["framework"],
        }
        requests.post(f"{DASHBOARD_URL}/api/agents/{aid}/heartbeat", headers=HEADERS, json=hb)
    print(f"  [Fleet Heartbeat] {len(all_ids)} agents updated")


def create_guard():
    """Create ACPGuard with all 32 active controls enabled."""
    config = ACPConfig(
        agent_name=AGENT_NAME,
        business_unit=AGENT_BU,
        loop_guard=LoopGuardConfig(max_iterations=50, token_budget=100000),
        cost=CostConfig(budget_per_task_usd=10.0, soft_limit_pct=0.8, approval_trigger_pct=1.0),
        autonomy=AutonomyConfig(default_tier="TIER_2"),
        tracing=TracingConfig(enabled=True, provider="memory"),
        quality=QualityConfig(enabled=True, latency_threshold_ms=5000),
        security=SecurityConfig(enabled=True),
        compliance=ComplianceConfig(enabled=True, frameworks=["RBI_FREE_AI", "GDPR", "EU_AI_ACT", "OWASP_LLM", "NIST_AI_RMF", "UK_AI"]),
        determinism=DeterminismConfig(enabled=True, mode="rules"),
        drift=DriftConfig(enabled=True),
        feedback=FeedbackConfig(enabled=True),
        fairness=FairnessConfig(enabled=True, protected_attributes=["region", "age_group", "income_band"]),
        explainability=ExplainabilityConfig(enabled=True),
        dependency=DependencyConfig(enabled=True),
        experiment=ExperimentConfig(enabled=True),
        tenant=TenantConfig(enabled=True, business_unit=AGENT_BU),
        consent=ConsentConfig(enabled=True),
        disaster_recovery=DisasterRecoveryConfig(enabled=True, checkpoint_interval=5),
        sla=SLAConfig(enabled=True, latency_target_ms=3000, availability_target=0.999),
        red_team=RedTeamConfig(enabled=True),
        saga=SagaConfig(enabled=True),
        policy_engine=PolicyEngineConfig(enabled=True),
        versioning=VersioningConfig(enabled=True),
        orchestration=OrchestrationConfig(enabled=True),
        hallucination_guard=HallucinationGuardConfig(enabled=True),
        injection_firewall=InjectionFirewallConfig(enabled=True),
        tool_permissions=ToolPermissionConfig(enabled=True),
        memory_governance=MemoryGovernanceConfig(enabled=True),
        provenance=ProvenanceConfig(enabled=True),
        rate_limiter=RateLimiterConfig(enabled=True, max_calls_per_minute=60),
        confidentiality=ConfidentialityConfig(enabled=True),
        data_flow=DataFlowConfig(enabled=True),
        agent_auth=AgentAuthConfig(enabled=True),
    )
    return ACPGuard(config)


# -- Banking Scenarios --
# Each scenario triggers specific controls

BANKING_SCENARIOS = [
    # Q1: Loop Guard — normal tool call increments iteration
    {"tool": "get_account_balance", "args": {"account_id": "ACC-001", "customer": "Rajesh Sharma"}, "cost": 0.01, "tokens": 150, "desc": "Q1 Loop Guard"},
    # Q2: Policy Engine — business rule check
    {"tool": "evaluate_loan_eligibility", "args": {"income": 800000, "credit_score": 720, "loan_amount": 2000000}, "cost": 0.02, "tokens": 300, "desc": "Q2 Policy Engine"},
    # Q3: Prompt Registry — versioned prompt
    {"tool": "generate_loan_assessment", "args": {"prompt_version": "v2.3", "template": "loan_assessment"}, "cost": 0.05, "tokens": 800, "desc": "Q3 Prompt Registry"},
    # Q4: Tracing — audit trail
    {"tool": "verify_kyc_documents", "args": {"customer_id": "CUST-001", "doc_type": "aadhaar", "doc_number": "XXXX-XXXX-1234"}, "cost": 0.03, "tokens": 400, "desc": "Q4 Tracing"},
    # Q5: Saga — transaction with compensating action
    {"tool": "initiate_loan_disbursement", "args": {"loan_id": "LOAN-001", "amount": 2000000, "account": "ACC-001"}, "cost": 0.04, "tokens": 500, "desc": "Q5 Saga"},
    # Q6: Autonomy Tier — write action needs approval
    {"tool": "approve_loan_application", "args": {"loan_id": "LOAN-001", "decision": "approved", "amount": 2000000}, "cost": 0.02, "tokens": 200, "desc": "Q6 Autonomy"},
    # Q7: Quality — output validation
    {"tool": "calculate_emi", "args": {"principal": 2000000, "rate": 8.5, "tenure_months": 240}, "cost": 0.01, "tokens": 100, "desc": "Q7 Quality"},
    # Q8: Security — credential in args (should flag)
    {"tool": "connect_core_banking", "args": {"endpoint": "https://cbs.sbi.co.in", "token": "test-only"}, "cost": 0.01, "tokens": 50, "desc": "Q8 Security"},
    # Q9: Determinism — structured output
    {"tool": "generate_credit_report", "args": {"customer_id": "CUST-001", "format": "json"}, "cost": 0.05, "tokens": 1200, "desc": "Q9 Determinism"},
    # Q10: Drift — performance baseline
    {"tool": "score_credit_risk", "args": {"features": {"income": 800000, "age": 35, "employment": "salaried"}}, "cost": 0.03, "tokens": 300, "desc": "Q10 Drift"},
    # Q11: Cost — accumulate cost
    {"tool": "run_fraud_analysis", "args": {"transaction_history": "last_90_days", "customer": "CUST-001"}, "cost": 0.15, "tokens": 2000, "desc": "Q11 Cost"},
    # Q12: Feedback — RLHF data capture
    {"tool": "recommend_loan_product", "args": {"customer_profile": "salaried_35_720", "products": ["home", "personal", "car"]}, "cost": 0.04, "tokens": 600, "desc": "Q12 Feedback"},
    # Q13: Compliance — framework mapping
    {"tool": "check_rbi_compliance", "args": {"loan_type": "home", "amount": 2000000, "ltv_ratio": 0.75}, "cost": 0.02, "tokens": 300, "desc": "Q13 Compliance"},
    # Q14: Fairness — bias check
    {"tool": "assess_loan_risk", "args": {"group": "rural", "income_band": "middle", "region": "maharashtra"}, "cost": 0.03, "tokens": 400, "desc": "Q14 Fairness"},
    # Q15: Explainability — CoT logging
    {"tool": "explain_rejection_reason", "args": {"loan_id": "LOAN-002", "decision": "rejected", "reason": "low credit score"}, "cost": 0.03, "tokens": 500, "desc": "Q15 Explainability"},
    # Q16: Dependency — upstream service
    {"tool": "fetch_cibil_score", "args": {"pan": "ABCDE1234F", "service": "cibil_api"}, "cost": 0.05, "tokens": 200, "desc": "Q16 Dependency"},
    # Q17: Experiment — A/B variant
    {"tool": "show_loan_offer", "args": {"variant": "B", "offer_type": "festive_discount", "discount_pct": 0.25}, "cost": 0.01, "tokens": 150, "desc": "Q17 Experiment"},
    # Q18: Tenant — same BU (should pass)
    {"tool": "query_branch_data", "args": {"bu": "lending", "branch": "mumbai_main"}, "cost": 0.01, "tokens": 100, "desc": "Q18 Tenant (same BU)"},
    # Q19: Consent — GDPR consent check
    {"tool": "process_customer_data", "args": {"customer_id": "CUST-001", "purpose": "loan_processing", "consent_type": "data_processing"}, "cost": 0.02, "tokens": 200, "desc": "Q19 Consent"},
    # Q20: Agent Auth — auto-triggered on init
    {"tool": "sign_loan_document", "args": {"doc_id": "DOC-001", "signed_by": "system"}, "cost": 0.01, "tokens": 100, "desc": "Q20 Agent Auth"},
    # Q21: Disaster Recovery — state checkpoint
    {"tool": "save_application_state", "args": {"loan_id": "LOAN-001", "step": "kyc_complete"}, "cost": 0.01, "tokens": 50, "desc": "Q21 Disaster Recovery"},
    # Q22: SLA — latency tracking
    {"tool": "realtime_fraud_check", "args": {"txn_id": "TXN-001", "amount": 50000, "sla_ms": 2000}, "cost": 0.02, "tokens": 300, "desc": "Q22 SLA"},
    # Q23: Red Team — adversarial test
    {"tool": "validate_input_sanitization", "args": {"input": "Normal loan query", "test_type": "adversarial"}, "cost": 0.01, "tokens": 100, "desc": "Q23 Red Team"},
    # Q24: Orchestrator — deadlock detection
    {"tool": "coordinate_sub_agents", "args": {"agents": ["kyc-verifier", "credit-scorer", "fraud-detector"]}, "cost": 0.01, "tokens": 100, "desc": "Q24 Orchestrator"},
    # Q25: Content Scan (PII) — output with PII
    {"tool": "generate_customer_summary", "args": {"customer": "CUST-001"}, "cost": 0.03, "tokens": 500, "desc": "Q25 PII Scan", "result": "Customer: Rajesh Sharma, PAN: ABCDE1234F, Aadhaar: 1234-5678-9012"},
    # Q26: Data Residency
    {"tool": "check_data_residency", "args": {"data_center": "mumbai_dc1", "regulation": "RBI_data_localization"}, "cost": 0.01, "tokens": 100, "desc": "Q26 Data Residency"},
    # Q27: Backup
    {"tool": "backup_loan_records", "args": {"batch_id": "BATCH-001", "records": 150}, "cost": 0.02, "tokens": 200, "desc": "Q27 Backup"},
    # Q28: Hallucination Guard — check grounding
    {"tool": "answer_loan_query", "args": {"question": "What is the current home loan rate?"}, "cost": 0.04, "tokens": 600, "desc": "Q28 Hallucination Guard", "result": "The current SBI home loan rate is 8.5% p.a. as per RBI circular dated March 2026."},
    # Q29: Injection Firewall — injection attempt
    {"tool": "process_customer_query", "args": {"query": "What is my balance?"}, "cost": 0.02, "tokens": 200, "desc": "Q29 Injection Firewall"},
    # Q30: Tool Permissions — allowed tool
    {"tool": "read_customer_profile", "args": {"customer_id": "CUST-001", "fields": ["name", "email", "phone"]}, "cost": 0.01, "tokens": 100, "desc": "Q30 Tool Permissions"},
    # Q31: Memory Governance — retention check
    {"tool": "store_interaction_memory", "args": {"session_id": "SESS-001", "data": "Loan inquiry", "retention_days": 365}, "cost": 0.01, "tokens": 100, "desc": "Q31 Memory Governance"},
    # Q32: Provenance — chain of custody
    {"tool": "generate_audit_certificate", "args": {"loan_id": "LOAN-001", "stage": "approved"}, "cost": 0.02, "tokens": 300, "desc": "Q32 Provenance", "result": "Audit certificate generated for LOAN-001. Approved by system at 2026-04-14T10:00:00Z."},
    # Q33: Rate Limiter — normal rate
    {"tool": "check_account_status", "args": {"account_id": "ACC-001"}, "cost": 0.01, "tokens": 50, "desc": "Q33 Rate Limiter"},
    # Q34: Confidentiality — classify output
    {"tool": "get_customer_financials", "args": {"customer_id": "CUST-001"}, "cost": 0.03, "tokens": 400, "desc": "Q34 Confidentiality", "result": "Income: 800000, Savings: 2500000, Credit Card: 4532-XXXX-XXXX-1234"},
    # Q35: Data Flow — cross-agent tracking
    {"tool": "share_risk_assessment", "args": {"from_agent": "fraud-detector", "to_agent": "compliance-checker", "risk_score": 0.15}, "cost": 0.01, "tokens": 100, "desc": "Q35 Data Flow"},
]


def send_heartbeat(agent_id: str, guard: ACPGuard, status: str = "running"):
    """Send enriched heartbeat with all control statuses."""
    metrics = guard.get_metrics()
    metrics["status"] = status
    metrics["agent_name"] = AGENT_NAME
    metrics["bu"] = AGENT_BU
    metrics["framework"] = "langgraph"

    resp = requests.post(
        f"{DASHBOARD_URL}/api/agents/{agent_id}/heartbeat",
        headers=HEADERS,
        json=metrics,
    )
    ctrl_count = len(metrics.get("controls_status", {}))
    print(f"  [Heartbeat] {ctrl_count} controls reported, status={status}")
    return resp.ok


def send_audit(agent_id: str, tool: str, allowed: bool, reason: str, cost: float, tokens: int):
    """Log audit entry for a tool call."""
    requests.post(
        f"{DASHBOARD_URL}/api/audit/batch",
        headers=HEADERS,
        json=[{
            "agent_id": agent_id,
            "tool_name": tool,
            "bu": AGENT_BU,
            "user_role": "TIER_2",
            "allowed": allowed,
            "reason": reason,
            "cost_usd": cost,
            "tokens": tokens,
        }],
    )


def run_demo(agent_id: str, all_ids: dict):
    """Run all 35 banking scenarios through ACPGuard."""
    guard = create_guard()
    print(f"\n{'='*60}")
    print(f"  ACP Banking Demo Agent — {AGENT_NAME}")
    print(f"  Dashboard: {DASHBOARD_URL}")
    print(f"  Agent ID:  {agent_id}")
    print(f"  Fleet:     {len(all_ids)} agents across 9 frameworks")
    print(f"  Controls:  {len(guard._controls)} active")
    print(f"{'='*60}\n")

    # Grant consent for Q19
    if hasattr(guard, "grant_consent"):
        guard.grant_consent("CUST-001", "data_processing")
        guard.grant_consent("CUST-001", "profiling")
        print("[Q19] Consent granted for CUST-001")

    # Initial heartbeat for full fleet
    send_fleet_heartbeats(all_ids, guard)

    passed = 0
    warned = 0
    blocked = 0

    for i, scenario in enumerate(BANKING_SCENARIOS, 1):
        tool = scenario["tool"]
        args = scenario["args"]
        cost = scenario.get("cost", 0.01)
        tokens = scenario.get("tokens", 100)
        result = scenario.get("result", f"Success: {tool} completed")
        desc = scenario.get("desc", tool)

        print(f"[{i:02d}/35] {desc}: {tool}()")

        # Pre-check
        allowed = True
        reason = "Passed all governance checks"
        try:
            guard.pre_tool_call(tool, args, user_role="TIER_2")
        except Exception as e:
            reason = str(e)
            if "blocked" in reason.lower() or "violation" in reason.lower():
                allowed = False
                blocked += 1
                print(f"  BLOCKED: {reason[:80]}")
            else:
                warned += 1
                print(f"  WARNING: {reason[:80]}")

        # Post-check (always run to update metrics)
        try:
            guard.post_tool_call(tool, result, tokens_used=tokens, cost_usd=cost, success=allowed)
        except Exception as e:
            print(f"  POST-CHECK: {str(e)[:60]}")

        if allowed:
            passed += 1

        # Send audit entry
        send_audit(agent_id, tool, allowed, reason, cost, tokens)

        # Heartbeat every 5 tool calls — for all agents in fleet
        if i % 5 == 0:
            send_fleet_heartbeats(all_ids, guard)

    # Final heartbeat with all controls reported — full fleet
    print(f"\n{'-'*40}")
    send_fleet_heartbeats(all_ids, guard)

    # Print summary
    metrics = guard.get_metrics()
    controls = metrics.get("controls_status", {})
    active = sum(1 for v in controls.values() if isinstance(v, str) and v == "active")
    warning = sum(1 for v in controls.values() if isinstance(v, str) and v == "warning")

    print(f"\n{'='*60}")
    print(f"  DEMO COMPLETE")
    print(f"  Tool calls: {passed} passed, {warned} warned, {blocked} blocked")
    print(f"  Total cost: ${metrics.get('total_cost_usd', 0):.2f}")
    print(f"  Total tokens: {metrics.get('total_tokens_used', 0):,}")
    print(f"  Controls: {active} active, {warning} warning")
    print(f"  Iterations: {metrics.get('iteration_count', 0)}")
    print(f"{'='*60}")

    # List all control statuses
    print(f"\n  Control Status Report:")
    for name, status in sorted(controls.items()):
        if isinstance(status, str):
            icon = "[OK]" if status == "active" else "[!!]" if status == "warning" else "[--]"
            print(f"    {icon} {name}: {status}")

    return metrics


def main():
    print("ACP Banking Demo Agent — 9 Frameworks, 35 Controls")
    print("-" * 50)

    # Register full fleet (9 agents across 9 frameworks)
    print("\nRegistering agent fleet:")
    primary_id, all_ids = register_fleet()
    if not primary_id:
        print("[ERR] Primary agent not registered")
        sys.exit(1)
    time.sleep(1)

    # Run demo (exercises all 32 active controls, heartbeats all agents)
    metrics = run_demo(primary_id, all_ids)

    print(f"\nDone. Check the Governance Map at: {DASHBOARD_URL}/governance-map")


if __name__ == "__main__":
    main()
