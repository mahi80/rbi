"""Infrastructure-as-Code generators for ACP-governed agents.

The ACP adapters expose configuration as Python dicts via methods like
``DatabricksAdapter.get_serving_endpoint_config()`` and
``BedrockAgentCoreAdapter.get_iam_policy()``. This sub-package
translates those dicts into ready-to-apply IaC artifacts so a
customer can stand up a governed deployment with one command instead
of hand-translating each JSON block into YAML/HCL.

Per-framework modules:
  - ``acp.iac.databricks``  → Asset Bundles (``databricks.yml``) +
                               Terraform Databricks Provider HCL

Future modules (planned):
  - ``acp.iac.bedrock``     → CloudFormation YAML + CDK Python +
                               Terraform AWS Provider HCL
  - ``acp.iac.copilot``     → Power Platform admin-API CLI
                               (no canonical IaC format)

Usage::

    from acp import ACPGuard, ACPConfig
    from acp.adapters.databricks import DatabricksAdapter
    from acp.iac.databricks import generate_asset_bundle, generate_terraform

    guard = ACPGuard(ACPConfig(agent_name="procurement", ...))
    adapter = DatabricksAdapter(guard)

    bundle = generate_asset_bundle(adapter)
    terraform = generate_terraform(adapter)

The library API returns dicts/strings directly. A CLI wrapper
(``acp-sdk iac generate ...``) is a separate follow-up — for v1
the dashboard onboarding wizard and customer scripts will consume
the library API.
"""

from .databricks import (
    generate_asset_bundle,
    generate_terraform,
    to_yaml_string,
)

__all__ = [
    "generate_asset_bundle",
    "generate_terraform",
    "to_yaml_string",
]
