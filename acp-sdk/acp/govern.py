"""ACP Govern — The simplest possible way to add governance to any AI agent.

ONE LINE integration:
    from acp import govern
    agent = govern(agent)                          # Defaults from env vars
    agent = govern(agent, "my-agent")              # With name
    agent = govern(agent, "my-agent", budget=1.0)  # With budget

Or as a DECORATOR (zero-change to existing code):
    from acp import governed

    @governed("my-agent", budget=1.0)
    def run_agent():
        ...

Or ZERO CODE via environment:
    ACP_ENABLED=true
    ACP_AGENT_NAME=my-agent
    ACP_BU=treasury
    ACP_BUDGET=1.0
    ACP_DASHBOARD_URL=https://your-acp-instance.example.com   # YOUR install — on-prem, AKS, ACA, App Runner, Cloud Run

    # Then in code:
    from acp import govern
    agent = govern(agent)   # All config from env vars

Works with: LangGraph, CrewAI, OpenAI Agents SDK, Azure AI Agent SDK,
AWS Bedrock AgentCore, LangGraph Supervisor, and any Python agent.
"""

from __future__ import annotations

import functools
import logging
import os
from typing import Any, Callable

logger = logging.getLogger("acp.govern")


def govern(
    agent: Any,
    name: str | None = None,
    bu: str | None = None,
    process_name: str | None = None,
    process_type: str | None = None,
    budget: float | None = None,
    max_iterations: int | None = None,
    tier: str | None = None,
    framework: str | None = None,
    agent_code: str | None = None,
    license_key: str | None = None,
    dashboard_url: str | None = None,
    governance_config: dict | None = None,
    swarm: Any | None = None,
    **kwargs: Any,
) -> Any:
    """Govern any AI agent with ACP in 1 line.

    All parameters are optional — reads from environment variables if not provided.

    Args:
        agent: Your agent (LangGraph graph, CrewAI agent/crew, any Python object)
        name: Agent name (default: ACP_AGENT_NAME env or "acp-agent")
        bu: Business unit (default: ACP_BU env or "default")
        process_name: Process name e.g. "investment-advisory" (default: ACP_PROCESS_NAME env)
        process_type: Process type e.g. "customer-facing" (default: ACP_PROCESS_TYPE env)
        budget: Cost budget in USD per task (default: ACP_BUDGET env or 1.0)
        max_iterations: Max iterations (default: ACP_MAX_ITERATIONS env or 15)
        tier: Autonomy tier "TIER_1"|"TIER_2"|"TIER_3" (default: ACP_TIER env or "TIER_2")
        framework: Force framework detection (default: auto-detect)
        license_key: License key (default: ACP_LICENSE_KEY env)
        dashboard_url: Dashboard URL (default: ACP_DASHBOARD_URL env)
        governance_config: Full 35-control config dict from dashboard preset (overrides individual params)

    Returns:
        The same agent, now governed by ACP.

    Examples:
        # Minimal (all config from env vars):
        agent = govern(agent)

        # With full governance config (from dashboard preset):
        agent = govern(agent, "advisor", governance_config={
            "loop_guard": {"max_iterations": 20, "token_budget": 100000},
            "cost": {"budget_per_task_usd": 2.0, "budget_mode": "hard_limit"},
            "autonomy": {"default_tier": "TIER_2"},
            "redteam": {"enable_pre_deploy": True, "cvss_block_threshold": 5.0},
        })
    """
    from .config import ACPConfig, LoopGuardConfig, CostConfig, AutonomyConfig, TenantConfig, RateLimiterConfig
    from .guard import ACPGuard
    from .auto_wrap import acp_protect

    # Validate input
    if agent is None:
        raise ValueError("govern() received None — pass an agent object (LangGraph graph, CrewAI crew, etc.)")

    # Resolve config: args > env vars > defaults (use `is not None` to support 0/0.0 values)
    _agent_code = (agent_code or os.environ.get("ACP_AGENT_CODE", "")).strip().upper() or None
    _name = name if name is not None else os.environ.get("ACP_AGENT_NAME", "acp-agent")
    _bu = bu if bu is not None else os.environ.get("ACP_BU", "default")
    _process_name = process_name if process_name is not None else os.environ.get("ACP_PROCESS_NAME", "")
    _process_type = process_type if process_type is not None else os.environ.get("ACP_PROCESS_TYPE", "")
    _budget = budget if budget is not None else float(os.environ.get("ACP_BUDGET", "1.0"))
    _max_iter = max_iterations if max_iterations is not None else int(os.environ.get("ACP_MAX_ITERATIONS", "15"))
    _tier_str = tier if tier is not None else os.environ.get("ACP_TIER", "TIER_2")
    _license = license_key if license_key is not None else os.environ.get("ACP_LICENSE_KEY", "")
    _dashboard = dashboard_url if dashboard_url is not None else os.environ.get("ACP_DASHBOARD_URL", "")

    # Set process metadata in env for reporter to pick up
    if _process_name:
        os.environ.setdefault("ACP_PROCESS_NAME", _process_name)
    if _process_type:
        os.environ.setdefault("ACP_PROCESS_TYPE", _process_type)

    # Set dashboard URL in env so auto_wrap._auto_start_reporter() picks it up
    if _dashboard and not os.environ.get("ACP_DASHBOARD_URL"):
        os.environ["ACP_DASHBOARD_URL"] = _dashboard

    # Map tier string to enum
    from .config import AutonomyTier
    tier_map = {"TIER_1": AutonomyTier.TIER_1, "TIER_2": AutonomyTier.TIER_2, "TIER_3": AutonomyTier.TIER_3}
    _tier = tier_map.get(_tier_str.upper(), AutonomyTier.TIER_2)

    # Apply governance_config overrides from dashboard presets
    _gc = governance_config or {}
    if _gc:
        _gc_lg = _gc.get("loop_guard", {})
        _gc_cost = _gc.get("cost", {})
        _gc_aut = _gc.get("autonomy", {})
        if _gc_lg.get("max_iterations"):
            _max_iter = _gc_lg["max_iterations"]
        if _gc_lg.get("token_budget"):
            os.environ["ACP_TOKEN_BUDGET"] = str(_gc_lg["token_budget"])
        if _gc_cost.get("budget_per_task_usd"):
            _budget = _gc_cost["budget_per_task_usd"]
        if _gc_cost.get("soft_limit_pct"):
            os.environ["ACP_SOFT_LIMIT"] = str(_gc_cost["soft_limit_pct"])
        if _gc_cost.get("budget_mode"):
            os.environ["ACP_BUDGET_MODE"] = _gc_cost["budget_mode"]
        if _gc_aut.get("default_tier"):
            _tier = tier_map.get(_gc_aut["default_tier"].upper(), _tier)

    # Create config — enable all 36 active controls by default for
    # enterprise governance. v59.6 wired the previously registry-only
    # Q20/Q25/Q26/Q27/Q36 into ACPGuard via _AgentAuthControl,
    # _PIIScannerControl, _DataResidencyControl, _IncidentManagerControl,
    # and _MCPServerTrustControl. They gate on per-config `enabled` flags
    # so existing agents keep their pre-v59.6 footprint until operators
    # explicitly opt in.
    from .config import (
        PolicyEngineConfig, VersioningConfig, TracingConfig, SagaConfig,
        DeterminismConfig, FeedbackConfig, FairnessConfig, ExplainabilityConfig,
        ExperimentConfig, ConsentConfig, AgentAuthConfig, DisasterRecoveryConfig,
        RedTeamConfig, OrchestrationConfig, ToolPermissionConfig,
        PIIScannerConfig, DataResidencyConfig, IncidentManagerConfig,
        MCPServerTrustConfig,
    )

    _enable_all = os.environ.get("ACP_ENABLE_ALL_CONTROLS", "true").lower() == "true"

    # User-selected disabled controls (from dashboard checkbox or env var)
    _disabled_raw = (governance_config or {}).get("disabled_controls", [])
    if not _disabled_raw:
        _disabled_env = os.environ.get("ACP_DISABLED_CONTROLS", "")
        _disabled_raw = [q.strip() for q in _disabled_env.split(",") if q.strip()] if _disabled_env else []

    # Q30 Tool Permissions — honour dashboard config when present, fall back
    # to the ACP_TOOL_ALLOWLIST env var, and finally to _enable_all defaults.
    _tp = (governance_config or {}).get("tool_permissions", {}) or {}
    # v0.8.3 — Q33 rate limiter is configurable. Default 100 calls / 60 s was
    # hard-wired; a SOC or batch agent legitimately makes thousands of
    # governed calls a minute (the AEGIS swarm: ~9 per alert) and was
    # being blocked by its own governance. governance_config.rate_limiter
    # {global_limit, window_seconds, burst_threshold} or ACP_RATE_LIMIT /
    # ACP_RATE_WINDOW_SEC.
    _rl = (governance_config or {}).get("rate_limiter", {}) or {}
    _rl_limit = int(_rl.get("global_limit") or os.environ.get("ACP_RATE_LIMIT", "100"))
    _rl_window = int(_rl.get("window_seconds") or os.environ.get("ACP_RATE_WINDOW_SEC", "60"))
    _rl_burst = float(_rl.get("burst_threshold") or os.environ.get("ACP_RATE_BURST", "3.0"))
    _tp_allowlist = _tp.get("allowlist")
    if not _tp_allowlist:
        _allow_env = os.environ.get("ACP_TOOL_ALLOWLIST", "")
        _tp_allowlist = [t.strip() for t in _allow_env.split(",") if t.strip()] if _allow_env else None
    # v0.8.2 — Q30 is closed (default-deny) when the operator supplied an
    # allowlist, or asked for it explicitly (config key / ACP_TOOL_DEFAULT_DENY).
    # Until 0.8.1 `default_deny=_enable_all` closed the matrix with an EMPTY
    # allowlist, so every tool call under govern() defaults was denied
    # (ACP-730 DEFAULT_DENY) — no agent could run with the 1-line integration.
    if "default_deny" in _tp:
        _tp_default_deny = bool(_tp["default_deny"])
    elif os.environ.get("ACP_TOOL_DEFAULT_DENY", "").strip():
        _tp_default_deny = os.environ["ACP_TOOL_DEFAULT_DENY"].strip().lower() in ("1", "true", "yes", "on")
    else:
        _tp_default_deny = bool(_tp_allowlist)
    _tp_denylist = _tp.get("denylist") or []
    _tp_auto_esc = _tp.get("auto_escalate_destructive", True)

    config = ACPConfig(
        disabled_controls=_disabled_raw,
        agent_name=_name,
        license_key=_license,
        loop_guard=LoopGuardConfig(
            max_iterations=_max_iter,
            token_budget=int(os.environ.get("ACP_TOKEN_BUDGET", "50000")),
        ),
        cost=CostConfig(
            budget_per_task_usd=_budget,
            soft_limit_pct=float(os.environ.get("ACP_SOFT_LIMIT", "0.80")),
            approval_trigger_pct=float(os.environ.get("ACP_APPROVAL_TRIGGER", "1.00")),
            hard_block_pct=float(os.environ.get("ACP_HARD_BLOCK", "2.00")),
            budget_mode=os.environ.get("ACP_BUDGET_MODE", "approval_required"),
        ),
        autonomy=AutonomyConfig(default_tier=_tier),
        tenant=TenantConfig(business_unit=_bu),
        # Enable all 36 active controls for full enterprise governance
        policy_engine=PolicyEngineConfig(enforce_strict=_enable_all),
        versioning=VersioningConfig(enable_shadow_deploy=False, prompt_registry_path="acp_prompts" if _enable_all else ""),
        tracing=TracingConfig(enable_langfuse=_enable_all, enable_otel=_enable_all),
        saga=SagaConfig(enable_compensating_txns=_enable_all),
        determinism=DeterminismConfig(enforce_json_schema=_enable_all),
        feedback=FeedbackConfig(enable_feedback_capture=_enable_all),
        fairness=FairnessConfig(protected_attributes=["plant", "region", "department"] if _enable_all else []),
        explainability=ExplainabilityConfig(enable_cot_logging=_enable_all),
        experiment=ExperimentConfig(enable_experiments=_enable_all),
        consent=ConsentConfig(require_consent=_enable_all),
        agent_auth=AgentAuthConfig(enable_agent_identity=_enable_all, enable_intent_signing=_enable_all),
        disaster_recovery=DisasterRecoveryConfig(enable_checkpoints=_enable_all),
        redteam=RedTeamConfig(enable_pre_deploy=_enable_all),
        orchestration=OrchestrationConfig(enable_deadlock_detection=_enable_all),
        # Q30: per-agent tool allowlist. Dashboard-sourced values win over
        # env var (ACP_TOOL_ALLOWLIST) which wins over the local enable-all
        # default — so operators can relax default_deny for specific agents
        # from the wizard without redeploying code.
        rate_limiter=RateLimiterConfig(global_limit=max(1, _rl_limit), window_seconds=max(1, _rl_window),
                                       burst_threshold=max(0.1, _rl_burst)),
        tool_permissions=ToolPermissionConfig(
            default_deny=_tp_default_deny,
            auto_escalate_destructive=_tp_auto_esc,
            allowlist=_tp_allowlist,
            denylist=_tp_denylist,
        ),
        # v59.6 — enable Q20/Q25/Q26/Q27/Q36 wrappers under enable_all.
        # Q20 already enabled via agent_auth above; the rest pick safe
        # defaults: PII scan in redact mode (non-blocking), residency
        # opt-out by default (set agent_region via env when needed),
        # incident manager active so PII/Fairness/Residency violations
        # auto-page, MCP trust in TOFU mode (records first-connect
        # fingerprints, blocks on drift).
        pii_scanner=PIIScannerConfig(
            enabled=_enable_all,
            mode=os.environ.get("ACP_PII_MODE", "redact"),
        ),
        data_residency=DataResidencyConfig(
            enabled=bool(os.environ.get("ACP_AGENT_REGION")),
            agent_region=os.environ.get("ACP_AGENT_REGION", "GLOBAL"),
            strict=os.environ.get("ACP_DATA_RESIDENCY_STRICT", "true").lower() == "true",
        ),
        incident_manager=IncidentManagerConfig(
            enabled=_enable_all,
        ),
        mcp_server_trust=MCPServerTrustConfig(
            enabled=_enable_all,
            mode=os.environ.get("ACP_MCP_TRUST_MODE", "tofu"),
        ),
    )

    # Create guard — either standalone or swarm-connected
    if swarm is not None:
        guard = swarm.register_agent(
            _name, per_agent_budget=_budget, per_agent_iterations=_max_iter,
            config_overrides={"disabled_controls": _disabled_raw} if _disabled_raw else None,
        )
        logger.info(f"[ACP] Agent '{_name}' registered with swarm '{swarm.name}'")
    else:
        guard = ACPGuard(config)
    guard._agent_code = _agent_code

    # Always create license client — FREE tier (max_agents=5) if no key.
    # Required so the per-machine agent cap is enforced for Community tier.
    lc = None
    try:
        from .licensing import LicenseClient
        lc = LicenseClient(
            license_key=_license,
            server_url=os.environ.get("ACP_LICENSE_SERVER", "https://license.acpgovernance.com"),
        )
        guard._license_client = lc
        guard._license_validated = lc.is_valid()
        if _license and lc.is_valid():
            logger.info(f"[ACP] License valid: {lc.tier} | {lc.max_agents} agents")
    except Exception as e:
        logger.debug(f"[ACP] License check skipped: {e}")
        lc = None

    # Enforce per-machine agent cap (FREE=5, PRO=50, ENTERPRISE=server-controlled).
    # ACPLicenseLimitError propagates so the operator sees the cap; filesystem-level
    # errors (read-only HOME, etc.) are swallowed so they don't break governed startup.
    if lc is not None and lc.is_valid():
        from .errors import ACPLicenseLimitError
        try:
            from .agent_registry import register_agent
            # v59.6 — pass dashboard_url so register_agent() can ask the
            # server whether the org-wide cap has room. Falls back to
            # local enforcement when the dashboard is unreachable.
            register_agent(
                _name,
                max_agents=lc.max_agents,
                dashboard_url=_dashboard or None,
            )
        except ACPLicenseLimitError:
            raise
        except Exception as e:
            logger.debug(f"[ACP] Agent registry skipped (non-fatal): {e}")

    # Auto-instrument provider SDKs (OpenAI, Anthropic, Bedrock, Databricks,
    # MCP, A2A, OpenAI Agents, MLflow/Mosaic) so every LLM call + tool call
    # emits telemetry to the dashboard regardless of which framework the
    # agent uses. Idempotent — each patcher checks if it's already applied.
    # Disable with ACP_DISABLE_AUTO_INSTRUMENT=1 or per-provider env flags.
    try:
        from acp.observability.providers.auto_instrument import instrument as _acp_instrument
        _instrument_results = _acp_instrument(guard=guard)
        _patched = [k for k, v in _instrument_results.items() if v]
        if _patched:
            logger.info(
                f"[ACP] Provider instrumentation active: {', '.join(_patched)}",
                extra={"event": "auto_instrument", "acp_patched_providers": _patched},
            )
    except Exception as _e:
        logger.debug(f"[ACP] auto_instrument failed (non-fatal): {_e}")

    # Auto-wrap the agent
    protected = acp_protect(agent, guard, framework=framework)
    _attach_guard(protected, guard)
    if protected is not agent:
        _attach_guard(agent, guard)

    _proc_info = f" | Process: {_process_name}" if _process_name else ""
    _type_info = f" ({_process_type})" if _process_type else ""
    logger.info(
        f"[ACP] Governed: {_name} | BU: {_bu}{_proc_info}{_type_info} | "
        f"Budget: ${_budget} | Tier: {_tier_str} | Max: {_max_iter} iterations",
        extra={
            "event": "governance_started",
            "acp_agent": _name, "acp_agent_code": _agent_code, "acp_bu": _bu,
            "acp_budget": _budget, "acp_tier": _tier_str, "acp_max_iterations": _max_iter,
            "acp_process_name": _process_name, "acp_framework": framework or "auto-detect",
            "acp_disabled_controls": _disabled_raw,
            "acp_tool_default_deny": _tp_default_deny,
            "acp_tool_allowlist_size": len(_tp_allowlist or []),
            "acp_config_source": "arg" if governance_config else "env+defaults",
        },
    )

    return protected


def governed(
    name: str | None = None,
    bu: str | None = None,
    budget: float | None = None,
    max_iterations: int | None = None,
    tier: str | None = None,
    **kwargs: Any,
) -> Callable:
    """Decorator to govern an agent-building function.

    Use when your agent is built inside a function:

        @governed("procurement-bot", bu="treasury", budget=2.0)
        def build_agent():
            graph = StateGraph(...)
            ...
            return graph.compile()

        agent = build_agent()  # Returns governed agent

    Or on the run function:

        @governed("procurement-bot")
        def run():
            # Your existing agent code
            crew = Crew(agents=[...], tasks=[...])
            result = crew.kickoff()
            return result

        run()  # All tools governed automatically
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args: Any, **kw: Any) -> Any:
            result = func(*args, **kw)
            # If the function returns an agent-like object, govern it
            if result is not None and not isinstance(result, (str, int, float, bool, list, dict)):
                return govern(result, name=name, bu=bu, budget=budget,
                             max_iterations=max_iterations, tier=tier, **kwargs)
            return result
        return wrapper
    return decorator


# ── Guard handle ──

_GUARD_ATTR = "_acp_guard"


def _attach_guard(agent: Any, guard: Any) -> None:
    """Best-effort: remember the guard on the governed object (0.8.2+).

    Frameworks whose objects forbid new attributes (slots, frozen pydantic
    models, C extensions) simply don't get the handle; govern() never fails
    over it.
    """
    try:
        object.__setattr__(agent, _GUARD_ATTR, guard)
    except Exception:  # noqa: BLE001 — attribute support is optional
        try:
            setattr(agent, _GUARD_ATTR, guard)
        except Exception:  # noqa: BLE001
            logger.debug("[ACP] could not attach guard handle to %r", type(agent).__name__)


def get_guard(agent: Any) -> Any | None:
    """Return the ACPGuard that govern() attached to ``agent``, or None.

    For a custom (non-framework) agent, govern() wraps nothing automatically;
    use this to call ``guard.pre_tool_call()`` / ``guard.post_tool_call()``
    around your own tool and sub-agent invocations::

        orch = govern(orch, name="soc", framework="generic")
        guard = get_guard(orch)
        guard.pre_tool_call("specialist.auth.investigate", {"alert_id": aid})
        ...
        guard.post_tool_call("specialist.auth.investigate", success=True)
    """
    return getattr(agent, _GUARD_ATTR, None)


# ── Convenience aliases ──

def protect(agent: Any, **kwargs: Any) -> Any:
    """Alias for govern(). Use whichever reads better in your code."""
    return govern(agent, **kwargs)
