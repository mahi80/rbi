"""ACP Controls — 36 active governance control implementations (Q1-Q36).

Q1:  LoopGuard            Q13: ComplianceTracker     Q25: PIIScanner
Q2:  PolicyEngine         Q14: FairnessChecker       Q26: DataResidencyGuard
Q3:  PromptRegistry       Q15: ExplainabilityEngine  Q27: IncidentManager
Q4:  Tracer               Q16: DependencyManager     Q28: HallucinationGuard
Q5:  Saga                 Q17: Experiment            Q29: InjectionFirewall
Q6:  AutonomyGate         Q18: TenantIsolator        Q30: ToolPermissionMatrix
Q7:  QualityTracker       Q19: ConsentManager        Q31: MemoryGovernor
Q8:  SecurityGuard        Q20: AgentAuthenticator    Q32: ProvenanceMarker
Q9:  DeterminismGuard     Q21: StateManager          Q33: SemanticRateLimiter
Q10: DriftDetector        Q22: SLAMonitor            Q34: ConfidentialityClassifier
Q11: CostGate             Q23: RedTeamRunner         Q35: DataFlowController
Q12: FeedbackCollector    Q24: Orchestrator
"""

from .loop_guard import LoopGuard, LoopViolation, CircuitBreakerOpen
from .policy_engine import PolicyEngine, Policy, PolicyViolation
from .versioning import PromptRegistry
from .tracing import Tracer
from .saga import Saga
from .autonomy import AutonomyGate, ApprovalRequest, ApprovalRequired, AutonomyViolation
from .quality import QualityTracker
from .security import SecurityGuard, CredentialInjection
from .determinism import DeterminismGuard
from .drift import DriftDetector
from .cost import CostGate, BudgetExceeded, BudgetSoftLimit, BudgetApprovalRequired
from .feedback import FeedbackCollector
from .compliance import ComplianceTracker
from .fairness import FairnessChecker
from .explainability import ExplainabilityEngine
from .dependency import DependencyManager, DependencyUnavailable
from .experiment import Experiment
from .tenant import TenantIsolator, TenantViolation
from .consent import ConsentManager, ConsentRequired
from .agent_auth import AgentAuthenticator, AgentNotRegistered
from .disaster_recovery import StateManager
from .sla import SLAMonitor
from .redteam import RedTeamRunner
from .orchestration import Orchestrator, OrchestrationError
from .swarm import ACPSwarm, SwarmBudgetExceeded, CrossAgentLoop
from .orchestrator_planner import PlannerAgent, OrchestratorAgent
from .content_scanner import ContentScanner, ContentViolation
from .policy_llm import PolicyLLM, PATTERN_LIBRARY
from .pii_scanner import PIIScanner, PIIScanResult, PIIViolation
from .data_residency import DataResidencyGuard, DataResidencyException
from .incident_manager import IncidentManager, Incident
from .hallucination_guard import HallucinationGuard, HallucinationViolation
from .injection_firewall import InjectionFirewall, InjectionBlocked
from .tool_permissions import ToolPermissionMatrix, ToolAccessDenied
from .memory_governance import MemoryGovernor, MemoryPIIBlocked
from .provenance import ProvenanceMarker, ProvenanceRecord
from .rate_limiter import SemanticRateLimiter, RateLimitResult
from .confidentiality import ConfidentialityClassifier, ConfidentialityViolation
from .data_flow import DataFlowController, DataFlowBlocked
from .mcp_trust import MCPServerTrust, MCPServerRecord, MCPServerBlocked, compute_manifest_sha256
from .infra_guard import InfrastructureGuard, InfraGuardException, InfraFinding
from ._meta import CONTROL_REGISTRY, ControlMeta, get_meta, canonical_q_number, all_q_numbers


# Attach each Q-entry's metadata as a class-level attribute on the
# corresponding control class. Runtime code (dashboard compliance reports,
# docs/controls matrix generator, control-name normaliser) can then
# introspect ``SomeControl._meta.q_number`` / ``rbi_recommendation`` /
# ``eu_ai_act_article`` etc. without re-importing this registry.
#
# Attaching programmatically rather than hand-editing 35 control files
# keeps the mapping in one place — reviewers audit the registry, not 35
# separate ``_meta = ControlMeta(...)`` class bodies that would drift.
_CONTROL_CLASSES: dict[str, type] = {
    "Q1":  LoopGuard,
    "Q2":  PolicyEngine,
    "Q3":  PromptRegistry,
    "Q4":  Tracer,
    "Q5":  Saga,
    "Q6":  AutonomyGate,
    "Q7":  QualityTracker,
    "Q8":  SecurityGuard,
    "Q9":  DeterminismGuard,
    "Q10": DriftDetector,
    "Q11": CostGate,
    "Q12": FeedbackCollector,
    "Q13": ComplianceTracker,
    "Q14": FairnessChecker,
    "Q15": ExplainabilityEngine,
    "Q16": DependencyManager,
    "Q17": Experiment,
    "Q18": TenantIsolator,
    "Q19": ConsentManager,
    "Q20": AgentAuthenticator,
    "Q21": StateManager,
    "Q22": SLAMonitor,
    "Q23": RedTeamRunner,
    "Q24": Orchestrator,
    "Q25": PIIScanner,
    "Q26": DataResidencyGuard,
    "Q27": IncidentManager,
    "Q28": HallucinationGuard,
    "Q29": InjectionFirewall,
    "Q30": ToolPermissionMatrix,
    "Q31": MemoryGovernor,
    "Q32": ProvenanceMarker,
    "Q33": SemanticRateLimiter,
    "Q34": ConfidentialityClassifier,
    "Q35": DataFlowController,
    "Q36": MCPServerTrust,
    "Q37": InfrastructureGuard,
}
for _q, _cls in _CONTROL_CLASSES.items():
    _meta = CONTROL_REGISTRY.get(_q)
    if _meta is not None:
        # Class-level attribute — visible on the class + every instance.
        # Using setattr avoids mutating __slots__ on classes that use them.
        setattr(_cls, "_meta", _meta)
del _q, _cls, _meta  # keep the module namespace tidy

__all__ = [
    "LoopGuard", "LoopViolation", "CircuitBreakerOpen",
    "PolicyEngine", "Policy", "PolicyViolation",
    "PromptRegistry", "Tracer", "Saga",
    "AutonomyGate", "ApprovalRequest", "ApprovalRequired", "AutonomyViolation",
    "QualityTracker", "SecurityGuard", "CredentialInjection",
    "DeterminismGuard", "DriftDetector",
    "CostGate", "BudgetExceeded", "BudgetSoftLimit", "BudgetApprovalRequired",
    "FeedbackCollector", "ComplianceTracker", "FairnessChecker",
    "ExplainabilityEngine", "DependencyManager", "DependencyUnavailable",
    "Experiment", "TenantIsolator", "TenantViolation",
    "ConsentManager", "ConsentRequired",
    "AgentAuthenticator", "AgentNotRegistered",
    "StateManager", "SLAMonitor", "RedTeamRunner",
    "Orchestrator", "OrchestrationError",
    "ACPSwarm", "SwarmBudgetExceeded", "CrossAgentLoop",
    "PlannerAgent", "OrchestratorAgent",
    "ContentScanner", "ContentViolation",
    "PolicyLLM", "PATTERN_LIBRARY",
    # Q25-Q27
    "PIIScanner", "PIIScanResult", "PIIViolation",
    "DataResidencyGuard", "DataResidencyException",
    "IncidentManager", "Incident",
    # Q28-Q35
    "HallucinationGuard", "HallucinationViolation",
    "InjectionFirewall", "InjectionBlocked",
    "ToolPermissionMatrix", "ToolAccessDenied",
    "MemoryGovernor", "MemoryPIIBlocked",
    "ProvenanceMarker", "ProvenanceRecord",
    "SemanticRateLimiter", "RateLimitResult",
    "ConfidentialityClassifier", "ConfidentialityViolation",
    "DataFlowController", "DataFlowBlocked",
    # Q36 — MCP Server Trust (v45)
    "MCPServerTrust", "MCPServerRecord", "MCPServerBlocked", "compute_manifest_sha256",
    "InfrastructureGuard", "InfraGuardException", "InfraFinding",
    # Control metadata (v23)
    "ControlMeta", "CONTROL_REGISTRY",
    "get_meta", "canonical_q_number", "all_q_numbers",
]
