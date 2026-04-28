# Databricks IaC Deployment Guide

Deploy a fully-governed Databricks Mosaic AI agent in under 10 minutes
using either Asset Bundles or Terraform. This guide is the **fast
path** for a customer onboarding to ACP — for the runtime governance
runbook (35 predict calls + log_model interception) see
[`databricks-real-workspace-validation.md`](databricks-real-workspace-validation.md).

The ACP SDK exposes deployment configs as Python dicts. The
`acp.iac.databricks` module turns those dicts into ready-to-apply
IaC artifacts so you don't hand-translate them.

---

## What gets deployed

Both formats produce equivalent deployments:

- **Unity Catalog schemas**: `agent_tools`, `inference_logs`, `evaluation`
- **UC grants**: BU-scoped principals (agents / developers / auditors)
- **Mosaic AI Model Serving endpoint** with auto-capture inference tables
- **AI Gateway guardrails**: input/output safety, PII blocking, prompt-injection invalid-keyword filter
- **Rate limits**: 150 calls/minute by default
- **Tags**: `acp_bu`, `acp_tier` for billing / observability

What's NOT deployed by IaC (out of scope, deploy separately):
- The agent code itself (use `mlflow.pyfunc.log_model` — see the
  validation runbook)
- UC functions implementing tool logic (write SQL/Python UDFs in
  notebooks; the schemas + grants from IaC are the home for them)
- ACP dashboard heartbeat target (configure via `ACP_DASHBOARD_URL`
  env var on the serving endpoint, not via IaC)

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| Databricks Pro/Enterprise workspace | Run Mosaic AI agents + UC | Pay-as-you-go |
| Workspace token (PAT) or OAuth | Authenticate IaC tool | $0 |
| Foundation Model API access | LLM the agent calls | Per-token |
| `databricks` CLI ≥ 0.220 (Asset Bundles path) | `databricks bundle deploy` | $0 |
| `terraform` ≥ 1.5 (Terraform path) | `terraform apply` | $0 |
| Python ≥ 3.10 + acp-sdk | Generate the IaC artifacts | $0 |

---

## Path A: Asset Bundles (recommended for Databricks-only shops)

### 1. Generate `databricks.yml`

```python
# generate_iac.py
from acp import ACPGuard, ACPConfig, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.databricks import DatabricksAdapter
from acp.iac.databricks import generate_asset_bundle, to_yaml_string

guard = ACPGuard(ACPConfig(
    agent_name="procurement-agent",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="procurement"),
))
adapter = DatabricksAdapter(guard)

bundle = generate_asset_bundle(adapter, target="dev")
with open("databricks.yml", "w") as f:
    f.write(to_yaml_string(bundle))
```

Or use the demo script:

```bash
python scripts/databricks_iac_demo.py \
    --name procurement-agent \
    --bu procurement \
    --target dev \
    --output-dir ./infrastructure
```

### 2. Validate + deploy

```bash
cd infrastructure

# Set workspace credentials (or use a profile)
export DATABRICKS_HOST="https://<your-workspace>.cloud.databricks.com"
export DATABRICKS_TOKEN="<personal access token>"

databricks bundle validate                    # syntax + schema check
databricks bundle deploy --target dev         # apply for real
```

`databricks bundle deploy` is idempotent — re-running with no
changes is a no-op. To remove the deployment:

```bash
databricks bundle destroy --target dev
```

### 3. Verify

In the Databricks workspace UI:
- **Catalog Explorer** → `acp_procurement` catalog with 3 schemas
- **Model Serving** → endpoint `acp-procurement-procurement-agent` with AI Gateway guardrails enabled

---

## Path B: Terraform (recommended for cross-cloud shops)

### 1. Generate `acp.tf`

```python
# generate_iac.py (alternate)
from acp.iac.databricks import generate_terraform

# adapter as in Path A
hcl = generate_terraform(adapter, provider_version="~> 1.50")
with open("acp.tf", "w") as f:
    f.write(hcl)
```

Or the demo script (writes BOTH `databricks.yml` and `acp.tf`):

```bash
python scripts/databricks_iac_demo.py --output-dir ./infrastructure
```

### 2. Validate + apply

```bash
cd infrastructure

# Same env vars as Asset Bundles path
export DATABRICKS_HOST="https://<your-workspace>.cloud.databricks.com"
export DATABRICKS_TOKEN="<personal access token>"

terraform init                  # download provider
terraform plan                  # preview the diff
terraform apply                 # apply for real
```

To remove:

```bash
terraform destroy
```

### 3. Verify

Same UI checks as Path A — both formats produce equivalent
deployments. The Asset Bundle path leaves a `bundle.uuid` file in
the workspace that ties the resources together for re-deploy /
destroy; Terraform manages the same lifecycle via its state file
(local by default, configurable to S3 / Azure Blob / Terraform
Cloud).

---

## Common customisations

### Override the bundle name

```python
bundle = generate_asset_bundle(adapter, bundle_name="my_team_acp_bundle")
```

Useful when integrating into an existing Asset Bundle that has its
own naming convention (e.g. one per team).

### Pin a specific Terraform provider version

```python
hcl = generate_terraform(adapter, provider_version="~> 1.45")
```

Pin if your workspace depends on a specific provider behaviour and
you don't want surprise upgrades.

### Override the service principal owner

The generated config defaults `owner = var.service_principal` — set
the actual SP at apply time:

```bash
# Asset Bundles
databricks bundle deploy --target dev --var service_principal=my-sp@example.com

# Terraform
terraform apply -var="service_principal=my-sp@example.com"
```

---

## Hybrid customers (using both Asset Bundles + Terraform)

Some shops use Terraform for cross-cloud infra and Asset Bundles for
Databricks-specific things. Both formats can coexist as long as
they don't manage the same resource — pick one to own each
resource. Common split:

- **Terraform owns**: catalog (`databricks_catalog`), workspace-level
  IAM, network policy
- **Asset Bundles own**: schemas, model serving endpoint, jobs

Generate just the schemas + endpoint into Asset Bundles, write the
catalog by hand in Terraform. The ACP-generated bundle lets you
trim the resources sections that Terraform owns.

---

## Troubleshooting

**"`databricks bundle validate` fails with 'unknown field'"** → the
Asset Bundle schema evolves; if you're on `databricks` CLI < 0.220,
upgrade. The generator targets the schema as of `databricks-cli`
v0.220+ (early 2026).

**"`terraform plan` shows 'Provider produced inconsistent result'"**
→ provider version mismatch between your local cache and the state
file. Run `terraform init -upgrade` to align.

**"Schema created but no inference table"** → the auto-capture
inference table is created lazily on first endpoint invocation, not
at deploy time. Send one predict call to the endpoint and re-check.

**"AI Gateway guardrails not blocking PII"** → confirm your
workspace has Mosaic AI Gateway enabled (Pro/Enterprise feature).
Without it, the `ai_gateway` block deploys but the guardrails are
inert. Check `Workspace Admin Settings -> AI/ML -> AI Gateway`.

---

## What this guide doesn't cover

- **CloudFormation / CDK** — those are AWS-shaped formats; they
  don't apply to Databricks. The Bedrock IaC generator (PR #22)
  ships those for AWS resources.
- **Power Platform IaC** — Copilot Studio doesn't have a canonical
  IaC story; see the Copilot admin-API CLI (PR #23).
- **Multi-workspace deployments** — generate one `databricks.yml`
  per workspace and deploy each separately. Asset Bundles support
  this via target overrides; Terraform via workspace argument.
- **Real LLM smoke testing** — see
  [`databricks-real-workspace-validation.md`](databricks-real-workspace-validation.md)
  for the runtime validation runbook.
