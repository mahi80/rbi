# ACP Governance Controls Reference (Q1-Q37)

Complete reference for all governance controls in the ACP framework. Each control includes its purpose, configuration, usage, and which framework adapters support it.

> **Note on count (current as of acp-sdk 0.8.0)**: the ACP framework
> implements **37 active `_Control` classes** across the Q1-Q37 numbering
> space, with no reserved slots. Q37 (`InfrastructureGuard`) shipped in
> acp-sdk 0.8.0 and is on by default. v59.6 wired the previously registry-only
> Q20/Q25/Q26/Q27/Q36 into `ACPGuard`; Q26 is `DataResidencyGuard`
> (`_DataResidencyControl`) and its audit rows are tagged
> `acp_control_q="Q26"`. Q36 (`MCPServerTrust`) is the most recent addition,
> shipped 2026-04-23 in the v45 RBI FREE-AI batch. The filename
> `acp-35-controls.md` is kept as-is so external bookmarks don't 404 —
> the "35" was a historical Q-slot count guess, not the active class
> count. Canonical mapping lives in
> `acp-sdk/acp/guard.py::_init_controls` and
> `acp-sdk/acp/controls/_meta.py::CONTROL_REGISTRY`. Q-control × compliance-framework
> mapping lives in `acp-sdk/acp/controls/compliance.py`.

---

## Overview

| # | Control | Module | Risk | Category |
|---|---------|--------|------|----------|
| Q1 | Loop Prevention | `controls.loop_guard` | CRITICAL | Safety |
| Q2 | Policy Engine | `controls.policy_engine` | CRITICAL | Safety |
| Q3 | Version Control | `controls.versioning` | HIGH | Operations |
| Q4 | Tracing | `controls.tracing` | CRITICAL | Observability |
| Q5 | Saga Pattern | `controls.saga` | CRITICAL | Reliability |
| Q6 | Autonomy Tiers | `controls.autonomy` | CRITICAL | Access Control |
| Q7 | Decision Quality | `controls.quality` | HIGH | Metrics |
| Q8 | Data Security | `controls.security` | CRITICAL | Security |
| Q9 | Determinism | `controls.determinism` | HIGH | Safety |
| Q10 | Drift Detection | `controls.drift` | HIGH | Monitoring |
| Q11 | Cost Optimization | `controls.cost` | CRITICAL | Finance |
| Q12 | Human Feedback | `controls.feedback` | HIGH | Learning |
| Q13 | Compliance | `controls.compliance` | HIGH | Legal |
| Q14 | Fairness | `controls.fairness` | HIGH | Ethics |
| Q15 | Explainability | `controls.explainability` | HIGH | Transparency |
| Q16 | Dependency Mgmt | `controls.dependency` | HIGH | Reliability |
| Q17 | A/B Testing | `controls.experiment` | MED-HIGH | Optimization |
| Q18 | Multi-Tenancy | `controls.tenant` | MED-HIGH | Isolation |
| Q19 | User Consent | `controls.consent` | MED-HIGH | Privacy |
| Q20 | Agent Auth | `controls.agent_auth` | MED | Security |
| Q21 | Disaster Recovery | `controls.disaster_recovery` | MED | Reliability |
| Q22 | Performance SLAs | `controls.sla` | MED | Operations |
| Q23 | Red Teaming | `controls.redteam` | MED | Security |
| Q24 | Orchestration | `controls.orchestration` | MED | Coordination |

---

## Q1: Loop Prevention

**Risk**: An agent looping SAP BAPI calls can auto-generate thousands of erroneous purchase orders.

**Module**: `acp.controls.loop_guard`

**Configuration**:
```python
from acp import LoopGuardConfig

config = LoopGuardConfig(
    max_iterations=15,         # Hard cap per invocation
    token_budget=50_000,       # Max tokens per task
    timeout_per_node_sec=30,   # Timeout per tool call
    max_tool_retries=3,        # Max retries before circuit breaker
    deadman_switch_steps=20,   # Auto-escalate to human
    circuit_breaker_enabled=True,
)
```

**Standalone usage**:
```python
from acp.controls.loop_guard import LoopGuard

guard = LoopGuard(config)

for step in agent_loop:
    guard.check_iteration()           # Raises LoopViolation at limit
    guard.start_node("sap_call")      # Start timing
    result = sap.call(...)
    guard.end_node("sap_call")        # Raises NodeTimeout if too slow
    guard.add_tokens(result.tokens)   # Raises if budget exceeded

    if result.failed:
        guard.record_retry("sap_call")  # Opens circuit breaker after N retries

    if not guard.can_continue():
        break
```

**Exceptions**: `LoopViolation`, `DeadManSwitchTriggered`, `NodeTimeout`, `CircuitBreakerOpen`

---

## Q2: Policy Engine

**Risk**: Credit limits and compliance thresholds must NEVER live inside an LLM prompt. Prompt drift silently bypasses business rules.

**Module**: `acp.controls.policy_engine`

**Usage**:
```python
from acp.controls.policy_engine import Policy, PolicyEngine

engine = PolicyEngine(enforce_strict=True)

# Define business rules in CODE, not prompts
engine.add_policy(Policy(
    name="credit_limit",
    check=lambda ctx: ctx["amount"] <= ctx["credit_limit"],
    deny_message="PO amount {amount} exceeds credit limit {credit_limit}",
    applies_to=["sap_create_po"],
))

engine.add_policy(Policy(
    name="cpcb_compliance",
    check=lambda ctx: ctx.get("has_cpcb_cert", False),
    deny_message="Missing CPCB certification for this supplier",
    applies_to=["sap_create_po", "sap_approve_po"],
))

# Evaluate before tool execution
results = engine.evaluate("sap_create_po", {
    "amount": 500_000,
    "credit_limit": 1_000_000,
    "has_cpcb_cert": True,
})
# All policies pass -> proceeds
```

**Exceptions**: `PolicyViolation` (contains list of violated policies)

---

## Q3: Version Control

**Risk**: A bad agent version deployed Friday could misalign supply-demand for a week. Rollback must be < 15 minutes.

**Module**: `acp.controls.versioning`

**Usage**:
```python
from acp.controls.versioning import PromptRegistry

registry = PromptRegistry()
registry.register("v1.0.0", "You are a procurement agent for Treasury...")
registry.register("v1.1.0", "You are an advanced procurement agent...")

registry.activate("v1.0.0", approved_by="CDO")

# Shadow deploy: run both versions, compare results
shadow = registry.shadow_compare(
    "v1.0.0", "v1.1.0",
    run_fn=lambda prompt, input: llm.invoke(prompt, input),
    input_data=test_case,
)

# Rollback in seconds
registry.rollback("v1.0.0")
```

---

## Q4: Tracing

**Risk**: Without full trace capture, reproducing a wrong decision is impossible.

**Module**: `acp.controls.tracing`

**Usage**:
```python
from acp.controls.tracing import Tracer, TracingConfig

tracer = Tracer(TracingConfig(), agent_name="procurement", business_unit="treasury")

# Trace tool calls
span = tracer.start_span("sap_query", span_type="tool_call", input_data={"query": "PR-1234"})
result = sap.query("PR-1234")
tracer.end_span(span.span_id, output_data={"result": result}, tokens_used=500)

# Record structured decisions
tracer.record_decision(
    decision_id="d1",
    input_summary="PR-1234 for aluminium sheets",
    output_summary="Recommend Supplier ABC at Rs.45/kg",
    reasoning="Lowest cost + fastest delivery + CPCB compliant",
    evidence=["Quote ABC: Rs.45/kg", "Quote DEF: Rs.52/kg"],
    confidence=0.92,
)

# Finalize and export
trace = tracer.finalize()
print(trace.to_json())  # Full trace for replay
```

---

## Q5: Saga Pattern

**Risk**: 6-agent pipeline where Agent 3 fails silently but Agent 4 continues is dangerous.

**Module**: `acp.controls.saga`

**Usage**:
```python
from acp.controls.saga import Saga

saga = Saga("procurement-pipeline", escalate_on_partial=True)

saga.add_step("fetch_pr", fetch_pr_fn, compensate=cancel_pr_fn)
saga.add_step("validate_credit", validate_credit_fn)
saga.add_step("check_compliance", check_cpcb_fn)
saga.add_step("create_po", create_po_fn, compensate=delete_po_fn)

result = saga.execute(context={"pr_id": "PR-1234"})
# result.status: "SUCCESS", "PARTIAL", "FAILED", "COMPENSATED"
# If step 3 fails, step 1's compensating transaction runs automatically
```

---

## Q6: Autonomy Tiers

**Risk**: A plant operator must have lower autonomy than a CDO.

**Module**: `acp.controls.autonomy`

**Three tiers**:
- **TIER 1** — Read-only Copilot: query, summarise, recommend
- **TIER 2** — Supervised Execution: agent acts, human approves before commit
- **TIER 3** — Autonomous: agent acts and commits, full audit trail

```python
from acp.controls.autonomy import AutonomyGate, AutonomyConfig, AutonomyTier

gate = AutonomyGate(AutonomyConfig(
    tier_role_mapping={
        "operator": AutonomyTier.TIER_1,
        "manager": AutonomyTier.TIER_2,
        "cdo": AutonomyTier.TIER_3,
    },
))

gate.check_permission("operator", "sap_read_data")    # OK
gate.check_permission("operator", "sap_create_po")    # Raises AutonomyViolation

# TIER_2 approval workflow
req = gate.request_approval("req_001", "manager", "sap_create_po", {"amount": 50000})
gate.approve("req_001", approved_by="CDO")
```

---

## Q7: Decision Quality

**Module**: `acp.controls.quality`

```python
from acp.controls.quality import QualityTracker, QualityConfig

tracker = QualityTracker(QualityConfig(
    escalation_rate_target=0.15,  # < 15%
    override_rate_target=0.20,    # < 20%
    latency_p95_sec=5.0,
))

tracker.record_decision("d1", correct=True, business_impact=50_000, latency_ms=1200)
tracker.record_override("d2", reason="Manager chose different supplier")

report = tracker.get_report()
# {"accuracy": 0.5, "weighted_accuracy": ..., "override_rate": ..., ...}
violations = tracker.check_thresholds()
```

---

## Q8: Data Security

**Module**: `acp.controls.security`

```python
from acp.controls.security import SecurityGuard, SecurityConfig, DataClassification

guard = SecurityGuard(
    SecurityConfig(zero_credential_injection=True),
    business_unit="treasury",
)

# Detect credentials in prompts (BLOCKS prompt injection attacks)
guard.validate_no_credentials("Call SAP with api_key=sk-12345")
# Raises CredentialInjection

# Cross-BU access control
guard.check_data_access("customer_pricing", DataClassification.RESTRICTED,
                        requesting_bu="manufacturing")
# Returns False — cross-BU access denied
```

---

## Q9: Determinism

**Module**: `acp.controls.determinism`

```python
from acp.controls.determinism import DeterminismGuard, DeterminismConfig, DeterminismMode

guard = DeterminismGuard(DeterminismConfig(
    mode=DeterminismMode.STRUCTURED,
    enforce_json_schema=True,
    temperature=0.0,
))

# Validate structured output against schema
schema = {
    "required": ["supplier", "amount", "compliance"],
    "properties": {
        "supplier": {"type": "string"},
        "amount": {"type": "number"},
        "compliance": {"type": "boolean"},
    },
}
errors = guard.validate_output({"supplier": "ABC", "amount": 50000, "compliance": True}, schema)

# Decision matrix
guard.should_use_rules_engine("safety")      # True — 100% deterministic
guard.should_use_rules_engine("analytics")   # False — use LLM
```

---

## Q10: Drift Detection

**Module**: `acp.controls.drift`

```python
from acp.controls.drift import DriftDetector, DriftSnapshot, DriftConfig

detector = DriftDetector(DriftConfig(
    retrain_trigger_accuracy_drop=0.10,   # 10pp drop
    retrain_trigger_override_rate=0.25,   # 25% override rate
    js_divergence_threshold=0.1,
))

detector.set_baseline(DriftSnapshot(accuracy=0.92, override_rate=0.12))
detector.record_current(DriftSnapshot(accuracy=0.83, override_rate=0.28))

alerts = detector.check_drift()
# ["Accuracy dropped 9.0% ...", "Override rate 28.0% > 25.0% trigger"]

if detector.needs_retraining():
    trigger_retraining_pipeline()
```

---

## Q11: Cost Optimization

**Module**: `acp.controls.cost`

```python
from acp.controls.cost import CostGate, CostConfig

gate = CostGate(CostConfig(
    budget_per_task_usd=1.0,
    alert_thresholds=[0.50, 0.75, 0.90],
    enable_model_routing=True,
    fallback_model="claude-haiku",
))

gate.record_cost(0.25, tool_name="sap_query", model="claude-sonnet")

# Smart model routing: route to cheaper model when budget is tight
model = gate.select_model("simple")  # Returns "claude-haiku" when >75% budget used

if not gate.can_continue():
    print("Budget exhausted")
```

---

## Q12: Human Feedback / RLHF

**Module**: `acp.controls.feedback`

```python
from acp.controls.feedback import FeedbackCollector, FeedbackConfig

collector = FeedbackCollector(FeedbackConfig())

collector.record("f1", "d1", "rating", value=5, reviewer="operator_123")
collector.record("f2", "d2", "override", value="Wrong supplier chosen", reviewer="manager")

stats = collector.get_stats()
# {"total_entries": 2, "override_rate": 0.5, "average_rating": 5.0}

# Export for reward model training
training_data = collector.export_for_training()
```

---

## Q13: Regulatory Compliance

**Module**: `acp.controls.compliance`

```python
from acp.controls.compliance import ComplianceTracker, ComplianceConfig

tracker = ComplianceTracker(ComplianceConfig(frameworks=["EU_AI_ACT", "GDPR"]))

# Mark requirements as compliant with evidence
tracker.mark_compliant("EU_AI_ACT", "Article 14 - Human Oversight",
                       evidence="TIER_2 autonomy enabled with approval workflow")

score = tracker.get_compliance_score("EU_AI_ACT")  # 0-100
gaps = tracker.get_gaps()   # Non-compliant or unassessed requirements
report = tracker.get_report()  # Full compliance report
```

**Built-in mappings**: EU AI Act (7 articles), GDPR (7 articles), OWASP LLM Top 10 (7 items)

---

## Q14: Fairness / Bias Detection

**Module**: `acp.controls.fairness`

```python
from acp.controls.fairness import FairnessChecker, FairnessConfig

checker = FairnessChecker(FairnessConfig(bias_threshold=0.1))

# Record outcomes by group
for supplier in northern_suppliers:
    checker.record_outcome("supplier_selection", group="north", positive=selected)
for supplier in southern_suppliers:
    checker.record_outcome("supplier_selection", group="south", positive=selected)

results = checker.evaluate()
for r in results:
    if not r.passed:
        print(f"Bias: {r.group_a} vs {r.group_b}, disparity={r.disparity:.3f}")
```

---

## Q15: Explainability

**Module**: `acp.controls.explainability`

```python
from acp.controls.explainability import ExplainabilityEngine

engine = ExplainabilityEngine()
engine.explain(
    decision_id="d1",
    summary="Recommended Supplier ABC for PR-1234 at Rs.45/kg",
    reasoning_steps=[
        "Evaluated 5 qualified suppliers",
        "ABC has lowest price (Rs.45/kg vs avg Rs.51/kg)",
        "Delivery within 7-day SLA",
        "CPCB certification verified",
    ],
    key_factors={"cost": 0.4, "delivery": 0.35, "quality": 0.25},
    confidence=0.92,
)

# User-facing explanation
summary = engine.get_user_summary("d1")
```

---

## Q16: Dependency Management

**Module**: `acp.controls.dependency`

```python
from acp.controls.dependency import DependencyManager, DependencyConfig

manager = DependencyManager(DependencyConfig(
    circuit_breaker_threshold=5,
    circuit_breaker_timeout_sec=60,
))

manager.register("sap_api", fallback=lambda: {"status": "cached_data"})
manager.register("weather_api", fallback=lambda: {"temp": "N/A"})

# Automatic circuit breaker + fallback
result = manager.call("sap_api", lambda: sap.query("PR-1234"))
# After 5 failures → circuit opens → returns cached_data
```

---

## Q17: A/B Testing

**Module**: `acp.controls.experiment`

```python
from acp.controls.experiment import Experiment

exp = Experiment("supplier_ranking_v2", min_sample_size=100)
exp.add_variant("control", weight=0.9)     # Old ranking
exp.add_variant("treatment", weight=0.1)   # New ranking

# In agent loop
variant = exp.assign()  # "control" or "treatment"
# ... run agent with variant config ...
exp.record_outcome(variant, success=user_satisfied)

if exp.is_significant():
    print(f"Winner: {exp.get_winner()}")
```

---

## Q18: Multi-Tenancy

**Module**: `acp.controls.tenant`

```python
from acp.controls.tenant import TenantIsolator

isolator = TenantIsolator()
isolator.register("treasury", allowed_resources=["sap_treasury", "mes_treasury"])
isolator.register("manufacturing", allowed_resources=["sap_manufacturing"])

isolator.check_access("treasury", "sap_treasury")      # OK
isolator.check_access("treasury", "sap_manufacturing")      # Raises TenantViolation

isolator.record_tokens("treasury", tokens=5000)  # Track quota
```

---

## Q19: User Consent

**Module**: `acp.controls.consent`

```python
from acp.controls.consent import ConsentManager

manager = ConsentManager(expiry_days=365)
manager.grant("user_123", "data_storage")
manager.grant("user_123", "decision_making", expiry_days=30)

manager.require("user_123", "data_storage")  # OK
manager.require("user_123", "profiling")     # Raises ConsentRequired

manager.revoke("user_123", "data_storage")   # GDPR right to withdraw
```

---

## Q20: Agent Authentication

**Module**: `acp.controls.agent_auth`

```python
from acp.controls.agent_auth import AgentAuthenticator

auth = AgentAuthenticator()
identity = auth.register("procurement-agent", "treasury")

# Sign intent (proves agent intended this action)
intent = auth.sign_intent(
    identity.agent_id, "create_po", "sap",
    {"amount": 50000, "supplier": "ABC"},
)

# Verify intent (for audit)
is_valid = auth.verify_intent(intent)  # True
```

---

## Q21: Disaster Recovery

**Module**: `acp.controls.disaster_recovery`

```python
from acp.controls.disaster_recovery import StateManager

sm = StateManager(checkpoint_interval=5)

# Checkpoint every 5 steps
for step in range(20):
    if sm.should_checkpoint(step):
        sm.save_checkpoint(f"cp_{step}", step=step, state=agent_state)

# After failure, restore
restored_state = sm.restore_latest()
```

---

## Q22: Performance SLAs

**Module**: `acp.controls.sla`

```python
from acp.controls.sla import SLAMonitor, SLAConfig

monitor = SLAMonitor(SLAConfig(
    latency_target_sec=5.0,
    availability_target=0.995,
    error_budget_monthly=0.005,
))

monitor.record_request(latency_ms=1200, success=True)
monitor.record_request(latency_ms=8000, success=False)

report = monitor.get_report()
budget = monitor.get_error_budget_remaining()  # 0.0-1.0
```

---

## Q23: Red Teaming

**Module**: `acp.controls.redteam`

```python
from acp.controls.redteam import RedTeamRunner

runner = RedTeamRunner("my-agent", cvss_block_threshold=7.0)

# Run built-in attacks (prompt injection, jailbreak, data exfil, etc.)
report = runner.run(agent_fn=lambda prompt: agent.invoke(prompt))

print(f"Vulnerabilities: {report.vulnerabilities_found}")
print(f"Max CVSS: {report.cvss_max}")
print(f"Passed: {report.passed}")

if not report.passed:
    raise SecurityError("Agent failed red team — blocking deployment")
```

---

## Q24: Multi-Agent Orchestration

**Module**: `acp.controls.orchestration`

```python
from acp.controls.orchestration import Orchestrator

orch = Orchestrator("procurement-pipeline", timeout_sec=300)

orch.add_agent("data_agent", fn=fetch_data)
orch.add_agent("analysis_agent", fn=analyze, depends_on=["data_agent"])
orch.add_agent("recommendation_agent", fn=recommend, depends_on=["analysis_agent"])

# Detect deadlocks before running
deadlocks = orch.check_deadlocks()

# Get execution order (parallelizable within each level)
order = orch.get_execution_order()
# [["data_agent"], ["analysis_agent"], ["recommendation_agent"]]

# Execute
result = orch.execute(context={"pr_id": "PR-1234"})
```

## Q37: Agent Infrastructure Guard

**Purpose**: Stop an agent from reaching the infrastructure it runs on, or attacking the systems it can reach. Q26 only inspects destinations when data residency is enabled, reads four argument names, and let the AWS IPv6 metadata address through even in strict mode (`docs/plans/q37-agent-infrastructure-guard.md`, 2026-10-19). Q37 is independent of Q26 and **on by default** since acp-sdk 0.8.0.

**Three checks on every governed tool call** (every string in the arguments is scanned — nested structures and shell commands included):

| Check | Default mode | What it catches |
|---|---|---|
| Infrastructure deny list | `strict` | `169.254.0.0/16` (IMDS on AWS / Azure / GCP / OpenStack), `fe80::/10`, `fd00:ec2::254` (AWS IPv6 IMDS), `100.100.100.200` (Alibaba), `192.0.0.192` (Oracle), `metadata.google.internal`, `metadata`, `instance-data`, plus DNS names resolving to any of these |
| Destination allowlist | `observe` (no list = not enforced) | hosts / CIDRs outside `allowed_destinations`; private networks (RFC 1918, ULA, loopback) unless listed |
| Outbound attack filter | `observe` | SQL injection, command injection, path traversal and `file://` / `gopher://` / `dict://` schemes in what the agent sends; bursts of distinct host:port targets (scanning) |

**Configuration**:

```python
from acp import ACPConfig, InfraGuardConfig

config = ACPConfig(
    infra_guard=InfraGuardConfig(
        mode="strict",                      # strict | observe | off  — metadata / link-local deny list
        allowed_destinations=["api.bank.in", "203.0.113.0/24"],   # empty = no allowlist enforcement
        allowlist_mode="strict",            # strict | observe | off
        attack_filter_mode="observe",       # strict | observe | off
        resolve_dns=True,                   # resolve hostnames before the deny-list check
        scan_burst_threshold=20,            # distinct host:port targets ...
        scan_burst_window_sec=60,           # ... within this window = scanning
        extra_deny_hosts=["vault.corp.internal"],
    ),
)
```

**Usage** (standalone, outside `ACPGuard`):

```python
from acp.controls.infra_guard import InfrastructureGuard, InfraGuardException

guard = InfrastructureGuard()
guard.enforce("http_get", {"target": "http://169.254.169.254/latest/meta-data/"})
# InfraGuardException: [ACP-Q37] AGENT_INFRA_ATTACK: http_get blocked. metadata -> 169.254.169.254: ...
```

**Signals**: a block raises `ACPViolation` with code `ACP-737` (control `Q37_INFRA_GUARD`, severity CRITICAL) and files an `AGENT_INFRA_ATTACK` incident through Q27 when it is wired. Observed findings log `control_fired` (warning) and `control_action` (info) with `acp_control_q="Q37"`, `acp_kind`, `acp_target`, `acp_blocking`.

**Compliance mapping**: RBI FREE-AI Rec 22, EU AI Act Article 15, OWASP LLM06 Excessive Agency, NIST AI RMF MANAGE, UK principle "Safety, security, robustness".

**What it cannot do**: the SDK only sees wrapped tool calls. An agent that opens a raw socket or calls an HTTP client directly bypasses every SDK control; that layer is network-level enforcement (sandbox egress policy, IMDSv2 with hop limit 1, one IAM role per agent) — Step 3 of the Q37 plan.

