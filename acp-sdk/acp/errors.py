"""ACP Error Codes — Structured error codes for every governance violation.

Every ACP error has a unique code for tracing and support:

  ACP-1xx: Governance control violations (Q1-Q36)
  ACP-2xx: Security violations
  ACP-3xx: Operations/reliability issues
  ACP-4xx: Evolution engine errors
  ACP-5xx: System/internal errors

Usage:
    from acp.errors import ACPError

    raise ACPViolation("Q1_LOOP", "Iteration limit exceeded",
                       code=ACPError.LOOP_LIMIT)
    # Output: [ACP-101] [Q1_LOOP] CRITICAL: Iteration limit exceeded
"""


class ACPError:
    """Structured error codes for every ACP error type."""

    # ── Governance (1xx) — Control violations ──
    LOOP_LIMIT = "ACP-101"           # Q1: iteration/token limit exceeded
    POLICY_VIOLATION = "ACP-102"     # Q2: business rule violated
    VERSION_ERROR = "ACP-103"        # Q3: version/rollback error
    TRACE_ERROR = "ACP-104"          # Q4: tracing/span error
    SAGA_FAILURE = "ACP-105"         # Q5: saga step failed
    AUTONOMY_DENIED = "ACP-106"     # Q6: tier insufficient for action
    QUALITY_THRESHOLD = "ACP-107"   # Q7: quality metric breached
    DETERMINISM_ERROR = "ACP-108"   # Q9: schema validation failed
    DRIFT_DETECTED = "ACP-109"      # Q10: accuracy/override drift
    BUDGET_EXCEEDED = "ACP-110"     # Q11: cost budget exhausted
    BUDGET_SOFT_LIMIT = "ACP-110a"  # Q11: soft limit reached (warning)
    BUDGET_APPROVAL_NEEDED = "ACP-110b"  # Q11: approval required (paused)
    BUDGET_HARD_BLOCK = "ACP-110c"  # Q11: hard block (immediate stop)
    FEEDBACK_ERROR = "ACP-111"      # Q12: feedback capture failed
    COMPLIANCE_GAP = "ACP-112"      # Q13: compliance requirement unmet
    BIAS_DETECTED = "ACP-113"       # Q14: fairness threshold breached
    CONSENT_REQUIRED = "ACP-114"    # Q19: missing user consent
    ORCHESTRATION_ERROR = "ACP-115" # Q24: deadlock or dependency failure

    # ── Security (2xx) ──
    CREDENTIAL_INJECTION = "ACP-201"  # Q8: credentials detected in text
    DATA_ACCESS_DENIED = "ACP-202"    # Q8: cross-BU data access blocked
    INTEGRITY_FAILED = "ACP-203"      # SDK files tampered
    LICENSE_INVALID = "ACP-204"       # Invalid license key
    LICENSE_EXPIRED = "ACP-205"       # License expired
    AGENT_AUTH_FAILED = "ACP-206"     # Q20: agent identity verification failed
    REDTEAM_VULNERABILITY = "ACP-207" # Q23: vulnerability found

    # ── Operations (3xx) ──
    CIRCUIT_BREAKER_OPEN = "ACP-301"  # Q16: dependency circuit breaker
    DEPENDENCY_UNAVAILABLE = "ACP-302" # Q16: dependency down, no fallback
    SLA_VIOLATION = "ACP-303"         # Q22: latency/availability breach
    SWARM_BUDGET = "ACP-304"          # Swarm global budget exhausted
    SWARM_CONCURRENCY = "ACP-305"     # Swarm concurrency limit
    SWARM_RATE_LIMIT = "ACP-306"      # Swarm rate limit exceeded
    CROSS_AGENT_LOOP = "ACP-307"      # Swarm circular dependency
    TENANT_DENIED = "ACP-308"         # Q18: cross-tenant access
    TENANT_QUOTA = "ACP-309"          # Q18: tenant resource quota

    # ── Evolution (4xx) ──
    SAFETY_BOUNDARY = "ACP-401"       # Evolution safety constraint violated
    EVOLUTION_FAILED = "ACP-402"      # Genetic algorithm failure
    REWARD_MODEL_ERROR = "ACP-403"    # RLHF reward model error
    DSPY_CONSTRAINT = "ACP-404"       # DSPy ACP constraint violation

    # ── System (5xx) ──
    INTERNAL_ERROR = "ACP-500"        # Unexpected internal error
    CONFIG_ERROR = "ACP-501"          # Invalid configuration
    CACHE_ERROR = "ACP-502"           # Cache read/write failure
    IMPORT_ERROR = "ACP-503"          # Missing dependency
    TIMEOUT = "ACP-504"               # Operation timeout
    WEBHOOK_ERROR = "ACP-505"         # Webhook delivery failed

    @classmethod
    def get_description(cls, code: str) -> str:
        """Get human-readable description for an error code."""
        descriptions = {
            "ACP-101": "Loop/iteration limit exceeded (Q1)",
            "ACP-102": "Business rule/policy violation (Q2)",
            "ACP-106": "Autonomy tier insufficient for this action (Q6)",
            "ACP-110": "Cost budget exhausted (Q11)",
            "ACP-110a": "Budget soft limit reached — warning only (Q11)",
            "ACP-110b": "Budget approval required — agent paused (Q11)",
            "ACP-110c": "Budget hard block — immediate stop (Q11)",
            "ACP-201": "Credentials detected in prompt/args (Q8)",
            "ACP-202": "Cross-business-unit data access denied (Q8)",
            "ACP-203": "SDK integrity check failed — files may be tampered",
            "ACP-204": "License key is invalid or not recognized",
            "ACP-205": "License has expired — contact vendor for renewal",
            "ACP-301": "Dependency circuit breaker is open (Q16)",
            "ACP-304": "Swarm global budget exhausted",
            "ACP-307": "Cross-agent circular dependency detected",
            "ACP-308": "Cross-tenant data access denied (Q18)",
            "ACP-401": "Evolution safety boundary violated",
            "ACP-500": "Unexpected internal error",
            "ACP-502": "Cache read/write failure",
        }
        return descriptions.get(code, f"ACP error: {code}")


class ACPLicenseLimitError(Exception):
    """Raised when registering a new agent would exceed the licensed cap.

    Community tier (no ACP_LICENSE_KEY, no ACP_DASHBOARD_URL) permits 5
    distinct agent names per machine, tracked in ~/.acp/agents.json. Set
    ACP_LICENSE_KEY to an enterprise license to raise the cap.
    """
    pass
