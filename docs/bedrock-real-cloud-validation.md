# AWS Bedrock AgentCore — Real Cloud Validation Runbook

This is the manual companion to `scripts/bedrock_agentcore_demo.py`.
The default demo runs offline (mocked `boto3.invoke_model`, fake
`AgentCoreApp`) and exercises the governance plumbing in CI without
touching AWS. This runbook closes the loop on a real
`agentcore launch` deployment so the operator audit trail rests on
real cloud behaviour, not just mocks.

The simulator path is sufficient for CI and most engineering work.
Run this runbook before a major release or on customer request.

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| AWS account with Bedrock access | Run AgentCore | Pay-as-you-go |
| IAM role with `bedrock:InvokeModel` + `bedrock-agentcore:*` | Adapter's `get_iam_policy()` covers this | $0 |
| Bedrock model access (Claude 3 Haiku / Sonnet) | LLM the demo agent calls | ~$0.25 / 1M input tokens |
| `bedrock-agentcore` SDK (`pip install bedrock-agentcore`) | Real `BedrockAgentCoreApp` | $0 |
| ACP dashboard (publicly reachable) | Receive heartbeats | already deployed at `dashboard.acpgovernance.com` |
| ACP API key | `X-API-Key` header for the heartbeat | from dashboard `/api/keys` |

Estimated cost for one full validation pass: **\$1–5** (depends on
Haiku vs Sonnet, ~35 turns × ~5K tokens each).

If you don't have AWS access: the offline demo is sufficient for most
engineering needs. This runbook is for the once-per-release real-cloud
proof.

---

## 1. Generate AgentCore deployment artifacts (5 min)

```python
from acp import ACPConfig, ACPGuard, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.bedrock_agentcore import BedrockAgentCoreAdapter

guard = ACPGuard(ACPConfig(
    agent_name="agentcore-real-smoke",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="procurement"),
))
adapter = BedrockAgentCoreAdapter(guard)

import json
with open("/tmp/agentcore_runtime.json", "w") as f:
    json.dump(adapter.get_runtime_config(), f, indent=2)
with open("/tmp/agentcore_iam_policy.json", "w") as f:
    json.dump(adapter.get_iam_policy(), f, indent=2)
with open("/tmp/agentcore_gateway.json", "w") as f:
    json.dump(adapter.get_gateway_interceptor_policy(), f, indent=2)
with open("/tmp/cloudwatch_metrics.json", "w") as f:
    json.dump(adapter.get_cloudwatch_metrics(), f, indent=2)
```

You now have 4 JSON files ready to apply via CLI / IaC.

---

## 2. Apply the IAM role (10 min)

```bash
aws iam create-role \
  --role-name acp-agentcore-procurement \
  --assume-role-policy-document file:///tmp/trust_policy.json

aws iam put-role-policy \
  --role-name acp-agentcore-procurement \
  --policy-name acp-agentcore-permissions \
  --policy-document file:///tmp/agentcore_iam_policy.json
```

The IAM policy is BU-scoped — agents in `procurement` cannot read
secrets/data from `lending` even if they share the trust policy.
Verified by `test_iam_policy_secrets_scoped_to_business_unit`.

---

## 3. Deploy the agent (`agentcore launch`) (10 min)

Use the demo as a starting point:

```bash
export ACP_DASHBOARD_URL="https://dashboard.acpgovernance.com"
export ACP_API_KEY="<your key from /api/keys>"
export ACP_BUDGET=2.0
export ACP_MAX_ITERATIONS=15
export ACP_TIER=TIER_2

# In your project directory (with the demo or your own agent):
agentcore configure --role-arn arn:aws:iam::ACCOUNT:role/acp-agentcore-procurement
agentcore launch --image bedrock_agentcore_demo.py
```

`govern()` auto-detects `bedrock_agentcore` from the
`BedrockAgentCoreApp` class name and routes through the adapter's
`wrap_agentcore_app()` — so no demo-script changes are needed for the
real-cloud path.

---

## 4. Smoke test the end-to-end flow (10 min)

```bash
# Send 35 invocations to the deployed AgentCore endpoint
for i in $(seq 1 35); do
  if (( i % 4 == 0 )); then
    aws bedrock-agentcore-runtime invoke \
      --runtime-arn $RUNTIME_ARN \
      --payload "{\"query\":\"vendor lookup #$i\",\"expensive\":true}"
  else
    aws bedrock-agentcore-runtime invoke \
      --runtime-arn $RUNTIME_ARN \
      --payload "{\"query\":\"vendor lookup #$i\"}"
  fi
done
```

In the ACP dashboard at `https://dashboard.acpgovernance.com/agents/agentcore-real-smoke/monitor`:

- ✅ Heartbeat count > 0 (one per 5 tool calls = ~7 expected)
- ✅ Cumulative cost > $0 (depends on Bedrock model + token count)
- ✅ At least one Q1 violation (max_iterations=15, 35 invocations)
- ✅ At least one Q11 violation (budget=$2, expensive turns push past)

In CloudWatch (`AWS/Bedrock` namespace, custom dimension `BusinessUnit=procurement`):

- ✅ `ACPIterationCount` metric ramps to 15 (then plateaus at the
  Q1 wall)
- ✅ `ACPCostUSD` ramps past $2 (the budget) — Q11 fires at the
  hard-block percentage
- ✅ `ACPBudgetUtilization` shows the soft-warn → approval-required
  → hard-block transitions from the 3-tier budget logic

---

## 5. Recording the validation run

Append to `docs/real-validation-history.md`:

- Date (ISO)
- Operator
- Agent name
- Region
- Runtime ARN
- Cost incurred (from Cost Explorer, `Bedrock` service filter)
- Q1/Q11/SNS alerts triggered
- CloudWatch dashboard URL

This is the artifact a regulator audit asks for: proof that
governance signals fire on a real AgentCore deployment, not just on
mocked invokes.

---

## Troubleshooting

**"Heartbeats reach the dashboard but cost stays at $0"** → your
entrypoint isn't returning `_acp_tokens` / `_acp_cost` in its result
dict, OR the Bedrock response's `usage` block is missing. Use
`get_cloudwatch_metrics()` to see what the adapter is reading.

**"Q1 fires but the agent keeps running"** → AgentCore caches the
entrypoint at `agentcore launch` time. Re-deploy after changing
`max_iterations` (the runtime config is read at boot).

**"Heartbeat returns False every time"** → check `ACP_DASHBOARD_URL`
is reachable from the AgentCore VPC. The default network policy
locks down outbound traffic; you may need to add an egress rule for
`dashboard.acpgovernance.com:443`.

**"AWS bills surprise me"** → set `ACP_BUDGET` low enough that Q11
fires before you spend more than you can stomach. The 3-tier budget
(soft warn → approval → hard block) at 80%/100%/200% means Q11 will
hard-block at 2× budget, NOT zero. If you want zero overrun, set
`ACP_HARD_BLOCK=1.0` (`hard_block_pct` to 100%).

---

## Out of scope

- CloudFormation / CDK template generator for the IAM role + Gateway
  Lambda + SNS topics. The adapter exposes the JSON; IaC translation
  is a separate project.
- Real Strands-based agent on AgentCore (the existing `bedrock`
  framework, not `bedrock_agentcore`). Strands has its own demo path.
- A2A protocol smoke (agent-to-agent invocation across two AgentCore
  endpoints). The adapter exposes `get_a2a_config()` but the multi-
  agent flow is a future PR.
