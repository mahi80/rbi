"""Tests for all framework adapters — AgentCore, Copilot Studio, Azure AI Foundry."""

import pytest

from acp import (
    ACPConfig, ACPGuard, ACPViolation, AutonomyConfig, AutonomyTier,
    CostConfig, LoopGuardConfig, TenantConfig, SecurityConfig,
    DataClassification, ComplianceConfig, RiskRating,
)
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter
from acp.adapters.copilot_studio import CopilotStudioAdapter
from acp.adapters.azure_ai import AzureAIFoundryAdapter, AzureAIAdapter


# ── AWS Bedrock AgentCore ──


class TestBedrockAgentCore:
    def _make(self, **overrides):
        # Defaults dict so callers can override any config sub-block
        # via kwargs without colliding with the explicit arg.
        defaults = dict(
            agent_name="procurement-agent",
            agent_version="1.0.0",
            loop_guard=LoopGuardConfig(max_iterations=15),
            cost=CostConfig(budget_per_task_usd=1.0),
            autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
            tenant=TenantConfig(business_unit="treasury"),
        )
        defaults.update(overrides)
        guard = ACPGuard(ACPConfig(**defaults))
        return BedrockAgentCoreAdapter(guard)

    def test_runtime_config(self):
        adapter = self._make()
        cfg = adapter.get_runtime_config()
        assert cfg["session"]["isolation"] == "microvm"
        assert cfg["governance"]["max_iterations"] == 15
        assert cfg["governance"]["autonomy_tier"] == "TIER_2"
        assert cfg["governance"]["require_human_approval"] is True
        assert cfg["governance"]["business_unit"] == "treasury"
        assert "treasury" in cfg["memory"]["strategies"][0]["summaryMemoryStrategy"]["namespaceTemplates"][0]

    def test_gateway_interceptor_policy(self):
        adapter = self._make()
        policy = adapter.get_gateway_interceptor_policy()
        assert policy["agent_name"] == "procurement-agent"
        assert policy["business_unit"] == "treasury"
        assert len(policy["rules"]) >= 4
        rule_names = [r["name"] for r in policy["rules"]]
        assert "loop_guard" in rule_names
        assert "autonomy_gate" in rule_names
        assert "cost_gate" in rule_names or "cost_gate_3tier" in rule_names
        assert "tenant_isolation" in rule_names

    def test_iam_policy(self):
        adapter = self._make()
        policy = adapter.get_iam_policy()
        assert policy["Version"] == "2012-10-17"
        statements = policy["Statement"]
        assert len(statements) == 4
        # Secrets scoped to BU
        secrets_stmt = [s for s in statements if s["Sid"] == "SecretsAccess"][0]
        assert "treasury" in secrets_stmt["Resource"]

    def test_a2a_config(self):
        adapter = self._make()
        a2a = adapter.get_a2a_config()
        assert a2a["protocol"] == "a2a"
        assert a2a["port"] == 9000
        assert a2a["agent_card"]["name"] == "procurement-agent"
        assert a2a["agent_card"]["metadata"]["acp_controls"] == 24

    def test_guarded_tool(self):
        adapter = self._make()

        @adapter.guarded_tool
        def sap_read_data(query: str = "") -> dict:
            return {"data": [1, 2, 3]}

        result = sap_read_data(query="test")
        assert result["data"] == [1, 2, 3]
        assert adapter.guard.state.tool_call_count == 1

    def test_guarded_tool_violation(self):
        config = ACPConfig(loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=5))
        guard = ACPGuard(config)
        adapter = BedrockAgentCoreAdapter(guard)

        @adapter.guarded_tool
        def tool(x: int = 0) -> int:
            return x

        tool(x=1)  # iteration 1 (== max)
        with pytest.raises(ACPViolation):
            tool(x=2)  # iteration 2 > 1

    def test_cloudwatch_metrics(self):
        adapter = self._make()
        adapter.guard.pre_tool_call("tool", args={})
        adapter.guard.post_tool_call("tool", tokens_used=500, cost_usd=0.01, success=True)

        metrics = adapter.get_cloudwatch_metrics()
        assert len(metrics) == 4
        assert metrics[0]["MetricName"] == "ACPIterationCount"
        assert metrics[0]["Value"] == 1
        assert metrics[0]["Dimensions"][1]["Value"] == "treasury"

    # ── coverage uplift (v0.4.3) — flagged in code-review issue 3 ──

    def test_runtime_config_tier3_no_human_approval(self):
        """TIER_3 (autonomous) skips the human-approval gate that
        TIER_2 enforces. Locks the contract that the runtime config
        flips ``require_human_approval`` per tier — without this,
        an autonomous agent gets stuck waiting on approvals."""
        adapter = self._make(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
        cfg = adapter.get_runtime_config()
        assert cfg["governance"]["autonomy_tier"] == "TIER_3"
        assert cfg["governance"]["require_human_approval"] is False

    def test_runtime_config_session_lifetime_caps_at_8h(self):
        """``max_lifetime_hours`` is ``min(8, max_iterations // 2)``.
        With max_iterations=20 the half is 10 — must cap at 8 (the
        AgentCore platform's hard ceiling). Catches an off-by-one
        if the cap is ever loosened to ``min(9, ...)`` accidentally."""
        adapter = self._make(loop_guard=LoopGuardConfig(max_iterations=20))
        cfg = adapter.get_runtime_config()
        assert cfg["session"]["max_lifetime_hours"] == 8

    def test_runtime_config_session_lifetime_below_cap(self):
        """When max_iterations//2 < 8, lifetime tracks max_iterations//2.
        At max_iterations=10, lifetime should be 5 hours (10 // 2)."""
        adapter = self._make(loop_guard=LoopGuardConfig(max_iterations=10))
        cfg = adapter.get_runtime_config()
        assert cfg["session"]["max_lifetime_hours"] == 5

    def test_iam_policy_secrets_scoped_to_business_unit(self):
        """Secrets-Manager IAM stmt must include the BU name in the
        resource ARN so an agent in BU A cannot read BU B's secrets
        even if it shares the IAM role. Already partially asserted
        in test_iam_policy; this adds the negative-side coverage."""
        adapter = self._make(tenant=TenantConfig(business_unit="lending"))
        policy = adapter.get_iam_policy()
        secrets_stmt = [s for s in policy["Statement"] if s["Sid"] == "SecretsAccess"][0]
        assert "lending" in secrets_stmt["Resource"]
        # Defensive: previous BU shouldn't leak into the resource
        assert "treasury" not in secrets_stmt["Resource"]

    def test_guarded_tool_failure_propagates_and_audits(self):
        """When a wrapped tool raises, the exception must surface AND
        post_tool_call(success=False) must fire so the audit trail
        records the failure. Pre-this-test the failure path wasn't
        exercised — happy + Q1 violation only."""
        adapter = self._make()

        @adapter.guarded_tool
        def flaky_tool(query: str = "") -> dict:
            raise RuntimeError("Bedrock endpoint timeout")

        with pytest.raises(RuntimeError, match="Bedrock endpoint timeout"):
            flaky_tool(query="test")
        assert adapter.guard.state.failure_count == 1


# ── Microsoft Copilot Studio ──


class TestCopilotStudio:
    def _make(self, **overrides):
        defaults = dict(
            agent_name="support-copilot",
            autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
            tenant=TenantConfig(business_unit="manufacturing"),
            security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
            compliance=ComplianceConfig(retention_days=90),
            risk_rating=RiskRating.HIGH,
        )
        defaults.update(overrides)
        guard = ACPGuard(ACPConfig(**defaults))
        return CopilotStudioAdapter(guard)

    def test_governance_topic(self):
        adapter = self._make()
        topic = adapter.generate_governance_topic()
        assert topic["topicName"] == "ACP_Governance_Check"
        assert topic["isSystemTopic"] is True
        assert len(topic["nodes"]) >= 4
        node_types = [n["type"] for n in topic["nodes"]]
        assert "Condition" in node_types
        assert "TransferToAgent" in node_types

    def test_escalation_topic(self):
        adapter = self._make()
        topic = adapter.generate_escalation_topic()
        assert topic["topicName"] == "ACP_Escalation"
        assert any(n.get("actionType") == "power_automate" for n in topic["nodes"])

    def test_dlp_policy(self):
        adapter = self._make()
        dlp = adapter.get_dlp_policy()
        assert "manufacturing" in dlp["policyName"]
        assert dlp["auditSettings"]["retentionDays"] == 90
        assert dlp["auditSettings"]["sentinelIntegration"] is True

    def test_approval_flow(self):
        adapter = self._make()
        flow = adapter.get_approval_flow_definition()
        assert flow["flowName"] == "ACP_Approval_Flow"
        assert len(flow["steps"]) >= 3
        assert any(s["type"] == "Teams_Approval" for s in flow["steps"])

    def test_environment_config(self):
        adapter = self._make()
        env = adapter.get_environment_config()
        assert env["environmentName"] == "ACP_manufacturing"
        assert env["type"] == "Sandbox"  # HIGH risk = Sandbox
        assert env["settings"]["enableAuditLogs"] is True

    # ── coverage uplift (v0.4.3) — flagged in code-review issue 3 ──

    def test_environment_config_low_risk_is_production(self):
        """LOW risk → environment type ``Production`` (vs ``Sandbox``
        for HIGH/CRITICAL). The risk-rating branch wasn't exercised
        before — only HIGH was tested via the default ``_make``."""
        adapter = self._make(risk_rating=RiskRating.LOW)
        env = adapter.get_environment_config()
        assert env["type"] == "Production"

    def test_environment_config_critical_risk_is_sandbox(self):
        """CRITICAL risk → Sandbox. Mirror of the LOW test on the
        upper bound — locks the risk-tier branch in adapter
        line 234 (`type` decision)."""
        adapter = self._make(risk_rating=RiskRating.CRITICAL)
        env = adapter.get_environment_config()
        assert env["type"] == "Sandbox"

    def test_tier_groups_map_to_aad_groups(self):
        """The internal `_get_tier_groups` helper maps each
        AutonomyTier to its AAD security-group set. Operator-visible
        because it ends up in the governance topic's condition
        expression. Tests all three tiers + the unknown-tier
        defensive fallback."""
        # TIER_1: read-only + operators only (no managers, no admins)
        adapter1 = self._make(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_1))
        groups1 = adapter1._get_tier_groups(AutonomyTier.TIER_1)
        assert "Copilot_ReadOnly" in groups1
        assert "Copilot_Operators" in groups1
        assert "Copilot_Admins" not in groups1

        # TIER_3: admins + CDO (no read-only, no operators)
        groups3 = adapter1._get_tier_groups(AutonomyTier.TIER_3)
        assert "Copilot_Admins" in groups3
        assert "Copilot_CDO" in groups3

        # Unknown tier (passing a string, not a tier enum) — fallback
        # to the safest group set (read-only).
        unknown = adapter1._get_tier_groups("NOT_A_TIER")  # type: ignore[arg-type]
        assert "Copilot_ReadOnly" in unknown

    def test_governance_topic_propagates_max_iterations(self):
        """The Copilot Studio governance topic embeds ``max_iterations``
        from the guard's loop_guard config into its condition
        expression. Catches drift if the field name in adapter
        line 75 ever diverges from the LoopGuardConfig schema."""
        adapter = self._make(loop_guard=LoopGuardConfig(max_iterations=42))
        topic = adapter.generate_governance_topic()
        # The condition string is "conversation.iteration_count < {N}"
        iter_node = next(n for n in topic["nodes"] if n.get("name") == "CheckIterationLimit")
        assert "42" in iter_node["condition"]

    def test_dlp_policy_restricted_classification_blocks_sql_server(self):
        """DLP rule list includes ``sql_server`` as blocked when data
        classification is RESTRICTED — the highest-sensitivity tier
        — and *not* otherwise. Adapter line 158 has the conditional;
        it wasn't exercised pre-this-test."""
        adapter = self._make(
            security=SecurityConfig(data_classification=DataClassification.RESTRICTED),
        )
        dlp = adapter.get_dlp_policy()
        block_rule = next(r for r in dlp["rules"] if r["name"] == "BlockSensitiveConnectors")
        assert "sql_server" in block_rule["blockedConnectors"]

    def test_dlp_policy_confidential_does_not_block_sql_server(self):
        """The default ``_make`` uses CONFIDENTIAL — assert the
        sql_server entry is None (filtered out). Together with the
        RESTRICTED test above, locks both branches of the
        connector list."""
        adapter = self._make()  # CONFIDENTIAL by default
        dlp = adapter.get_dlp_policy()
        block_rule = next(r for r in dlp["rules"] if r["name"] == "BlockSensitiveConnectors")
        # The list contains None where sql_server would have been;
        # the runtime DLP policy filters Nones out, but the test
        # asserts the SOURCE state.
        assert "sql_server" not in [c for c in block_rule["blockedConnectors"] if c]


# ── Azure AI Foundry ──


class TestAzureAIFoundry:
    def _make(self, **kwargs):
        config = ACPConfig(
            agent_name="analytics-agent",
            agent_version="2.1.0",
            autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
            tenant=TenantConfig(business_unit="treasury"),
            compliance=ComplianceConfig(frameworks=["EU_AI_ACT", "GDPR"]),
            **kwargs,
        )
        guard = ACPGuard(config)
        return AzureAIFoundryAdapter(guard)

    def test_agent_config(self):
        adapter = self._make()
        cfg = adapter.get_agent_config()
        assert cfg["name"] == "analytics-agent"
        assert cfg["metadata"]["acp_version"] == "2.1.0"
        assert cfg["metadata"]["acp_bu"] == "treasury"
        assert cfg["metadata"]["acp_tier"] == "TIER_2"

    def test_thread_config(self):
        adapter = self._make()
        cfg = adapter.get_thread_config()
        assert cfg["max_turns"] == 15
        assert cfg["approval_required"] is True
        assert cfg["approval_channel"] == "teams"

    def test_thread_config_tier3_no_approval(self):
        config = ACPConfig(autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_3))
        guard = ACPGuard(config)
        adapter = AzureAIFoundryAdapter(guard)
        cfg = adapter.get_thread_config()
        assert "approval_required" not in cfg

    def test_tool_config_write_action(self):
        adapter = self._make()
        cfg = adapter.get_tool_config("sap_write_po")
        assert cfg["metadata"]["acp_approval_required"] is True

    def test_tool_config_read_action(self):
        adapter = self._make()
        cfg = adapter.get_tool_config("sap_read_data")
        assert cfg["metadata"]["acp_approval_required"] is False

    def test_versioning_config(self):
        adapter = self._make()
        cfg = adapter.get_versioning_config()
        assert cfg["agent_reference"] == "analytics-agent:2.1.0"
        assert cfg["deployment_strategy"] == "blue_green"
        assert cfg["rollback_enabled"] is True

    def test_purview_config(self):
        adapter = self._make()
        cfg = adapter.get_purview_config()
        assert cfg["classification"]["business_unit"] == "treasury"
        assert cfg["audit"]["log_all_agent_actions"] is True
        assert "EU_AI_ACT" in cfg["compliance_frameworks"]

    def test_project_config(self):
        adapter = self._make()
        cfg = adapter.get_project_config()
        assert cfg["project_name"] == "acp-treasury"
        assert cfg["networking"]["private_endpoint"] is True

    def test_evaluation_config(self):
        adapter = self._make()
        cfg = adapter.get_evaluation_config()
        assert cfg["continuous_evaluation"] is True
        metric_names = [m["name"] for m in cfg["metrics"]]
        assert "groundedness" in metric_names
        assert "acp_business_impact" in metric_names

    def test_guarded_function(self):
        adapter = self._make()

        @adapter.guarded_function
        def read_data(query: str = "") -> dict:
            return {"rows": 10}

        result = read_data(query="test")
        assert result["rows"] == 10

    def test_backward_compat_alias(self):
        """AzureAIAdapter should still work as an alias."""
        config = ACPConfig()
        guard = ACPGuard(config)
        adapter = AzureAIAdapter(guard)
        assert isinstance(adapter, AzureAIFoundryAdapter)

    def test_agent_config_routes_to_foundry_claude_when_env_set(self, monkeypatch):
        """AZURE_AI_FOUNDRY_ENDPOINT + a Claude deployment name should
        flip the provider/model/endpoint, so consumers route through the
        azure-ai-inference SDK instead of Azure OpenAI."""
        monkeypatch.setenv("AZURE_AI_FOUNDRY_ENDPOINT", "https://my-foundry.services.ai.azure.com")
        monkeypatch.setenv("AZURE_AI_FOUNDRY_DEPLOYMENT", "claude-opus-4-6")
        monkeypatch.delenv("AZURE_OPENAI_DEPLOYMENT", raising=False)

        adapter = self._make()
        cfg = adapter.get_agent_config()

        assert cfg["provider"] == "azure-ai-foundry"
        assert cfg["model"] == "claude-opus-4-6"
        assert cfg["endpoint"] == "https://my-foundry.services.ai.azure.com"
        # Existing keys still present — additive change, no regression
        assert cfg["name"] == "analytics-agent"
        assert cfg["metadata"]["acp_bu"] == "treasury"

    def test_agent_config_falls_back_to_azure_openai_without_foundry_env(self, monkeypatch):
        """No Foundry env -> existing Azure OpenAI default (gpt-4o)."""
        monkeypatch.delenv("AZURE_AI_FOUNDRY_ENDPOINT", raising=False)
        monkeypatch.delenv("AZURE_AI_FOUNDRY_DEPLOYMENT", raising=False)
        monkeypatch.delenv("AZURE_OPENAI_DEPLOYMENT", raising=False)

        adapter = self._make()
        cfg = adapter.get_agent_config()

        assert cfg["provider"] == "azure-openai"
        assert cfg["model"] == "gpt-4o"

    def test_agent_config_foundry_env_but_openai_deployment_falls_back(self, monkeypatch):
        """Foundry endpoint set but deployment name is not Claude -> fall back to OpenAI path.

        This prevents accidentally routing gpt-4o traffic through the Claude path.
        """
        monkeypatch.setenv("AZURE_AI_FOUNDRY_ENDPOINT", "https://my-foundry.services.ai.azure.com")
        monkeypatch.setenv("AZURE_AI_FOUNDRY_DEPLOYMENT", "gpt-4o-mini")
        monkeypatch.delenv("AZURE_OPENAI_DEPLOYMENT", raising=False)

        adapter = self._make()
        cfg = adapter.get_agent_config()

        assert cfg["provider"] == "azure-openai"
        assert cfg["model"] == "gpt-4o"

    def test_is_claude_deployment_helper(self):
        """Claude detection is case-insensitive and substring-based."""
        assert AzureAIFoundryAdapter._is_claude_deployment("claude-opus-4-6") is True
        assert AzureAIFoundryAdapter._is_claude_deployment("Claude-Sonnet-4-6") is True
        assert AzureAIFoundryAdapter._is_claude_deployment("my-claude-haiku-test") is True
        assert AzureAIFoundryAdapter._is_claude_deployment("gpt-4o") is False
        assert AzureAIFoundryAdapter._is_claude_deployment("") is False


# ── v59.6 — cross-adapter contract ──────────────────────────────────────


class TestAdapterCrossFrameworkContract:
    """Locks invariants that must hold across all framework adapters
    so a future adapter (or refactor) doesn't accidentally break the
    integration surface that consumer code depends on.
    """

    def _make_guard(self):
        config = ACPConfig(
            agent_name="cross-adapter-agent",
            agent_version="3.0.0",
            loop_guard=LoopGuardConfig(max_iterations=10),
            cost=CostConfig(budget_per_task_usd=1.0),
            autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
            tenant=TenantConfig(business_unit="treasury"),
        )
        return ACPGuard(config)

    def test_every_adapter_carries_business_unit_through_to_config(self):
        """Every adapter's primary config-emit method must surface the
        BU tag somewhere — that's the linking key between an agent's
        runtime and the dashboard's per-BU policy machinery.
        """
        guard = self._make_guard()
        adapters = [
            ("bedrock", BedrockAgentCoreAdapter(guard).get_runtime_config()),
            ("copilot", CopilotStudioAdapter(guard).get_environment_config()),
            ("azure", AzureAIFoundryAdapter(guard).get_purview_config()),
        ]
        for name, cfg in adapters:
            # Walk the dict looking for "treasury" anywhere — adapters
            # express BU under different keys (governance.business_unit,
            # environmentName, classification.business_unit, etc.).
            serialised = repr(cfg)
            assert "treasury" in serialised, \
                f"{name} adapter did not surface business_unit=treasury"

    def test_every_adapter_propagates_acp_violation_from_guarded_callable(self):
        """A guarded tool/function exceeding loop_guard.max_iterations
        must raise ACPViolation regardless of which adapter wrapped
        it — that's the universal failure-mode contract.
        """
        from acp.adapters.databricks import DatabricksAdapter

        config = ACPConfig(
            agent_name="violation-test",
            loop_guard=LoopGuardConfig(max_iterations=1, deadman_switch_steps=5),
            tenant=TenantConfig(business_unit="ops"),
        )

        # Bedrock — guarded_tool decorator
        bedrock = BedrockAgentCoreAdapter(ACPGuard(config))

        @bedrock.guarded_tool
        def bedrock_tool(x: int = 0) -> int:
            return x
        bedrock_tool(x=1)
        with pytest.raises(ACPViolation):
            bedrock_tool(x=2)

        # Azure — guarded_function decorator
        azure = AzureAIFoundryAdapter(ACPGuard(config))

        @azure.guarded_function
        def azure_func(x: int = 0) -> int:
            return x
        azure_func(x=1)
        with pytest.raises(ACPViolation):
            azure_func(x=2)

        # Databricks — uses a different guarded entrypoint; assert the
        # underlying guard surfaces the violation via direct call too.
        dbx = DatabricksAdapter(ACPGuard(config))
        dbx.guard.pre_tool_call("dbx_tool", args={})
        with pytest.raises(ACPViolation):
            dbx.guard.pre_tool_call("dbx_tool", args={})

    def test_every_adapter_emits_distinct_provider_config(self):
        """Each adapter's primary config-emit method must produce a
        non-empty dict so consumer code can serialise it and pass it
        to the cloud SDK without further transformation."""
        guard = self._make_guard()
        configs = [
            BedrockAgentCoreAdapter(guard).get_runtime_config(),
            CopilotStudioAdapter(guard).get_environment_config(),
            AzureAIFoundryAdapter(guard).get_agent_config(),
        ]
        for cfg in configs:
            assert isinstance(cfg, dict) and cfg, \
                f"adapter emitted empty config: {cfg!r}"
