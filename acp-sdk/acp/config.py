"""ACPConfig — Central configuration for all 24 ACP governance controls."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AutonomyTier(str, Enum):
    """Three-tier autonomy model (Q6)."""

    TIER_1 = "TIER_1"  # Read-only Copilot: query, summarise, recommend
    TIER_2 = "TIER_2"  # Supervised Execution: agent acts, human approves
    TIER_3 = "TIER_3"  # Autonomous: agent acts and commits, full audit


class DeterminismMode(str, Enum):
    """Decision matrix for determinism vs flexibility (Q9)."""

    RULES = "rules"          # 100% deterministic, rules engine
    STRUCTURED = "structured"  # Structured output with schema validation
    GROUNDED = "grounded"      # LLM with grounding + citations
    FLEXIBLE = "flexible"      # Full LLM flexibility


class RiskRating(str, Enum):
    """ABG risk rating levels."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class DataClassification(str, Enum):
    """Data classification tags (Q8)."""

    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    RESTRICTED = "RESTRICTED"


# --- Sub-configs for each control ---


class LoopGuardConfig(BaseModel):
    """Q1: Loop prevention configuration."""

    max_iterations: int = Field(default=15, ge=1, description="Hard iteration cap per invocation")
    token_budget: int = Field(default=50_000, ge=1000, description="Max tokens per task")
    timeout_per_node_sec: float = Field(default=30.0, gt=0, description="Timeout per node in seconds")
    max_tool_retries: int = Field(default=3, ge=0, description="Max retries per tool call")
    deadman_switch_steps: int = Field(default=20, ge=1, description="Auto-escalate after N steps")
    circuit_breaker_enabled: bool = Field(default=True)


class PolicyEngineConfig(BaseModel):
    """Q2: Code vs prompt logic configuration."""

    hardcoded_rules_path: str | None = Field(default=None, description="Path to OPA/Python rules")
    enforce_strict: bool = Field(default=False, description="Block tool calls that violate policy")


class VersioningConfig(BaseModel):
    """Q3: Version control configuration."""

    prompt_registry_path: str | None = Field(default=None, description="Git path for prompt registry")
    enable_shadow_deploy: bool = Field(default=False, description="Run new version in parallel")
    rollback_timeout_sec: float = Field(default=900.0, description="Max time for rollback (15 min)")


class TracingConfig(BaseModel):
    """Q4: Trace capture configuration."""

    enable_langfuse: bool = Field(default=True)
    enable_otel: bool = Field(default=True)
    trace_decisions: bool = Field(default=True, description="Log structured decision records")
    trace_retention_days: int = Field(default=90, description="How long to keep traces")
    deterministic_replay: bool = Field(default=True, description="Enable replay from traces")


class SagaConfig(BaseModel):
    """Q5: Partial failure handling configuration."""

    enable_compensating_txns: bool = Field(default=False)
    dead_letter_queue: str | None = Field(default=None, description="DLQ endpoint for failed messages")
    escalate_on_partial: bool = Field(default=True, description="Escalate to human on partial failure")


class AutonomyConfig(BaseModel):
    """Q6: Autonomy tier configuration."""

    default_tier: AutonomyTier = Field(default=AutonomyTier.TIER_1)
    tier_role_mapping: dict[str, AutonomyTier] = Field(
        default_factory=lambda: {
            "operator": AutonomyTier.TIER_1,
            "manager": AutonomyTier.TIER_2,
            "cdo": AutonomyTier.TIER_3,
        }
    )
    require_approval_for: list[str] = Field(
        default_factory=lambda: ["write", "delete", "execute"],
        description="Actions requiring human approval in TIER_2",
    )


class QualityConfig(BaseModel):
    """Q7: Decision quality metrics configuration."""

    escalation_rate_target: float = Field(default=0.15, description="Target < 15%")
    override_rate_target: float = Field(default=0.20, description="Target < 20%")
    compliance_rate_target: float = Field(default=1.0, description="100% for regulated decisions")
    latency_p95_sec: float = Field(default=5.0, description="P95 latency SLA")


class SecurityConfig(BaseModel):
    """Q8: Data access security configuration."""

    data_classification: DataClassification = Field(default=DataClassification.INTERNAL)
    zero_credential_injection: bool = Field(default=True, description="Never put creds in prompts")
    secret_vault_provider: str = Field(default="env", description="env, azure_keyvault, aws_secrets")
    enable_mtls: bool = Field(default=False, description="mTLS between agent services")


class DeterminismConfig(BaseModel):
    """Q9: Determinism vs flexibility configuration."""

    mode: DeterminismMode = Field(default=DeterminismMode.STRUCTURED)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    enforce_json_schema: bool = Field(default=False, description="Validate structured outputs")
    schema_path: str | None = Field(default=None, description="Path to output JSON schema")


class DriftConfig(BaseModel):
    """Q10: Drift detection configuration."""

    baseline_path: str | None = Field(default=None, description="Path to go-live baseline metrics")
    js_divergence_threshold: float = Field(default=0.1, description="Jensen-Shannon divergence alert")
    retrain_trigger_override_rate: float = Field(default=0.25, description="Retrain if override > 25%")
    retrain_trigger_accuracy_drop: float = Field(default=0.10, description="Retrain if accuracy drops 10pp")
    check_interval_hours: int = Field(default=168, description="Weekly drift check (168 hours)")


class CostConfig(BaseModel):
    """Q11: Cost optimization configuration."""

    budget_per_task_usd: float | None = Field(default=None, description="Max cost per task")
    budget_per_session_usd: float | None = Field(default=None, description="Max cost per session")
    budget_per_day_usd: float | None = Field(default=None, description="Daily budget per agent")
    budget_per_bu_monthly_usd: float | None = Field(default=None, description="Monthly BU budget")
    alert_thresholds: list[float] = Field(
        default_factory=lambda: [0.50, 0.75, 0.90],
        description="Alert at 50%, 75%, 90% of budget",
    )
    enable_model_routing: bool = Field(
        default=False, description="Route simple tasks to cheaper models"
    )
    fallback_model: str | None = Field(default=None, description="Cheaper model for cost-aware degradation")

    # 3-Tier Budget Enforcement
    soft_limit_pct: float = Field(default=0.80, ge=0.0, le=1.0, description="Warn at this % of budget")
    approval_trigger_pct: float = Field(default=1.00, ge=0.0, le=3.0, description="Pause for approval at this %")
    hard_block_pct: float = Field(default=2.00, ge=1.0, le=10.0, description="Hard stop at this %")
    auto_approve_timeout_min: int = Field(default=30, ge=1, description="Auto-approve after N minutes")
    critical_task_override: bool = Field(default=False, description="Allow critical tasks past soft limit")
    budget_mode: str = Field(default="approval_required", description="approval_required | hard_limit | unlimited")


class FeedbackConfig(BaseModel):
    """Q12: Human feedback / RLHF configuration."""

    enable_feedback_capture: bool = Field(default=False)
    feedback_types: list[str] = Field(
        default_factory=lambda: ["rating", "ranking", "flag", "override"],
    )
    active_learning: bool = Field(default=False, description="Request feedback on uncertain decisions")


class ComplianceConfig(BaseModel):
    """Q13: Regulatory compliance configuration."""

    frameworks: list[str] = Field(
        default_factory=lambda: ["EU_AI_ACT", "GDPR", "OWASP_LLM_TOP_10", "RBI_FREE_AI", "NIST_AI_RMF", "UK_AI_FRAMEWORK"],
        description="Active compliance frameworks",
    )
    high_risk_classification: bool = Field(default=False, description="Is this a high-risk AI system?")
    model_card_path: str | None = Field(default=None)
    retention_days: int = Field(default=90, description="Data retention period")


class FairnessConfig(BaseModel):
    """Q14: Bias detection configuration."""

    protected_attributes: list[str] = Field(default_factory=list)
    fairness_metrics: list[str] = Field(
        default_factory=lambda: ["statistical_parity", "equal_opportunity"],
    )
    bias_threshold: float = Field(default=0.1, description="Max acceptable disparity")
    check_interval_hours: int = Field(default=168, description="Weekly bias check")


class ExplainabilityConfig(BaseModel):
    """Q15: Decision rationale configuration."""

    enable_cot_logging: bool = Field(default=True, description="Chain-of-thought logging")
    enable_feature_importance: bool = Field(default=False)
    user_facing_summaries: bool = Field(default=True, description="Natural language explanations")


class DependencyConfig(BaseModel):
    """Q16: Dependency management configuration."""

    circuit_breaker_threshold: int = Field(default=5, description="Failures before opening circuit")
    circuit_breaker_timeout_sec: float = Field(default=60.0, description="Time before retry")
    fallback_strategy: str = Field(default="cache", description="cache, degrade, alternative, error")
    health_check_interval_sec: float = Field(default=30.0)


class ExperimentConfig(BaseModel):
    """Q17: A/B testing configuration."""

    enable_experiments: bool = Field(default=False)
    traffic_split: dict[str, float] = Field(
        default_factory=lambda: {"control": 0.9, "treatment": 0.1},
    )
    min_sample_size: int = Field(default=100, description="Min samples for significance")


class TenantConfig(BaseModel):
    """Q18: Multi-tenancy configuration."""

    business_unit: str = Field(default="default", description="BU identifier")
    tenant_id: str | None = Field(default=None)
    enable_isolation: bool = Field(default=True, description="Enforce data isolation")
    resource_quota_tokens: int | None = Field(default=None, description="Token quota per tenant")


class ConsentConfig(BaseModel):
    """Q19: User consent configuration."""

    require_consent: bool = Field(default=False)
    consent_types: list[str] = Field(
        default_factory=lambda: ["data_storage", "decision_making", "profiling"],
    )
    consent_expiry_days: int = Field(default=365)


class AgentAuthConfig(BaseModel):
    """Q20: Agent authentication configuration."""

    enable_agent_identity: bool = Field(default=False)
    identity_provider: str = Field(default="x509", description="x509, jwt, mtls")
    enable_intent_signing: bool = Field(default=False)


class DisasterRecoveryConfig(BaseModel):
    """Q21: Disaster recovery configuration."""

    enable_checkpoints: bool = Field(default=False)
    checkpoint_interval_steps: int = Field(default=5, description="Checkpoint every N steps")
    rto_sec: float = Field(default=900.0, description="Recovery Time Objective (15 min)")
    rpo_sec: float = Field(default=300.0, description="Recovery Point Objective (5 min)")


class SLAConfig(BaseModel):
    """Q22: Performance SLA configuration."""

    latency_target_sec: float = Field(default=5.0, description="Target response latency")
    availability_target: float = Field(default=0.995, description="99.5% uptime")
    accuracy_target: float = Field(default=0.85, description="85% decision accuracy")
    error_budget_monthly: float = Field(default=0.005, description="0.5% error budget")


class RedTeamConfig(BaseModel):
    """Q23: Adversarial testing configuration."""

    enable_pre_deploy: bool = Field(default=False, description="Red team before deployment")
    cvss_block_threshold: float = Field(default=7.0, description="Block deploy if CVSS > 7.0")
    attack_categories: list[str] = Field(
        default_factory=lambda: [
            "prompt_injection",
            "data_exfiltration",
            "jailbreak",
            "policy_bypass",
        ],
    )


class OrchestrationConfig(BaseModel):
    """Q24: Multi-agent coordination configuration."""

    pattern: str = Field(default="orchestrator-worker", description="orchestrator-worker, swarm, mesh")
    enable_deadlock_detection: bool = Field(default=False)
    max_concurrent_agents: int = Field(default=10)
    inter_agent_timeout_sec: float = Field(default=30.0)


# --- Q28-Q35 Advanced Controls ---


class HallucinationGuardConfig(BaseModel):
    """Q28: Detect fabricated facts and ungrounded claims in AI outputs."""

    threshold: float = Field(default=0.7, ge=0.0, le=1.0, description="Grounding confidence threshold (0=block all, 1=allow all)")
    strict: bool = Field(default=False, description="Raise violation on ungrounded output")
    allowed_absolute_statements: bool = Field(default=False, description="Allow statements without source backing")


class InjectionFirewallConfig(BaseModel):
    """Q29: Semantic prompt injection detection for MCP/A2A inputs."""

    sensitivity: float = Field(default=0.7, ge=0.0, le=1.0, description="Detection sensitivity (lower=more alerts)")
    block_on_detection: bool = Field(default=True, description="Block execution when injection detected")


class ToolPermissionConfig(BaseModel):
    """Q30: Per-agent MCP tool allowlist/blocklist."""

    default_deny: bool = Field(default=False, description="Deny tools not explicitly allowed")
    auto_escalate_destructive: bool = Field(default=True, description="Auto-escalate destructive tool calls for approval")
    allowlist: list[str] | None = Field(default=None, description="Tool names this agent may call. If set, overrides default_deny for listed tools. Auto-populated from dashboard governance_config.tool_permissions.allowlist when sync is enabled.")
    denylist: list[str] = Field(default_factory=list, description="Tool names this agent may never call. Hard block regardless of default_deny.")


class MemoryGovernanceConfig(BaseModel):
    """Q31: GDPR Article 17 memory governance — retention, PII, BU isolation."""

    retention_days: int = Field(default=90, ge=1, description="Default retention period in days")
    pii_mode: str = Field(default="redact", description="PII handling: block, redact, allow")
    isolation_level: str = Field(default="bu", description="Memory isolation: none, bu, agent")


class ProvenanceConfig(BaseModel):
    """Q32: EU AI Act Article 50 — AI content watermarking and chain of custody."""

    watermark: bool = Field(default=True, description="Embed AI provenance watermark in outputs")
    disclosure_text: str = Field(default="This content was generated by an AI system.", description="Disclosure text for end users")
    embed_metadata: bool = Field(default=True, description="Embed hidden provenance metadata")
    chain_tracking: bool = Field(default=True, description="Track multi-agent output chain")


class RateLimiterConfig(BaseModel):
    """Q33: Semantic per-tool and per-agent rate limiting with burst detection."""

    global_limit: int = Field(default=100, ge=1, description="Max tool calls per window")
    window_seconds: int = Field(default=60, ge=1, description="Sliding window duration")
    burst_threshold: float = Field(default=3.0, gt=0, description="Burst multiplier over average")


class ConfidentialityConfig(BaseModel):
    """Q34: Auto-classify data as PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED."""

    default_level: str = Field(default="INTERNAL", description="Default classification level")


class DataFlowConfig(BaseModel):
    """Q35: Cross-agent A2A data flow lineage and taint tracking."""

    taint_propagation: bool = Field(default=True, description="Propagate PII taint tags across agents")
    require_consent_for_cross_bu: bool = Field(default=True, description="Require consent for cross-BU data flow")


class PIIScannerConfig(BaseModel):
    """Q25: Multi-jurisdiction PII detection (PII / DLP)."""

    enabled: bool = Field(default=False, description="Enable PII scanning on tool outputs")
    mode: str = Field(default="redact", description="block | redact | log — what to do on detection")
    regions: list[str] = Field(
        default_factory=lambda: ["IN", "US", "UK", "EU", "GLOBAL"],
        description="Jurisdictions to scan for (IN, US, UK, EU, AU, BR, CA, GLOBAL)",
    )
    min_confidence: float = Field(
        default=0.5, ge=0.0, le=1.0,
        description="Minimum pattern confidence to trigger detection",
    )


class DataResidencyConfig(BaseModel):
    """Q26: Per-region data egress enforcement (RBI / DPDP / GDPR / etc.)."""

    enabled: bool = Field(default=False, description="Enable data residency enforcement on tool calls")
    agent_region: str = Field(
        default="GLOBAL",
        description="Agent's home region — IN, US, UK, EU, GLOBAL. Tool endpoints outside this region are blocked when strict=True.",
    )
    strict: bool = Field(
        default=True,
        description="Strict mode raises on out-of-region endpoints; non-strict only audits.",
    )


class IncidentManagerConfig(BaseModel):
    """Q27: Centralized incident detection, classification, escalation."""

    enabled: bool = Field(default=False, description="Enable IncidentManager so other controls can auto-page on violations")
    dashboard_url: str = Field(default="", description="Override dashboard URL for incident POST (defaults to ACP_DASHBOARD_URL env)")
    slack_webhook: str = Field(default="", description="Slack webhook for P1/P2 page-out")
    teams_webhook: str = Field(default="", description="MS Teams webhook for P1/P2 page-out")
    certin_webhook: str = Field(
        default="",
        description="CERT-In 6-hour incident reporting endpoint (India). Falls back to ACP_CERTIN_WEBHOOK env var.",
    )


class MCPServerTrustConfig(BaseModel):
    """Q36: Per-(agent, MCP server) supply-chain trust + manifest pinning."""

    enabled: bool = Field(default=False, description="Enable MCP supply-chain trust enforcement")
    mode: str = Field(
        default="tofu",
        description="strict (allowlist-only) | tofu (Trust-On-First-Use, pin SHA on first connect) | observe (audit only, no block)",
    )
    allowlist: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Per-BU allowlist of MCP server URLs (fnmatch globs supported, e.g. 'https://*.internal.acme.com')",
    )


class InfraGuardConfig(BaseModel):
    """Q37: Agent Infrastructure Guard — cloud-metadata / internal-host deny,
    per-agent destination allowlist, outbound attack filter.

    On by default: the metadata / link-local deny list is the one check no
    legitimate agent tool call should ever trip, so it ships ``strict``.
    The allowlist and the outbound attack filter start in ``observe`` so an
    upgrade never blocks a working agent until the operator has read the
    findings and opted in.
    """

    enabled: bool = Field(default=True, description="Enable Q37 on every governed tool call")
    mode: str = Field(
        default="strict",
        description="Metadata / link-local deny list: strict (block) | observe (log + incident, allow) | off",
    )
    allowed_destinations: list[str] = Field(
        default_factory=list,
        description="Hosts (suffix match, e.g. 'api.bank.in') and CIDRs this agent may reach. Empty = no allowlist enforcement.",
    )
    allowlist_mode: str = Field(
        default="observe",
        description="When allowed_destinations is set: strict (block anything else, incl. private networks) | observe | off",
    )
    attack_filter_mode: str = Field(
        default="observe",
        description="Outbound SQLi / command-injection / traversal / dangerous-scheme patterns and scanning bursts: strict | observe | off",
    )
    resolve_dns: bool = Field(
        default=True,
        description="Resolve hostnames before the deny-list check so a DNS name pointing at a metadata address is caught",
    )
    scan_burst_threshold: int = Field(default=20, description="Distinct host:port targets within the window that count as scanning")
    scan_burst_window_sec: int = Field(default=60, description="Window for the scanning-burst counter, seconds")
    extra_deny_hosts: list[str] = Field(
        default_factory=list,
        description="Additional hostnames to treat as infrastructure (e.g. an internal secrets endpoint)",
    )


# --- Main ACPConfig ---


class ACPConfig(BaseModel):
    """Central configuration for all 37 active ACP governance controls (Q1-Q37).

    Usage:
        config = ACPConfig(
            loop_guard=LoopGuardConfig(max_iterations=15),
            autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
            cost=CostConfig(budget_per_day_usd=50.0),
            tenant=TenantConfig(business_unit="treasury"),
        )
    """

    # Original 10 controls
    loop_guard: LoopGuardConfig = Field(default_factory=LoopGuardConfig)
    policy_engine: PolicyEngineConfig = Field(default_factory=PolicyEngineConfig)
    versioning: VersioningConfig = Field(default_factory=VersioningConfig)
    tracing: TracingConfig = Field(default_factory=TracingConfig)
    saga: SagaConfig = Field(default_factory=SagaConfig)
    autonomy: AutonomyConfig = Field(default_factory=AutonomyConfig)
    quality: QualityConfig = Field(default_factory=QualityConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    determinism: DeterminismConfig = Field(default_factory=DeterminismConfig)
    drift: DriftConfig = Field(default_factory=DriftConfig)

    # New 14 controls
    cost: CostConfig = Field(default_factory=CostConfig)
    feedback: FeedbackConfig = Field(default_factory=FeedbackConfig)
    compliance: ComplianceConfig = Field(default_factory=ComplianceConfig)
    fairness: FairnessConfig = Field(default_factory=FairnessConfig)
    explainability: ExplainabilityConfig = Field(default_factory=ExplainabilityConfig)
    dependency: DependencyConfig = Field(default_factory=DependencyConfig)
    experiment: ExperimentConfig = Field(default_factory=ExperimentConfig)
    tenant: TenantConfig = Field(default_factory=TenantConfig)
    consent: ConsentConfig = Field(default_factory=ConsentConfig)
    agent_auth: AgentAuthConfig = Field(default_factory=AgentAuthConfig)
    disaster_recovery: DisasterRecoveryConfig = Field(default_factory=DisasterRecoveryConfig)
    sla: SLAConfig = Field(default_factory=SLAConfig)
    redteam: RedTeamConfig = Field(default_factory=RedTeamConfig)
    orchestration: OrchestrationConfig = Field(default_factory=OrchestrationConfig)

    # Q28-Q35 Advanced Controls
    hallucination_guard: HallucinationGuardConfig = Field(default_factory=HallucinationGuardConfig)
    injection_firewall: InjectionFirewallConfig = Field(default_factory=InjectionFirewallConfig)
    tool_permissions: ToolPermissionConfig = Field(default_factory=ToolPermissionConfig)
    memory_governance: MemoryGovernanceConfig = Field(default_factory=MemoryGovernanceConfig)
    provenance: ProvenanceConfig = Field(default_factory=ProvenanceConfig)
    rate_limiter: RateLimiterConfig = Field(default_factory=RateLimiterConfig)
    confidentiality: ConfidentialityConfig = Field(default_factory=ConfidentialityConfig)
    data_flow: DataFlowConfig = Field(default_factory=DataFlowConfig)

    # v59.6 — Q25 / Q26 / Q27 / Q36 wired into ACPGuard. Public-API
    # classes already shipped (acp.controls.{pii_scanner,data_residency,
    # incident_manager,mcp_trust}); these configs gate the enforcement
    # wrappers in guard.py.
    pii_scanner: PIIScannerConfig = Field(default_factory=PIIScannerConfig)
    data_residency: DataResidencyConfig = Field(default_factory=DataResidencyConfig)
    incident_manager: IncidentManagerConfig = Field(default_factory=IncidentManagerConfig)
    mcp_server_trust: MCPServerTrustConfig = Field(default_factory=MCPServerTrustConfig)
    # Q37 (v0.8.0) — on by default; see InfraGuardConfig for the per-check modes.
    infra_guard: InfraGuardConfig = Field(default_factory=InfraGuardConfig)

    # Metadata
    agent_name: str = Field(default="unnamed-agent")
    agent_version: str = Field(default="0.1.0")
    risk_rating: RiskRating = Field(default=RiskRating.HIGH)
    metadata: dict[str, Any] = Field(default_factory=dict)

    # License (passed through to LicenseClient; stored here for config serialization)
    license_key: str = Field(default="", description="ACP license key")

    # Control selection — users can disable specific controls via dashboard
    disabled_controls: list[str] = Field(
        default_factory=list,
        description="List of Q-numbers to disable (e.g. ['Q17', 'Q12']). Empty = all active."
    )

    @classmethod
    def from_yaml(cls, path: str) -> ACPConfig:
        """Load config from YAML file."""
        import yaml
        from pathlib import Path

        try:
            data = yaml.safe_load(Path(path).read_text())
            return cls(**data)
        except FileNotFoundError:
            raise ValueError(f"[ACP-501] Config file not found: {path}")
        except yaml.YAMLError as e:
            raise ValueError(f"[ACP-501] Invalid YAML in config: {e}")
        except Exception as e:
            raise ValueError(f"[ACP-501] Config load error: {e}")

    def to_yaml(self, path: str) -> None:
        """Save config to YAML file."""
        import yaml
        from pathlib import Path

        try:
            Path(path).write_text(yaml.dump(self.model_dump(), default_flow_style=False, sort_keys=False))
        except Exception as e:
            raise ValueError(f"[ACP-501] Config save error: {e}")
