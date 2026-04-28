# Bedrock AgentCore IaC Deployment Guide

Deploy the IAM + SNS + CloudWatch infrastructure for an ACP-governed
Bedrock AgentCore agent in under 10 minutes using **CloudFormation**,
**AWS CDK Python**, or **Terraform**. This guide is the deploy-time
companion to the runtime governance runbook
([`bedrock-real-cloud-validation.md`](bedrock-real-cloud-validation.md)).

The ACP SDK exposes deployment configs as Python dicts via
`BedrockAgentCoreAdapter`. The `acp.iac.bedrock` module turns those
dicts into ready-to-apply IaC artifacts so customers don't
hand-translate JSON into YAML/HCL/CDK.

---

## What gets deployed

All three formats produce equivalent deployments:

| Resource | Purpose |
|---|---|
| **IAM Role** + 4-statement inline policy | The role AgentCore Runtime assumes; permissions for `bedrock:InvokeModel`, `bedrock-agentcore:InvokeRuntime`, BU-scoped Secrets Manager access, CloudWatch + X-Ray observability |
| **SNS Topic** + 2 subscriptions | Channel for ACP alerts (email for critical/block, lambda for slack-notifier with warning/critical/block filter) |
| **CloudWatch Alarms** (3) | One per metric-bearing alert_trigger: `budget_soft_limit` (80%), `budget_approval_needed` (100%), `budget_hard_block` (200%). Each alarm fires the SNS topic on threshold breach. |

What's NOT deployed by this IaC (deploy separately):
- The agent code itself — package + push to ECR, then `agentcore launch`
- The Gateway interceptor Lambda function code — IAM allows it, but the actual function lives in your repo
- The `acp-google` ACP dashboard container — Azure-side infrastructure outside the AWS scope

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| AWS account with Bedrock + AgentCore access | Create resources | $0 to deploy; Bedrock invocation pay-per-token |
| AWS CLI ≥ 2.x configured (CFN/CLI path) | `aws cloudformation deploy` | $0 |
| AWS CDK CLI + Python project (CDK path) | `cdk deploy` | $0 |
| Terraform ≥ 1.5 + AWS provider (Terraform path) | `terraform apply` | $0 |
| Python ≥ 3.10 + acp-sdk | Generate the IaC artifacts | $0 |

---

## Path A: CloudFormation (recommended for AWS-native shops)

### 1. Generate `acp.cfn.json`

```python
# generate_iac.py
from acp import ACPGuard, ACPConfig, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter
from acp.iac.bedrock import generate_cloudformation
import json

guard = ACPGuard(ACPConfig(
    agent_name="procurement-agent",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="procurement"),
))
adapter = BedrockAgentCoreAdapter(guard)

template = generate_cloudformation(adapter)
with open("acp.cfn.json", "w") as f:
    json.dump(template, f, indent=2)
```

Or use the demo script:

```bash
python scripts/bedrock_iac_demo.py \
    --name procurement-agent \
    --bu procurement \
    --format cloudformation \
    --output-dir ./infrastructure
```

### 2. Validate + deploy

```bash
cd infrastructure

aws cloudformation validate-template --template-body file://acp.cfn.json

aws cloudformation deploy \
    --template-file acp.cfn.json \
    --stack-name acp-procurement-procurement-agent \
    --capabilities CAPABILITY_NAMED_IAM \
    --parameter-overrides AdminEmailParam=ops@yourcompany.com
```

**`CAPABILITY_NAMED_IAM` is required** because the template creates a named IAM role. Without it CloudFormation refuses to deploy.

To remove:

```bash
aws cloudformation delete-stack --stack-name acp-procurement-procurement-agent
```

### 3. Verify

```bash
# Confirm the resources are live
aws cloudformation describe-stacks \
    --stack-name acp-procurement-procurement-agent \
    --query 'Stacks[0].Outputs'
# Expected output:
#   RoleArn         arn:aws:iam::<account>:role/acp-procurement-procurement-agent-role
#   AlertTopicArn   arn:aws:sns:<region>:<account>:acp-alerts-procurement-procurement-agent
```

Email subscription needs **manual confirmation** — check ops@yourcompany.com for the SNS confirmation email.

---

## Path B: AWS CDK Python (recommended for typed-IaC shops)

### 1. Generate `acp_stack.py`

```bash
python scripts/bedrock_iac_demo.py --format cdk --output-dir ./my-cdk-project/stacks
```

### 2. Wire into your CDK app

In your CDK project's `app.py`:

```python
import aws_cdk as cdk
from stacks.acp_stack import AcpProcurementProcurementAgentStack

app = cdk.App()
AcpProcurementProcurementAgentStack(
    app, "AcpProcurementProcurementAgentStack",
    env=cdk.Environment(account="123456789012", region="us-east-1"),
)
app.synth()
```

### 3. Deploy

```bash
cdk synth                                          # produce CloudFormation under .cdk.out/
cdk deploy AcpProcurementProcurementAgentStack \
    -c admin_email=ops@yourcompany.com
```

To remove: `cdk destroy AcpProcurementProcurementAgentStack`

### Why CDK over CloudFormation?

CDK gives you typed constructs (compile-time errors instead of deploy-time), composability across stacks, and Python helpers that the raw CFN template lacks. The trade-off is more setup and a runtime dependency on `aws-cdk-lib`.

---

## Path C: Terraform (recommended for cross-cloud shops)

### 1. Generate `acp.tf`

```bash
python scripts/bedrock_iac_demo.py --format terraform --output-dir ./infrastructure
```

### 2. Apply

```bash
cd infrastructure

# Set AWS credentials (or use AWS_PROFILE)
export AWS_REGION=us-east-1

terraform init                              # download AWS provider
terraform plan -var="admin_email=ops@yourcompany.com"
terraform apply -var="admin_email=ops@yourcompany.com"
```

To remove: `terraform destroy`

### 3. State management

The default Terraform state is local (`terraform.tfstate`). For team use:
- Configure remote state in S3 (`backend "s3"` block)
- Use Terraform Cloud workspace
- Use Terragrunt for multi-env coordination

ACP doesn't dictate the backend choice — pick whatever your team uses elsewhere.

---

## Common customisations

### Override the admin email at deploy time

| Format | How |
|---|---|
| CloudFormation | `--parameter-overrides AdminEmailParam=ops@yourcompany.com` |
| CDK | `-c admin_email=ops@yourcompany.com` |
| Terraform | `-var="admin_email=ops@yourcompany.com"` |

### Pin a different AWS provider version (Terraform)

```python
hcl = generate_terraform(adapter, aws_provider_version="~> 4.50")
```

### Multi-region deployment

Each region is a separate stack — generate once and deploy per region:

```bash
for region in us-east-1 eu-west-1 ap-southeast-1; do
    aws cloudformation deploy \
        --template-file acp.cfn.json \
        --stack-name acp-procurement-procurement-agent \
        --region $region \
        --capabilities CAPABILITY_NAMED_IAM
done
```

ACP doesn't manage cross-region replication — that's a separate concern (use AWS DMS / Aurora Global / Bedrock cross-region invoke).

---

## Hybrid customers (CDK + Terraform together)

Some shops use Terraform for foundational infra (VPC, IAM groups) and CDK for application stacks. Both formats can coexist as long as they don't manage the same resource. Common split:

- **Terraform owns**: VPC, IAM users/groups, KMS keys, DNS
- **CDK owns**: ACP stack (this), Bedrock model invocations, application Lambdas

Generate just the CDK stack; have Terraform import existing resources via `data` blocks.

---

## Troubleshooting

**"`aws cloudformation deploy` fails with InsufficientCapabilitiesException"** → add `--capabilities CAPABILITY_NAMED_IAM`. The template creates a named IAM role; CloudFormation requires explicit ack.

**"`cdk synth` fails: no module named aws_cdk"** → install in your CDK project: `pip install aws-cdk-lib constructs`. The generated stack file uses CDK Python L2 constructs.

**"Email subscription stays in PendingConfirmation forever"** → the customer's IT system is filtering AWS emails. Check spam folder, or switch to `https` protocol for an HTTP webhook delivery instead.

**"`terraform apply` shows 'no valid credential sources'"** → set `AWS_PROFILE`, `AWS_ACCESS_KEY_ID`, or use AWS SSO (`aws sso login --profile <profile>`).

**"CloudWatch alarm shows INSUFFICIENT_DATA"** → the agent hasn't published any `ACP*` metrics yet. Run a govern()-wrapped agent invocation against the deployed runtime, then re-check after 5 minutes.

**"Role already exists"** → the IAM role name collides with an existing one. Either delete the old role, or pass `--bu`/`--name` to the demo script to generate a different name. (Or modify the IaC to use a CFN-generated name without `RoleName`; we keep it named so it's predictable, but you can change that for your fleet.)

---

## Out of scope

- **Gateway interceptor Lambda code** — the IAM permissions to invoke a Lambda are deployed; the Lambda function code itself lives in your repo (build via CDK Lambda construct, deploy separately).
- **Real-cloud smoke** — see [`bedrock-real-cloud-validation.md`](bedrock-real-cloud-validation.md) for the runtime validation runbook.
- **Cross-account deployments** — generate the IaC once per account.
- **CloudWatch dashboard JSON** — the 4 ACP metrics emit, but a custom dashboard isn't created. Use `aws cloudwatch put-dashboard` with the JSON from `adapter.get_cloudwatch_metrics()`.
