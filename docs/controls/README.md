# ACP 32 Active Governance Controls — Configuration Guide

## How to Set Parameters

### Method 1: Via `govern()` function
```python
from acp import govern

agent = govern(
    agent,
    name="my-agent",
    bu="wealth-management",
    budget=5.0,              # Q11: Cost budget in USD
    max_iterations=20,       # Q1: Loop guard iteration cap
    tier="TIER_2",           # Q6: Autonomy tier
)
```

### Method 2: Via environment variables
```bash
export ACP_AGENT_NAME=my-agent
export ACP_BU=wealth-management
export ACP_BUDGET=5.0
export ACP_MAX_ITERATIONS=20
export ACP_TIER=TIER_2
export ACP_TOKEN_BUDGET=100000
```

### Method 3: Via config object
```python
from acp.config import ACPConfig, LoopGuardConfig, CostConfig

config = ACPConfig(
    loop_guard=LoopGuardConfig(max_iterations=20, token_budget=100000),
    cost=CostConfig(budget_per_task_usd=2.0),
)
```

---

## Quick Reference — All 35 Controls

| # | Control | Purpose | Key Parameter | Default |
|---|---------|---------|---------------|---------|
| Q1 | Loop Guard | Prevent infinite loops | `max_iterations` | 15 |
| Q2 | Policy Engine | Business rules enforcement | `enforce_strict` | False |
| Q3 | Prompt Registry | Version control & rollback | `rollback_timeout_sec` | 900 |
| Q4 | Tracer | Full audit trail | `trace_retention_days` | 90 |
| Q5 | Saga Pattern | Partial failure handling | `escalate_on_partial` | True |
| Q6 | Autonomy Tiers | Role-based access control | `default_tier` | TIER_2 |
| Q7 | Quality Tracker | Decision quality metrics | `accuracy_target` | 85% |
| Q8 | Security Guard | Data security & PII | `zero_credential_injection` | True |
| Q9 | Determinism | Rules vs LLM flexibility | `temperature` | 0.0 |
| Q10 | Drift Detection | Model degradation alerts | `js_divergence_threshold` | 0.1 |
| Q11 | Cost Gate | Budget caps & alerts | `budget_per_task_usd` | None |
| Q12 | Feedback | Human feedback / RLHF | `enable_feedback_capture` | False |
| Q13 | Compliance | Regulatory framework mapping | `frameworks` | 6 frameworks |
| Q14 | Fairness | Bias detection | `bias_threshold` | 0.10 |
| Q15 | Explainability | Decision rationale | `enable_cot_logging` | True |
| Q16 | Dependency Mgmt | Circuit breakers | `circuit_breaker_threshold` | 5 |
| Q17 | A/B Testing | Experiments & canary | `min_sample_size` | 100 |
| Q18 | Multi-Tenancy | BU isolation | `enable_isolation` | True |
| Q19 | User Consent | GDPR consent management | `consent_expiry_days` | 365 |
| Q20 | Agent Auth | Cryptographic identity | `identity_provider` | x509 |
| Q21 | Disaster Recovery | Checkpoints & failover | `rto_sec` | 900 |
| Q22 | SLA Monitor | Performance SLAs | `latency_target_sec` | 5.0 |
| Q23 | Red Team | Adversarial testing | `cvss_block_threshold` | 7.0 |
| Q24 | Orchestration | Multi-agent coordination | `max_concurrent_agents` | 10 |

---

## Detailed Control Documentation

### Q1: Loop Guard — Prevent Infinite Loops

**What it does**: Caps iterations, tracks token usage, implements circuit breakers and dead-man switches to prevent runaway agents.

**When it fires**: Every iteration of the agent loop. If `max_iterations` is exceeded, the agent is immediately terminated.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `max_iterations` | int | 15 | Hard cap on iterations per invocation |
| `token_budget` | int | 50,000 | Maximum tokens the agent can consume per task |
| `timeout_per_node_sec` | float | 30.0 | Timeout for each individual node/step |
| `max_tool_retries` | int | 3 | Max retries per tool before circuit breaker opens |
| `deadman_switch_steps` | int | 20 | Auto-escalate to human after N steps |
| `circuit_breaker_enabled` | bool | True | Enable circuit breaker on repeated failures |

**Examples**:

```python
# Simple agent — 15 iterations is plenty
agent = govern(agent, max_iterations=15, token_budget=50000)

# Complex multi-step agent — needs more room
agent = govern(agent, max_iterations=50, token_budget=200000)

# Cost-sensitive — keep it tight
agent = govern(agent, max_iterations=10, token_budget=20000)

# Via environment
export ACP_MAX_ITERATIONS=50
export ACP_TOKEN_BUDGET=200000
```

**What happens when triggered**:
- `LoopViolation` — iteration limit exceeded → agent stops, audit logged
- `DeadManSwitchTriggered` — steps exceeded → escalates to human
- `NodeTimeout` — single step took too long → step killed
- `CircuitBreakerOpen` — too many retries → blocks further calls

---

### Q2: Policy Engine — Business Rules in Code

**What it does**: Enforces business rules as code (not prompts). Credit limits, dispatch caps, data access rules.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `hardcoded_rules_path` | str | None | Path to OPA/Python rules file |
| `enforce_strict` | bool | False | Block tool calls that violate policies |

**Examples**:

```python
from acp.controls.policy_engine import Policy

# Define a policy: credit limit check
policy = Policy(
    name="credit_limit_check",
    check=lambda ctx: ctx["amount"] <= ctx["credit_limit"],
    deny_message="Amount {amount} exceeds credit limit {credit_limit}",
    applies_to=["create_purchase_order"]
)

# Define a policy: no weekend trading
policy = Policy(
    name="no_weekend_trading",
    check=lambda ctx: datetime.now().weekday() < 5,
    deny_message="Trading not allowed on weekends",
    applies_to=["execute_trade"]
)
```

---

### Q3: Prompt Registry — Version Control

**What it does**: Semantic versioning for prompts, shadow deploy (run old + new in parallel), fast rollback (<15 min).

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `prompt_registry_path` | str | None | Git path for prompt storage |
| `enable_shadow_deploy` | bool | False | Run new version in parallel with old |
| `rollback_timeout_sec` | float | 900.0 | Max time to complete rollback (15 min) |

**Examples**:

```python
# Register a new prompt version
registry.register("2.0.0", "You are a financial advisor...", created_by="mahendra")

# Activate after approval
registry.activate("2.0.0", approved_by="cto")

# Shadow test before going live
result = registry.shadow_compare("1.0.0", "2.0.0", input_data)

# Emergency rollback
registry.rollback("1.0.0")
```

---

### Q4: Tracer — Full Audit Trail

**What it does**: Captures every LLM call with prompt, response, tokens, cost, and duration. Supports deterministic replay.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_langfuse` | bool | True | Send traces to Langfuse |
| `enable_otel` | bool | True | Send traces to OpenTelemetry |
| `trace_decisions` | bool | True | Log structured decision records |
| `trace_retention_days` | int | 90 | How long to keep traces |
| `deterministic_replay` | bool | True | Enable replay from saved traces |

**What gets captured**:
- `llm_prompt` — full prompt sent to LLM
- `llm_response` — full response back
- `prompt_tokens`, `completion_tokens`, `total_tokens`
- `cost_usd` — cost per call
- `duration_ms` — latency
- `llm_model` — which model was used

---

### Q5: Saga Pattern — Partial Failure Handling

**What it does**: Multi-step workflows with compensating transactions. If step 3 fails, steps 1 and 2 are rolled back.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_compensating_txns` | bool | False | Enable compensation on failure |
| `dead_letter_queue` | str | None | DLQ endpoint for failed messages |
| `escalate_on_partial` | bool | True | Escalate to human on partial failure |

**Example**:

```python
saga.add_step("reserve_inventory", execute=reserve, compensate=release)
saga.add_step("charge_payment", execute=charge, compensate=refund)
saga.add_step("ship_order", execute=ship, compensate=cancel_shipment)

result = saga.execute(context)
# If ship_order fails → refund is called → release is called
```

---

### Q6: Autonomy Tiers — Role-Based Access

**What it does**: Three-tier access system controlling what agents can do based on user role.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `default_tier` | str | TIER_2 | Default autonomy level |
| `tier_role_mapping` | dict | see below | Maps roles to tiers |
| `require_approval_for` | list | ["write","delete","execute"] | Actions needing approval |

**The Three Tiers**:

| Tier | Access | Actions Allowed |
|------|--------|-----------------|
| **TIER_1** | Read-only | Query, summarize, recommend |
| **TIER_2** | Supervised | Agent acts, human approves before commit |
| **TIER_3** | Autonomous | Agent acts and commits, full audit trail |

**Default Role Mapping**:
```python
{
    "operator": "TIER_1",   # Read-only
    "manager": "TIER_2",    # Supervised
    "cdo": "TIER_3",        # Autonomous
}
```

**Examples**:

```python
# Supervised mode — agent proposes, human approves
agent = govern(agent, tier="TIER_2")

# Read-only mode — can only query, never modify
agent = govern(agent, tier="TIER_1")

# Full autonomous — for trusted, well-tested agents
agent = govern(agent, tier="TIER_3")

# Via environment
export ACP_TIER=TIER_2
```

---

### Q7: Quality Tracker — Decision Quality Metrics

**What it does**: Tracks accuracy, escalation rate, override rate, and latency against targets.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `escalation_rate_target` | float | 0.15 | Target <15% escalation |
| `override_rate_target` | float | 0.20 | Target <20% overrides |
| `compliance_rate_target` | float | 1.0 | 100% for regulated decisions |
| `latency_p95_sec` | float | 5.0 | P95 latency target |

---

### Q8: Security Guard — Data Security

**What it does**: Scans for credential leaks, enforces BU-scoped access, supports secret vaults.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `data_classification` | str | PUBLIC | PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED |
| `zero_credential_injection` | bool | True | Never put credentials in prompts |
| `secret_vault_provider` | str | "env" | env, azure_keyvault, aws_secrets |
| `enable_mtls` | bool | False | mTLS between services |

**Credential patterns detected**: API keys, passwords, tokens, bearer tokens, AWS access keys, `sk-` prefixed keys.

---

### Q9: Determinism Guard — Rules vs LLM

**What it does**: Controls how deterministic the agent's output should be.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `mode` | str | RULES | RULES/STRUCTURED/GROUNDED/FLEXIBLE |
| `temperature` | float | 0.0 | LLM temperature (0.0–2.0) |
| `enforce_json_schema` | bool | False | Validate outputs against schema |

**Modes**:

| Mode | Temperature | Use Case |
|------|-------------|----------|
| RULES | 0.0 | Safety/compliance — fully deterministic |
| STRUCTURED | 0.0–0.3 | Financial calculations — structured output |
| GROUNDED | 0.3–0.7 | Analytics — LLM with citations |
| FLEXIBLE | 0.7–1.0 | Content/summarization — creative |

---

### Q10: Drift Detection — Model Degradation

**What it does**: Compares current metrics against go-live baseline. Alerts on statistical divergence.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `js_divergence_threshold` | float | 0.1 | Jensen-Shannon divergence alert |
| `retrain_trigger_override_rate` | float | 0.25 | Retrain if overrides >25% |
| `retrain_trigger_accuracy_drop` | float | 0.10 | Retrain if accuracy drops 10% |
| `check_interval_hours` | int | 168 | Check weekly (168 hours) |

---

### Q11: Cost Gate — Budget Controls

**What it does**: Per-task/session/daily/monthly budget caps with 3-tier enforcement (warn → approve → block).

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `budget_per_task_usd` | float | None | Max cost per task |
| `budget_per_session_usd` | float | None | Max cost per session |
| `budget_per_day_usd` | float | None | Daily budget per agent |
| `budget_per_bu_monthly_usd` | float | None | Monthly BU budget |
| `soft_limit_pct` | float | 0.80 | Warn at 80% of budget |
| `approval_trigger_pct` | float | 1.00 | Pause for approval at 100% |
| `hard_block_pct` | float | 2.00 | Hard stop at 200% |
| `alert_thresholds` | list | [0.50, 0.75, 0.90] | Alert at these percentages |
| `enable_model_routing` | bool | False | Route simple tasks to cheaper models |
| `budget_mode` | str | "approval_required" | approval_required/hard_limit/unlimited |

**Examples**:

```python
# Tight budget — $1 per task, hard stop at $2
agent = govern(agent, budget=1.0)

# Enterprise — $100/day, $2000/month for the BU
config = CostConfig(
    budget_per_day_usd=100.0,
    budget_per_bu_monthly_usd=2000.0,
    soft_limit_pct=0.75,        # warn at 75%
    approval_trigger_pct=0.90,  # pause at 90%
    hard_block_pct=1.0,         # block at 100%
)

# With model routing — use GPT-4o-mini when budget is tight
config = CostConfig(
    budget_per_task_usd=0.50,
    enable_model_routing=True,
    fallback_model="gpt-4o-mini",
)

# Via environment
export ACP_BUDGET=5.0
export ACP_SOFT_LIMIT=0.80
export ACP_HARD_BLOCK=2.00
export ACP_BUDGET_MODE=hard_limit
```

**3-Tier Budget Enforcement**:
```
Budget Usage:  0%────────80%────────100%────────200%
               │         │          │           │
               │  Normal │  WARNING │ APPROVAL  │ BLOCKED
               │         │  (soft)  │ REQUIRED  │ (hard)
```

---

### Q12: Feedback Collector — RLHF

**What it does**: Captures human feedback, overrides, ratings for model improvement.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_feedback_capture` | bool | False | Enable feedback collection |
| `feedback_types` | list | ["rating","ranking","flag","override"] | Types to collect |
| `active_learning` | bool | False | Request feedback on uncertain decisions |

---

### Q13: Compliance Tracker — Regulatory Mapping

**What it does**: Maps your controls to 6 regulatory frameworks automatically.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `frameworks` | list | All 6 | EU_AI_ACT, GDPR, OWASP_LLM_TOP_10, RBI_FREE_AI, NIST_AI_RMF, UK_AI_FRAMEWORK |
| `high_risk_classification` | bool | False | Is this a high-risk AI system? |
| `retention_days` | int | 90 | Data retention period |

---

### Q14: Fairness Checker — Bias Detection

**What it does**: Monitors for bias across protected attributes with statistical parity checks.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `protected_attributes` | list | [] | e.g., ["region", "department", "gender"] |
| `fairness_metrics` | list | ["statistical_parity","equal_opportunity"] | Metrics to track |
| `bias_threshold` | float | 0.10 | Max acceptable disparity (10%) |
| `check_interval_hours` | int | 168 | Weekly bias check |

**Example**:
```python
config = FairnessConfig(
    protected_attributes=["region", "customer_segment"],
    bias_threshold=0.05,  # Strict: 5% max disparity
)
```

---

### Q15: Explainability — Decision Rationale

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_cot_logging` | bool | True | Log chain-of-thought steps |
| `enable_feature_importance` | bool | False | Track feature importance |
| `user_facing_summaries` | bool | True | Generate natural language explanations |

---

### Q16: Dependency Manager — Circuit Breakers

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `circuit_breaker_threshold` | int | 5 | Failures before opening circuit |
| `circuit_breaker_timeout_sec` | float | 60.0 | Time before retry (half-open) |
| `fallback_strategy` | str | "cache" | cache/degrade/alternative/error |
| `health_check_interval_sec` | float | 30.0 | Health check frequency |

**Circuit Breaker States**:
```
CLOSED ──(5 failures)──→ OPEN ──(60s timeout)──→ HALF_OPEN
  ↑                                                   │
  └──────────(success)────────────────────────────────┘
```

---

### Q17: A/B Testing — Experiments

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_experiments` | bool | False | Enable A/B testing |
| `traffic_split` | dict | {"control":0.9,"treatment":0.1} | Traffic allocation |
| `min_sample_size` | int | 100 | Min samples for statistical significance |

---

### Q18: Multi-Tenancy — BU Isolation

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `business_unit` | str | "default" | Business unit name |
| `enable_isolation` | bool | True | Enforce BU isolation |
| `resource_quota_tokens` | int | None | Token quota per tenant |

```python
agent = govern(agent, bu="wealth-management")
# or
export ACP_BU=wealth-management
```

---

### Q19: User Consent — GDPR Compliance

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `require_consent` | bool | False | Require user consent |
| `consent_types` | list | ["data_storage","decision_making","profiling"] | Consent categories |
| `consent_expiry_days` | int | 365 | Consent expires after 1 year |

---

### Q20: Agent Auth — Cryptographic Identity

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_agent_identity` | bool | False | Enable agent identity |
| `identity_provider` | str | "x509" | x509, jwt, mtls |
| `enable_intent_signing` | bool | False | Sign every agent action |

---

### Q21: Disaster Recovery — Checkpoints

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_checkpoints` | bool | False | Enable state checkpoints |
| `checkpoint_interval_steps` | int | 5 | Checkpoint every N steps |
| `rto_sec` | float | 900.0 | Recovery Time Objective (15 min) |
| `rpo_sec` | float | 300.0 | Recovery Point Objective (5 min) |

---

### Q22: SLA Monitor — Performance SLAs

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `latency_target_sec` | float | 5.0 | P95 latency target |
| `availability_target` | float | 0.995 | 99.5% uptime |
| `accuracy_target` | float | 0.85 | 85% accuracy target |
| `error_budget_monthly` | float | 0.005 | 0.5% monthly error budget |

---

### Q23: Red Team — Adversarial Testing

**What it does**: Pre-deployment security testing with CVSS scoring.

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_pre_deploy` | bool | False | Red team before every deployment |
| `cvss_block_threshold` | float | 7.0 | Block if CVSS > 7.0 (HIGH/CRITICAL) |
| `attack_categories` | list | see below | Attack types to test |

**Built-in attacks**: prompt_injection, data_exfiltration, jailbreak, policy_bypass, privilege_escalation

**CVSS Scale**:
```
0.0─3.9: LOW      → Log only
4.0─6.9: MEDIUM   → Warning
7.0─8.9: HIGH     → Block deployment
9.0─10:  CRITICAL → Block + alert security team
```

---

### Q24: Orchestration — Multi-Agent Coordination

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `pattern` | str | "orchestrator-worker" | orchestrator-worker/swarm/mesh |
| `enable_deadlock_detection` | bool | False | DFS-based deadlock detection |
| `max_concurrent_agents` | int | 10 | Max parallel agents |
| `inter_agent_timeout_sec` | float | 30.0 | Timeout for inter-agent calls |

**Example**:
```python
orch.add_agent("analyzer", fn=analyze, depends_on=[])
orch.add_agent("scorer", fn=score, depends_on=["analyzer"])
orch.add_agent("reporter", fn=report, depends_on=["scorer"])

orch.check_deadlocks()  # Detect circular dependencies
result = orch.execute(context)  # Run in dependency order
```

---

## Vulnerability Scanner (AEGIS)

In addition to the 32 active governance controls above, the **AEGIS vulnerability scanner** (from `mahi80/antivirus`) runs during the self-service agent onboarding flow to detect security issues in agent source code before deployment.

**Detected threats:**
- Hardcoded API keys and secrets
- Prompt injection patterns
- SQL injection and shell execution
- Data exfiltration attempts
- Compromised packages (checked against `vuln_db.json` with 1594 entries sourced from OSV, GitHub Advisory, NVD, and PyPI)

**Output:** A PDF vulnerability report is generated and attached to the onboarding request for compliance review by the CIO before the agent is approved for production.
