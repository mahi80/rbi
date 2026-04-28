# Copilot Studio IaC Deployment Guide

Deploy ACP-managed Copilot Studio governance to a Power Platform
tenant using the auto-generated admin CLI. This guide is the
deploy-time companion to the runtime governance runbook
([`copilot-real-tenant-validation.md`](copilot-real-tenant-validation.md)).

---

## Why this is shaped differently from Bedrock and Databricks IaC

Power Platform doesn't have a canonical Infrastructure-as-Code story
like AWS CloudFormation/Terraform or Databricks Asset Bundles.
Microsoft's recommended deployment path for Copilot Studio governance
is admin REST APIs — call them in sequence with an admin-tier OAuth
token. So instead of CFN/CDK/Terraform variants, the ACP SDK emits a
self-contained Python CLI that the customer runs once. The CLI POSTs
the four governance configs (governance topic, escalation topic, DLP
policy, environment, approval flow) to the canonical Power Platform
admin endpoints in order.

The generated CLI has **zero acp-sdk dependency at runtime** — the
configs are baked in as Python literals. The customer can audit the
file before running it.

---

## What gets deployed

| Resource | Purpose |
|---|---|
| **Power Platform environment** (Sandbox or Production based on risk tier) | Isolated tenant environment for the bot |
| **DLP policy** (`ACP_<bu>_DLP`) | Connector blocking, audit retention, Sentinel integration |
| **Governance topic** (system topic) | Pre-check before any tool call: autonomy gate + loop detection |
| **Escalation topic** | Triggered on TIER_2 escalations; routes to Power Automate approval flow |
| **Power Automate approval flow** | Teams approval card for TIER_2 actions; logs to SharePoint audit table |

What's NOT deployed by this CLI:
- The Copilot Studio bot itself — create that via the Copilot Studio UI before running the CLI
- The runtime webhook receiver for telemetry — that's a separate FastAPI deploy
  (see [`copilot-real-tenant-validation.md`](copilot-real-tenant-validation.md))
- Microsoft 365 Copilot Enterprise admin scope (different product)

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| Power Platform tenant (Pro/Enterprise) | Host the environment + bot | $0 to deploy; Copilot Studio license per user |
| Power Platform admin role OR a service principal with `Microsoft.PowerApps.Administrator` | Run the CLI's admin API calls | $0 |
| OAuth bearer token OR Azure CLI logged in as admin | Auth | $0 |
| Python 3.10+ + `requests` | Run the generated CLI | $0 |
| acp-sdk (only on the engineer's machine that generates the CLI) | Generate the CLI | $0 |

---

## 1. Generate the CLI

On the engineer's machine (acp-sdk available):

```python
# generate_iac.py
from acp import (
    ACPGuard, ACPConfig, AutonomyConfig, AutonomyTier,
    SecurityConfig, DataClassification, ComplianceConfig,
    RiskRating, TenantConfig,
)
from acp.adapters.copilot_studio import CopilotStudioAdapter
from acp.iac.copilot import generate_admin_cli

guard = ACPGuard(ACPConfig(
    agent_name="support-copilot",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="customer-service"),
    security=SecurityConfig(data_classification=DataClassification.CONFIDENTIAL),
    compliance=ComplianceConfig(retention_days=90),
    risk_rating=RiskRating.HIGH,
))
adapter = CopilotStudioAdapter(guard)
cli = generate_admin_cli(adapter)

with open("acp_copilot_admin.py", "w") as f:
    f.write(cli)
```

Or use the demo script:

```bash
python scripts/copilot_iac_demo.py \
    --name support-copilot \
    --bu customer-service \
    --output-dir ./infrastructure
```

Output: a single `acp_copilot_admin.py` file (~370 lines) ready to ship.

---

## 2. Audit the CLI (recommended)

The generated CLI embeds five governance configs as Python literals.
Customers running this in regulated environments should audit the
file before execution:

```bash
python -c "import ast; ast.parse(open('acp_copilot_admin.py').read()); print('Syntactically valid')"

# Inspect the embedded configs
python -c "
import importlib.util, ast
spec = importlib.util.spec_from_file_location('acp_admin', 'acp_copilot_admin.py')
mod = importlib.util.module_from_spec(spec)
# Don't execute __main__; just import the constants
spec.loader.exec_module(mod)
print('Topic name:', mod.GOVERNANCE_TOPIC['topicName'])
print('DLP rules:', len(mod.DLP_POLICY['rules']))
print('Flow steps:', len(mod.APPROVAL_FLOW['steps']))
"
```

---

## 3. Authenticate

Two paths, pick whichever fits your CI/security model:

### Path A: Direct bearer token

```bash
# Acquire via az CLI:
az account get-access-token --resource https://api.bap.microsoft.com/ \
    --query accessToken -o tsv > token.txt

export POWER_PLATFORM_ADMIN_TOKEN="$(cat token.txt)"
```

### Path B: DefaultAzureCredential (managed identity / az login)

```bash
pip install azure-identity
az login    # or use a managed identity in CI
# The CLI auto-discovers the credential — no env var needed
```

---

## 4. Dry-run preview

Before making any real API calls, preview what the CLI will do:

```bash
python acp_copilot_admin.py --bot-id <your-bot-id> --dry-run
```

Expected output:
```
[DRY-RUN] Would POST the following:
  -> https://api.bap.microsoft.com/.../environments?api-version=2020-10-01: ENVIRONMENT_CONFIG (~300 bytes)
  -> https://api.bap.microsoft.com/.../policies?api-version=2018-01-01: DLP_POLICY (3 rules)
  -> topic import: GOVERNANCE_TOPIC + ESCALATION_TOPIC
  -> https://api.flow.microsoft.com/.../flows?api-version=2016-11-01: APPROVAL_FLOW (3 steps)
```

---

## 5. Deploy

```bash
# With a fresh environment (CLI provisions one):
python acp_copilot_admin.py --bot-id <bot-id>

# Or against an existing environment:
python acp_copilot_admin.py --bot-id <bot-id> --environment-id <env-id>
```

Expected output:
```
[ACP] Auth acquired (token len=2048); deploying...
[1/5] Provisioning environment 'ACP_customer-service'...
      OK -> environment_id=Default-...
[2/5] Applying DLP policy 'ACP_customer-service_DLP'...
      OK -> 3 rules active
[3/5] Importing governance topic 'ACP_Governance_Check'...
      OK -> 5 nodes
[4/5] Importing escalation topic 'ACP_Escalation'...
      OK -> 4 nodes
[5/5] Deploying approval flow 'ACP_Approval_Flow'...
      OK -> 3 flow steps

[ACP] All 5 steps complete. Verify in Power Platform admin center:
      https://admin.powerplatform.microsoft.com/environments/Default-...
```

---

## 6. Verify

Open Power Platform admin center:

```
https://admin.powerplatform.microsoft.com/environments/<env-id>
```

Confirm:
- ✅ Environment exists with name `ACP_<bu>` and correct type (Sandbox for HIGH/CRITICAL risk, Production for LOW)
- ✅ DLP policy `ACP_<bu>_DLP` listed under Policies
- ✅ Bot has `ACP_Governance_Check` system topic + `ACP_Escalation` topic
- ✅ Power Automate flow `ACP_Approval_Flow` is deployed and enabled

Do a smoke turn on the bot (3 turns) and check the dashboard at
`/agents/<agent>/monitor` — the governance topic should fire on
turn 1.

---

## Sovereign-cloud tenants

For Gov / China / Germany clouds, the admin API base URLs differ.
Pass overrides via the generator's `endpoints` arg:

```python
from acp.iac.copilot import generate_admin_cli

cli = generate_admin_cli(adapter, endpoints={
    "environment_create": "https://gov.api.bap.microsoft.us/.../environments?api-version=2020-10-01",
    "dlp_apply": "https://gov.api.bap.microsoft.us/.../policies?api-version=2018-01-01",
    # ...
})
```

Or override at runtime via the CLI's `--endpoint-*` flags. Microsoft
publishes the canonical region-specific URLs at
[Power Platform admin docs](https://learn.microsoft.com/power-platform/admin/).

---

## Troubleshooting

**"401 Unauthorized" on the first POST** → your admin token has
expired or doesn't have `Microsoft.PowerApps.Administrator` scope.
Re-acquire with `az account get-access-token --resource https://api.bap.microsoft.com/`.

**"403 Forbidden" on environment creation** → your service principal
doesn't have tenant-admin scope. Either elevate the service principal
or run as a Power Platform admin user.

**"DLP policy already exists"** → the API is idempotent on policy
name; an existing policy with the same name is updated, not replaced.
If you want fresh state, delete the policy in admin center first.

**"Topic import: 400 — invalid bot ID"** → use the bot's GUID (visible
in Copilot Studio URL: `https://copilotstudio.microsoft.com/.../<bot-guid>`),
not the display name.

**"Flow deploy: 502 Bad Gateway"** → Power Automate flow definitions
are validated server-side. Check the API response body — it usually
points at the bad step. Most common cause: `${ACP_ADMIN_EMAIL}`
placeholder still in the flow body. Set the actual approver email
before generating the CLI:

```python
# Before generating, override via guard.config
adapter.guard.config.tenant.approver_email = "ops@yourcompany.com"
```

---

## Out of scope

- **Microsoft 365 Copilot agents (M365 Copilot Enterprise)** — that's
  a separate product with its own admin API surface. The current ACP
  Copilot adapter targets Copilot Studio only.
- **Bot creation** — the CLI deploys *governance to* a bot you already
  created in Copilot Studio. Create the bot via the UI first.
- **Runtime telemetry webhook** — covered by PR #17's
  `instrument_webhook_handler` + the `copilot-real-tenant-validation.md`
  runbook.
- **Service principal certificate auth** — only `POWER_PLATFORM_ADMIN_TOKEN`
  + `DefaultAzureCredential` are wired. SP cert auth is an extension
  point if a customer asks.
