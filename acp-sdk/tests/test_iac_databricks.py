"""Tests for the Databricks IaC generator (v0.6.0).

The two generators (``generate_asset_bundle`` and
``generate_terraform``) consume the same DatabricksAdapter and
produce equivalent deployments in different IaC formats. These
tests lock the contract between the adapter's JSON config dicts and
each generator's output.

Test strategy:
  * Asset Bundle output is dict — assert structural shape
    (top-level keys, resource shape, value propagation from adapter
    config).
  * Terraform output is HCL string — assert specific tokens are
    present (resource declarations, variable interpolations, list
    syntax). We don't full-parse HCL, just spot-check the seams.
  * Round-trip Asset Bundle through ``json.loads(to_yaml_string(d))``
    to lock the JSON-is-valid-YAML contract.
"""
from __future__ import annotations

import json

import pytest

from acp import (
    ACPConfig,
    ACPGuard,
    AutonomyConfig,
    AutonomyTier,
    CostConfig,
    DataClassification,
    LoopGuardConfig,
    SecurityConfig,
    TenantConfig,
)
from acp.adapters.databricks import DatabricksAdapter
from acp.iac.databricks import (
    generate_asset_bundle,
    generate_terraform,
    to_yaml_string,
)


def _make(**overrides):
    defaults = dict(
        agent_name="procurement-agent",
        autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
        loop_guard=LoopGuardConfig(max_iterations=15),
        cost=CostConfig(budget_per_task_usd=2.0),
        tenant=TenantConfig(business_unit="procurement"),
        security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
    )
    defaults.update(overrides)
    guard = ACPGuard(ACPConfig(**defaults))
    return DatabricksAdapter(guard)


# ── 1. Asset Bundle structural shape ──────────────────────────────────


def test_asset_bundle_has_required_top_level_keys():
    """Databricks Asset Bundle schema requires bundle / variables /
    resources / targets at the top level. Without these the bundle
    is rejected by ``databricks bundle validate``."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    for key in ("bundle", "variables", "resources", "targets"):
        assert key in bundle, f"missing top-level key {key!r}"


def test_asset_bundle_uses_safe_resource_name():
    """Bundle name must be safe for filesystem / CLI use (no dashes
    or spaces). The adapter's agent_name 'procurement-agent' has a
    dash — _safe_resource_name should normalise it to underscore."""
    adapter = _make(agent_name="procurement-agent")
    bundle = generate_asset_bundle(adapter)
    assert bundle["bundle"]["name"] == "acp_procurement_procurement_agent"
    assert "-" not in bundle["bundle"]["name"]


def test_asset_bundle_propagates_uc_schemas():
    """Each schema from the adapter's UC config becomes a
    resources.schemas entry. Without this, ``databricks bundle deploy``
    creates no schemas and the agent's UC functions have nowhere to
    live."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    schemas = bundle["resources"]["schemas"]
    # The adapter ships 3 schemas: agent_tools, inference_logs, evaluation
    assert "agent_tools" in schemas
    assert "inference_logs" in schemas
    assert "evaluation" in schemas
    for schema_def in schemas.values():
        assert "catalog_name" in schema_def
        assert "name" in schema_def
        assert schema_def["owner"] == "${var.service_principal}"


def test_asset_bundle_includes_serving_endpoint():
    """The model serving endpoint is the runtime surface; the bundle
    must carry it OR ``databricks bundle deploy`` produces an
    incomplete deployment. Verify the endpoint name + AI Gateway
    guardrails round-trip from the adapter config."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    endpoints = bundle["resources"]["model_serving_endpoints"]
    assert len(endpoints) == 1
    endpoint = next(iter(endpoints.values()))
    assert "config" in endpoint
    assert "served_entities" in endpoint["config"]
    # AI Gateway guardrails should propagate
    assert "ai_gateway" in endpoint
    assert endpoint["ai_gateway"]["guardrails"]["input"]["safety"] is True


def test_asset_bundle_target_mode_dev_vs_prod():
    """``targets.<name>.mode`` must be 'development' for non-prod and
    'production' for prod — Asset Bundle CLI uses this to decide
    whether to create a dev-prefixed deployment."""
    adapter = _make()
    bundle_dev = generate_asset_bundle(adapter, target="dev")
    assert bundle_dev["targets"]["dev"]["mode"] == "development"

    bundle_prod = generate_asset_bundle(adapter, target="prod")
    assert bundle_prod["targets"]["prod"]["mode"] == "production"


def test_asset_bundle_yaml_string_is_json_compatible():
    """``to_yaml_string`` returns valid YAML by leveraging
    JSON-is-valid-YAML. Round-tripping through ``json.loads`` must
    return the same structure — locks the contract that we never
    accidentally use YAML-only constructs (anchors, tags, multi-doc)."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    s = to_yaml_string(bundle)
    parsed = json.loads(s)
    assert parsed == bundle


def test_asset_bundle_custom_bundle_name():
    """Operators can override the auto-derived bundle name. Useful
    when integrating into an existing Asset Bundle that has its own
    naming convention."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter, bundle_name="my_custom_bundle")
    assert bundle["bundle"]["name"] == "my_custom_bundle"


# ── 2. Terraform HCL output ───────────────────────────────────────────


def test_terraform_declares_databricks_provider():
    """The terraform block must declare the ``databricks/databricks``
    provider — without this, ``terraform init`` fails with 'no
    suitable provider'."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'source  = "databricks/databricks"' in tf
    assert "required_providers" in tf
    assert 'version = "~> 1.50"' in tf


def test_terraform_emits_one_resource_per_schema():
    """Every UC schema in the adapter config becomes a
    ``databricks_schema`` resource. Spot-check the resource
    declarations are present + use the variable interpolation."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'resource "databricks_schema" "agent_tools"' in tf
    assert 'resource "databricks_schema" "inference_logs"' in tf
    assert 'resource "databricks_schema" "evaluation"' in tf
    assert "owner        = var.service_principal" in tf


def test_terraform_emits_grants():
    """UC grants from the adapter become ``databricks_grant`` resources.
    Each grant has principal + privileges as an HCL list."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'resource "databricks_grant" "grant_0"' in tf
    # Privileges should render as HCL list of double-quoted strings
    assert '"USE_CATALOG"' in tf
    assert '"EXECUTE"' in tf


def test_terraform_emits_model_serving_with_ai_gateway():
    """The model_serving resource must include the AI Gateway block
    so input/output guardrails fire at the endpoint. Without this,
    the endpoint deploys but with no PII protection."""
    adapter = _make()
    tf = generate_terraform(adapter)
    assert 'resource "databricks_model_serving"' in tf
    assert "served_entities" in tf
    assert "ai_gateway" in tf
    assert "guardrails" in tf
    assert "input {" in tf  # nested block syntax
    assert 'pii { behavior = "BLOCK" }' in tf


def test_terraform_provider_version_overridable():
    """Operators can pin a different provider version (e.g. ~> 1.45
    for compatibility with existing state). The override must
    propagate to the ``required_providers`` block."""
    adapter = _make()
    tf = generate_terraform(adapter, provider_version="~> 1.45")
    assert 'version = "~> 1.45"' in tf
    assert 'version = "~> 1.50"' not in tf


# ── 3. Cross-cutting — both formats produce equivalent intent ─────────


def test_both_formats_use_same_catalog_and_endpoint_name():
    """The bundle and the Terraform must target the same catalog +
    endpoint name. If they diverge, a customer using both
    accidentally creates two distinct deployments."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    tf = generate_terraform(adapter)

    endpoint_name = next(iter(bundle["resources"]["model_serving_endpoints"].values()))["name"]
    assert endpoint_name in tf

    catalog = next(iter(bundle["resources"]["schemas"].values()))["catalog_name"]
    assert f'"{catalog}"' in tf


def test_both_formats_include_all_three_acp_schemas():
    """Sanity: 3 schemas in adapter config → 3 in bundle, 3 in Terraform.
    Catches the regression where one format drops a schema silently."""
    adapter = _make()
    bundle = generate_asset_bundle(adapter)
    tf = generate_terraform(adapter)

    assert len(bundle["resources"]["schemas"]) == 3
    # Three databricks_schema resource declarations in HCL
    assert tf.count('resource "databricks_schema"') == 3
