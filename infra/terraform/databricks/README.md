# ACP on Databricks

Deploys ACP governance controls into a Databricks workspace: Unity Catalog for BU isolation, secret scopes, governed cluster policies, MLflow experiments, and job templates.

**This is an add-on** — requires a running ACP Gateway (deployed via AWS or Azure Terraform).

## Prerequisites

- Databricks workspace with admin access
- Databricks personal access token
- ACP Gateway URL (from AWS/Azure deployment)
- ACP License Key

## Deploy

```bash
terraform init
terraform apply \
  -var="databricks_host=https://your-workspace.cloud.databricks.com" \
  -var="databricks_token=dapi..." \
  -var="acp_gateway_url=https://gateway.acpgovernance.com" \
  -var="acp_license_key=your-license-key" \
  -var="acp_database_url=postgresql://..."
```

## What Gets Created

| Resource | Purpose |
|----------|---------|
| Unity Catalog (per BU) | Data isolation: `acp_treasury`, `acp_manufacturing`, `acp_abcl` |
| Schemas | `agent_tools` + `inference_logs` per catalog |
| Secret Scope | `acp-governance` with license key, DB URL, gateway URL |
| Cluster Policy | `acp-governed-cluster` enforcing init scripts + auto-termination |
| Init Script | Installs `acp-sdk` + `mlflow` on cluster startup |
| Dev Cluster | Pre-configured with ACP governance (optional) |
| MLflow Experiments | Per-BU experiment tracking at `/acp-agents/{bu}` |
| Job Templates | Per-BU agent jobs with ACP SDK as dependency |

## Customizing Business Units

```hcl
# terraform.tfvars
business_units = ["finance", "operations", "hr", "legal"]
```

This creates separate catalogs, experiments, and jobs for each BU.

## Using in Notebooks

After deployment, agents in Databricks notebooks get governance automatically:

```python
%pip install acp-sdk

from acp import govern

# govern() reads ACP config from Databricks secrets automatically
agent = govern(my_agent, "procurement-agent", bu="treasury", budget=5.0)
```

## Teardown

```bash
terraform destroy \
  -var="databricks_host=https://..." \
  -var="databricks_token=dapi..."
```
