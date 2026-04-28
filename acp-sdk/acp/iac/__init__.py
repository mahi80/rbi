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
                               (PR #21, v0.6.0)
  - ``acp.iac.bedrock``     → CloudFormation YAML/JSON +
                               AWS CDK Python source +
                               Terraform AWS Provider HCL
                               (PR #22, v0.7.0)
  - ``acp.iac.copilot``     → Power Platform admin-API CLI
                               (PR #23, v0.7.1) — Power Platform has
                               no canonical IaC story, so the
                               "generator" emits a self-contained
                               Python CLI that calls admin REST
                               APIs in sequence.

Usage::

    from acp import ACPGuard, ACPConfig
    from acp.adapters.databricks import DatabricksAdapter
    from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter
    from acp.iac.databricks import generate_asset_bundle
    from acp.iac.bedrock import (
        generate_cloudformation,
        generate_cdk_python,
    )

    guard = ACPGuard(ACPConfig(agent_name="procurement", ...))

    # Databricks deployment
    db_bundle = generate_asset_bundle(DatabricksAdapter(guard))

    # Bedrock deployment
    cfn = generate_cloudformation(BedrockAgentCoreAdapter(guard))
    cdk_src = generate_cdk_python(BedrockAgentCoreAdapter(guard))

The library API returns dicts/strings directly. A CLI wrapper
(``acp-sdk iac generate ...``) is a separate follow-up.
"""

from .databricks import (
    generate_asset_bundle,
    generate_terraform as generate_databricks_terraform,
    to_yaml_string,
)
from .bedrock import (
    generate_cloudformation,
    generate_cdk_python,
    generate_terraform as generate_bedrock_terraform,
)
from .copilot import generate_admin_cli

__all__ = [
    # Databricks
    "generate_asset_bundle",
    "generate_databricks_terraform",
    "to_yaml_string",
    # Bedrock
    "generate_cloudformation",
    "generate_cdk_python",
    "generate_bedrock_terraform",
    # Copilot Studio
    "generate_admin_cli",
]
