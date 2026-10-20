# ACP Control Matrix — cross-framework compliance mapping

**Auto-generated from `acp-sdk/acp/controls/_meta.py`. Do not hand-edit — run `python scripts/build_control_matrix.py` to regenerate.**

Rows are the 35 ACP controls (Q1-Q35). Columns are the four compliance frameworks ACP maps into. A dash (—) means the control has no explicit mapping in that framework — it may still provide supporting evidence but isn't the primary attestation source.

| Q | Control | Class | Category | RBI FREE-AI | EU AI Act | OWASP LLM | NIST AI RMF | UK AI |
|---|---|---|---|---|---|---|---|---|
| **Q1** | Loop Guard | `LoopGuard` | Safety | Rec 22 | Article 14 | LLM04 Model DoS | MANAGE | Safety, security, robustness |
| **Q2** | Policy Engine | `PolicyEngine` | Safety | Rec 16 | Article 9 | LLM01 Prompt Injection | GOVERN | — |
| **Q3** | Versioning | `PromptRegistry` | Operations | Rec 16 | Article 11 | — | — | — |
| **Q4** | Tracing | `Tracer` | Observability | Rec 23 | Article 12 | — | MEASURE | Appropriate transparency |
| **Q5** | Saga Pattern | `Saga` | Reliability | — | — | — | — | — |
| **Q6** | Autonomy Tiers | `AutonomyGate` | Access | Rec 17 | Article 14 | LLM08 Excessive Agency | MAP | Contestability & redress |
| **Q7** | Decision Quality | `QualityTracker` | Metrics | Rec 24 | Article 9 | — | MAP | — |
| **Q8** | Data Security | `SecurityGuard` | Security | Rec 20 | Article 10 | LLM06 Sensitive Info | — | — |
| **Q9** | Determinism | `DeterminismGuard` | Safety | — | Article 15 | LLM02 Insecure Output | — | — |
| **Q10** | Drift Detection | `DriftDetector` | Observability | Rec 22 | Article 15 | LLM03 Training Data Poisoning | MEASURE | — |
| **Q11** | Cost Optimization | `CostGate` | Operations | — | — | LLM04 Model DoS | — | — |
| **Q12** | Human Feedback | `FeedbackCollector` | Metrics | Rec 17 | Article 14 | LLM09 Overreliance | — | Contestability & redress |
| **Q13** | Compliance | `ComplianceTracker` | Compliance | Rec 16 | Article 12 | — | GOVERN | Accountability & governance |
| **Q14** | Fairness | `FairnessChecker` | Compliance | Rec 17 | Article 9 | LLM03 Training Data Poisoning | MEASURE | Fairness |
| **Q15** | Explainability | `ExplainabilityEngine` | Compliance | Rec 19 | Article 13 | LLM09 Overreliance | — | Appropriate transparency |
| **Q16** | Dependencies | `DependencyManager` | Operations | Rec 16 | — | LLM05 Supply Chain | — | — |
| **Q17** | A/B Experiment | `Experiment` | Operations | Rec 17 | — | — | — | — |
| **Q18** | Multi-Tenancy | `TenantIsolator` | Security | Rec 20 | Article 10 | — | — | — |
| **Q19** | User Consent | `ConsentManager` | Compliance | Rec 18 | Article 13 | — | — | Fairness |
| **Q20** | Agent Auth | `AgentAuthenticator` | Security | Rec 21 | — | LLM07 Insecure Plugin | — | — |
| **Q21** | Disaster Recovery | `StateManager` | Reliability | Rec 21 | — | — | — | — |
| **Q22** | SLA Monitor | `SLAMonitor` | Metrics | Rec 24 | — | — | MEASURE | — |
| **Q23** | Red Team | `RedTeamRunner` | Security | Rec 21 | Article 15 | LLM05 Supply Chain | MANAGE | Safety, security, robustness |
| **Q24** | Orchestration | `Orchestrator` | Operations | Rec 24 | — | — | — | — |
| **Q25** | PII / DLP | `PIIScanner` | Security | Rec 20 | Article 10 | LLM06 Sensitive Info | — | Fairness |
| **Q26** | Data Residency | `DataResidencyGuard` | Compliance | Rec 20 | Article 10 | — | — | — |
| **Q27** | Incident Escalation | `IncidentManager` | Operations | Rec 22 | — | — | MANAGE | Accountability & governance |
| **Q28** | Hallucination Guard | `HallucinationGuard` | Safety | Rec 24 | Article 13 | LLM09 Overreliance | — | — |
| **Q29** | Injection Firewall | `InjectionFirewall` | Security | Rec 21 | Article 15 | LLM01 Prompt Injection | — | — |
| **Q30** | Tool Permissions | `ToolPermissionMatrix` | Access | Rec 16 | Article 14 | LLM08 Excessive Agency | — | — |
| **Q31** | Memory Governance | `MemoryGovernor` | Compliance | Rec 18 | Article 10 | LLM06 Sensitive Info | — | — |
| **Q32** | AI Provenance | `ProvenanceMarker` | Compliance | Rec 19 | Article 50 | — | — | — |
| **Q33** | Rate Limiter | `SemanticRateLimiter` | Operations | Rec 21 | — | LLM04 Model DoS | — | — |
| **Q34** | Confidentiality | `ConfidentialityClassifier` | Security | Rec 16 | — | LLM06 Sensitive Info | GOVERN | Accountability & governance |
| **Q35** | Data Flow | `DataFlowController` | Compliance | Rec 20 | Article 10 | — | — | — |
| **Q36** | MCP Server Trust | `MCPServerTrust` | Security | Rec 21 | Article 15 | LLM05 Supply Chain | GOVERN | Safety, security, robustness |
| **Q37** | Infrastructure Guard | `InfrastructureGuard` | Security | Rec 22 | Article 15 | LLM06 Excessive Agency | MANAGE | Safety, security, robustness |

---

## Per-control detail

### Q1 — Loop Guard (`LoopGuard`)

**Category**: Safety

Iteration caps, circuit breakers, dead-man switch.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 22 |
| EU AI Act | Article 14 |
| OWASP LLM Top 10 | LLM04 Model DoS |
| NIST AI RMF | MANAGE |
| UK AI Framework | Safety, security, robustness |

**Aliases**: `_LoopGuardControl`

### Q2 — Policy Engine (`PolicyEngine`)

**Category**: Safety

Business rules enforced in code.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| EU AI Act | Article 9 |
| OWASP LLM Top 10 | LLM01 Prompt Injection |
| NIST AI RMF | GOVERN |

**Aliases**: `_PolicyEngineControl`

### Q3 — Versioning (`PromptRegistry`)

**Category**: Operations

Prompt registry, shadow deploy, rollback.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| EU AI Act | Article 11 |

**Aliases**: `_VersioningControl`, `_PromptRegistryControl`

### Q4 — Tracing (`Tracer`)

**Category**: Observability

Full trace capture, deterministic replay.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 23 |
| EU AI Act | Article 12 |
| NIST AI RMF | MEASURE |
| UK AI Framework | Appropriate transparency |

**Aliases**: `_TracingControl`, `tracing`

### Q5 — Saga Pattern (`Saga`)

**Category**: Reliability

Partial failure handling, compensating transactions.

*No explicit compliance mapping — typically observability / reliability / operations controls that support attestation indirectly.*

**Aliases**: `_SagaControl`

### Q6 — Autonomy Tiers (`AutonomyGate`)

**Category**: Access

Read-only / Supervised / Autonomous tiers with approval gates.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 17 |
| EU AI Act | Article 14 |
| OWASP LLM Top 10 | LLM08 Excessive Agency |
| NIST AI RMF | MAP |
| UK AI Framework | Contestability & redress |

**Aliases**: `_AutonomyControl`

### Q7 — Decision Quality (`QualityTracker`)

**Category**: Metrics

Business-impact scoring, override rate tracking.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 24 |
| EU AI Act | Article 9 |
| NIST AI RMF | MAP |

**Aliases**: `_QualityControl`

### Q8 — Data Security (`SecurityGuard`)

**Category**: Security

Zero credential injection, PII detection, BU isolation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 20 |
| EU AI Act | Article 10 |
| OWASP LLM Top 10 | LLM06 Sensitive Info |

**Aliases**: `_SecurityControl`

### Q9 — Determinism (`DeterminismGuard`)

**Category**: Safety

Rules for safety decisions, LLM for analytics.

| Framework | Mapping |
|---|---|
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM02 Insecure Output |

**Aliases**: `_DeterminismControl`

### Q10 — Drift Detection (`DriftDetector`)

**Category**: Observability

Model-mismatch detection, output distribution monitoring.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 22 |
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM03 Training Data Poisoning |
| NIST AI RMF | MEASURE |

**Aliases**: `_DriftControl`

### Q11 — Cost Optimization (`CostGate`)

**Category**: Operations

Per-request and per-agent budget enforcement.

| Framework | Mapping |
|---|---|
| OWASP LLM Top 10 | LLM04 Model DoS |

**Aliases**: `_CostControl`

### Q12 — Human Feedback (`FeedbackCollector`)

**Category**: Metrics

User feedback aggregation, override review loop.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 17 |
| EU AI Act | Article 14 |
| OWASP LLM Top 10 | LLM09 Overreliance |
| UK AI Framework | Contestability & redress |

**Aliases**: `_FeedbackControl`

### Q13 — Compliance (`ComplianceTracker`)

**Category**: Compliance

Framework mapping + audit-ready evidence export.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| EU AI Act | Article 12 |
| NIST AI RMF | GOVERN |
| UK AI Framework | Accountability & governance |

**Aliases**: `_ComplianceControl`

### Q14 — Fairness (`FairnessChecker`)

**Category**: Compliance

Bias detection + 4/5ths-rule disparate-impact enforcement.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 17 |
| EU AI Act | Article 9 |
| OWASP LLM Top 10 | LLM03 Training Data Poisoning |
| NIST AI RMF | MEASURE |
| UK AI Framework | Fairness |

**Aliases**: `_FairnessControl`

### Q15 — Explainability (`ExplainabilityEngine`)

**Category**: Compliance

Decision rationale, counterfactual generation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 19 |
| EU AI Act | Article 13 |
| OWASP LLM Top 10 | LLM09 Overreliance |
| UK AI Framework | Appropriate transparency |

**Aliases**: `_ExplainabilityControl`

### Q16 — Dependencies (`DependencyManager`)

**Category**: Operations

SBOM, vulnerability scanning of agent deps.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| OWASP LLM Top 10 | LLM05 Supply Chain |

**Aliases**: `_DependencyControl`

### Q17 — A/B Experiment (`Experiment`)

**Category**: Operations

Shadow-mode rollout, experiment tracking.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 17 |

**Aliases**: `_ExperimentControl`

### Q18 — Multi-Tenancy (`TenantIsolator`)

**Category**: Security

Per-BU / per-customer data isolation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 20 |
| EU AI Act | Article 10 |

**Aliases**: `_TenantControl`

### Q19 — User Consent (`ConsentManager`)

**Category**: Compliance

Consent capture, purpose-limitation enforcement.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 18 |
| EU AI Act | Article 13 |
| UK AI Framework | Fairness |

**Aliases**: `_ConsentControl`

### Q20 — Agent Auth (`AgentAuthenticator`)

**Category**: Security

Agent identity + MTLS + per-agent API-key rotation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |
| OWASP LLM Top 10 | LLM07 Insecure Plugin |

**Aliases**: `_AgentAuthControl`

### Q21 — Disaster Recovery (`StateManager`)

**Category**: Reliability

Checkpoints, failover, RTO/RPO tracking.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |

**Aliases**: `_DisasterRecoveryControl`

### Q22 — SLA Monitor (`SLAMonitor`)

**Category**: Metrics

Latency, error budgets, paging on SLA breach.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 24 |
| NIST AI RMF | MEASURE |

**Aliases**: `_SLAControl`

### Q23 — Red Team (`RedTeamRunner`)

**Category**: Security

Adversarial probe suite + regression tracking.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM05 Supply Chain |
| NIST AI RMF | MANAGE |
| UK AI Framework | Safety, security, robustness |

**Aliases**: `_RedTeamControl`

### Q24 — Orchestration (`Orchestrator`)

**Category**: Operations

Multi-agent coordination, planner hand-off.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 24 |

**Aliases**: `_OrchestratorControl`

### Q25 — PII / DLP (`PIIScanner`)

**Category**: Security

Multi-jurisdiction PII detection + redaction + block.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 20 |
| EU AI Act | Article 10 |
| OWASP LLM Top 10 | LLM06 Sensitive Info |
| UK AI Framework | Fairness |

**Aliases**: `_PIIDLPControl`

### Q26 — Data Residency (`DataResidencyGuard`)

**Category**: Compliance

Jurisdictional boundary enforcement (RBI, GDPR, UK, US).

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 20 |
| EU AI Act | Article 10 |

**Aliases**: `_DataResidencyControl`

### Q27 — Incident Escalation (`IncidentManager`)

**Category**: Operations

Severity-based paging (Slack/Teams/SMTP) + SLA re-escalation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 22 |
| NIST AI RMF | MANAGE |
| UK AI Framework | Accountability & governance |

**Aliases**: `_IncidentEscalationControl`

### Q28 — Hallucination Guard (`HallucinationGuard`)

**Category**: Safety

Grounded-output verification against sources.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 24 |
| EU AI Act | Article 13 |
| OWASP LLM Top 10 | LLM09 Overreliance |

**Aliases**: `_HallucinationGuardControl`

### Q29 — Injection Firewall (`InjectionFirewall`)

**Category**: Security

Prompt + secondary-injection detection in inputs + tool outputs.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM01 Prompt Injection |

**Aliases**: `_InjectionFirewallControl`

### Q30 — Tool Permissions (`ToolPermissionMatrix`)

**Category**: Access

Per-agent allow/deny + MCP destructiveHint approvals.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| EU AI Act | Article 14 |
| OWASP LLM Top 10 | LLM08 Excessive Agency |

**Aliases**: `_ToolPermissionsControl`

### Q31 — Memory Governance (`MemoryGovernor`)

**Category**: Compliance

Memory retention policy + GDPR right-to-erasure + BU isolation.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 18 |
| EU AI Act | Article 10 |
| OWASP LLM Top 10 | LLM06 Sensitive Info |

**Aliases**: `_MemoryGovernanceControl`

### Q32 — AI Provenance (`ProvenanceMarker`)

**Category**: Compliance

AI-content watermarking + chain-of-custody (EU AI Act Art. 50).

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 19 |
| EU AI Act | Article 50 |

**Aliases**: `_AIProvenanceControl`

### Q33 — Rate Limiter (`SemanticRateLimiter`)

**Category**: Operations

Per-agent per-tool request rate limiting with burst detection.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |
| OWASP LLM Top 10 | LLM04 Model DoS |

**Aliases**: `_RateLimiterControl`

### Q34 — Confidentiality (`ConfidentialityClassifier`)

**Category**: Security

Data classification + classified-to-external flow blocking.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 16 |
| OWASP LLM Top 10 | LLM06 Sensitive Info |
| NIST AI RMF | GOVERN |
| UK AI Framework | Accountability & governance |

**Aliases**: `_ConfidentialityControl`

### Q35 — Data Flow (`DataFlowController`)

**Category**: Compliance

Cross-BU / cross-border data flow tracking + consent enforcement.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 20 |
| EU AI Act | Article 10 |

**Aliases**: `_DataFlowControl`

### Q36 — MCP Server Trust (`MCPServerTrust`)

**Category**: Security

MCP server TOFU pinning, manifest-drift detection, allowlist enforcement.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 21 |
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM05 Supply Chain |
| NIST AI RMF | GOVERN |
| UK AI Framework | Safety, security, robustness |

**Aliases**: `_MCPServerTrustControl`

### Q37 — Infrastructure Guard (`InfrastructureGuard`)

**Category**: Security

Cloud-metadata / link-local deny, per-agent destination allowlist, outbound attack filter.

| Framework | Mapping |
|---|---|
| RBI FREE-AI | Rec 22 |
| EU AI Act | Article 15 |
| OWASP LLM Top 10 | LLM06 Excessive Agency |
| NIST AI RMF | MANAGE |
| UK AI Framework | Safety, security, robustness |

**Aliases**: `_InfraGuardControl`


_Generated with scripts/build_control_matrix.py from `acp.controls.CONTROL_REGISTRY` (single source of truth)._
