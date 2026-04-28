# Databricks Mosaic AI — Real Workspace Validation Runbook

This is the manual companion to `scripts/databricks_mosaic_demo.py`.
The default demo runs offline (mocked `mlflow.pyfunc.log_model`,
`_FakeChatAgent` stand-in) and exercises the governance plumbing in
CI without touching a workspace. This runbook closes the loop on a
real Mosaic AI Agent Framework deployment so the operator audit
trail rests on real workspace behaviour, not just mocks.

The simulator path is sufficient for CI and most engineering work.
Run this runbook before a major release or on customer request.

---

## Prerequisites

| Resource | Purpose | Cost |
|---|---|---|
| Databricks Pro/Enterprise workspace | Run Mosaic AI agents + UC | Pay-as-you-go (Foundation Model token charges) |
| Unity Catalog enabled | UC functions = tools surface | $0 (included with Pro/Enterprise) |
| `databricks-agents` SDK (`pip install databricks-agents`) | Real `ChatAgent` / `ResponsesAgent` | $0 |
| `mlflow>=2.18.0` (`pip install mlflow`) | Real `mlflow.pyfunc.log_model` | $0 |
| Foundation Model API access (Claude / Llama / DBRX) | LLM the agent calls via MLflow | Per-token, ~$0.50–2.00 / 1M input tokens |
| ACP dashboard (publicly reachable) | Receive heartbeats | already at `dashboard.acpgovernance.com` |
| ACP API key | `X-API-Key` header for the heartbeat | from dashboard `/api/keys` |

Estimated cost for one full validation pass: **\$1–3** (35 predict
calls, mix of cheap + expensive turns).

---

## 1. Generate Mosaic AI deployment artifacts (5 min)

```python
from acp import ACPConfig, ACPGuard, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.databricks import DatabricksAdapter

guard = ACPGuard(ACPConfig(
    agent_name="databricks-real-smoke",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="procurement"),
))
adapter = DatabricksAdapter(guard)

import json
with open("/tmp/databricks_serving_endpoint.json", "w") as f:
    json.dump(adapter.get_serving_endpoint_config(), f, indent=2)
with open("/tmp/databricks_uc_config.json", "w") as f:
    json.dump(adapter.get_unity_catalog_config(), f, indent=2)
with open("/tmp/databricks_monitoring.json", "w") as f:
    json.dump(adapter.get_monitoring_config(), f, indent=2)
with open("/tmp/databricks_evaluation.json", "w") as f:
    json.dump(adapter.get_evaluation_config(), f, indent=2)
```

You now have 4 JSON files ready to apply via Databricks CLI / Asset
Bundles.

---

## 2. Provision Unity Catalog (10 min)

```bash
# Set workspace context
export DATABRICKS_HOST="https://<your-workspace>.cloud.databricks.com"
export DATABRICKS_TOKEN="<personal access token>"

# Apply UC config (catalog + schemas)
databricks catalogs create acp_procurement \
  --comment "ACP-governed procurement agents"

databricks schemas create agent_tools acp_procurement
databricks schemas create inference_logs acp_procurement
databricks schemas create evaluation acp_procurement
```

The schemas are BU-scoped — agents in `procurement` cannot read
secrets/data from `lending` even if they share the workspace token.
Scope rules come from `adapter.get_unity_catalog_config()`.

---

## 3. Author the agent (15 min)

Subclass `ChatAgent` / `ResponsesAgent` and implement `predict()`:

```python
# procurement_agent.py
from databricks.agents import ChatAgent, ChatAgentMessage
from acp import govern

class ProcurementAgent(ChatAgent):
    def predict(self, messages, context=None, custom_inputs=None):
        # Call your Foundation Model + UC tools here
        result = self._run_inference(messages)
        return {
            "messages": [ChatAgentMessage(role="assistant", content=result)],
            "_acp_tokens": result.token_usage,  # extracted from FM response
            "_acp_cost": result.estimated_cost_usd,
        }

agent = ProcurementAgent()
agent = govern(
    agent,
    name="databricks-real-smoke",
    bu="procurement",
    budget=2.0,
    max_iterations=15,
    tier="TIER_2",
)
```

govern() auto-detects `databricks_mosaic` from the ChatAgent class
name and routes through `DatabricksAdapter.wrap_chat_agent()`. No
demo-script changes are needed for the real-workspace path.

---

## 4. Register UC tool functions (10 min)

```sql
-- In a Databricks SQL editor or notebook
CREATE OR REPLACE FUNCTION acp_procurement.agent_tools.lookup_vendor(
    vendor_id STRING
)
RETURNS STRUCT<vendor_id: STRING, name: STRING, rating: DOUBLE>
LANGUAGE PYTHON
AS $$
def main(vendor_id):
    # Real implementation queries your vendor master table
    return {"vendor_id": vendor_id, "name": "Acme Corp", "rating": 4.2}
$$;

GRANT EXECUTE ON FUNCTION acp_procurement.agent_tools.lookup_vendor
  TO `databricks-real-smoke-runner`;
```

**Important gap to flag**: govern() instruments the agent boundary
(`predict`) and the registration boundary (`log_model`) but **NOT**
individual UC function calls. UC tool governance comes from UC ACLs
+ lineage + Foundation Model audit logs, not ACP. If you want
per-tool ACP signals (Q1 LoopGuard, Q30 Tool Permission), wrap UC
functions manually with `@adapter.guarded_tool` BEFORE registering
them in UC.

---

## 5. Log + register the model (5 min)

Use `wrap_log_model_call` so deploy-time governance fires (Q3
Versioning + Q13 Compliance):

```python
import mlflow
from acp.adapters.databricks import DatabricksAdapter

guard = agent._acp_guard  # the live guard pinned by wrap_chat_agent
adapter = DatabricksAdapter(guard)
governed_log_model = adapter.wrap_log_model_call()  # lazy-imports mlflow

with mlflow.start_run():
    info = governed_log_model(
        artifact_path="procurement_agent",
        python_model=agent,
        registered_model_name="acp_procurement.agent_tools.procurement_agent",
        signature=mlflow.models.signature.infer_signature(...),
    )

print(f"Logged: {info.model_uri}")
```

The Q3 + Q13 audit rows fire at this seam. Check the dashboard at
`/agents/databricks-real-smoke/audit-log` — you should see:

- `databricks.log_model` row with the registered_model_name
- `databricks.predict.ProcurementAgent` rows for each turn
- `databricks.predict_stream.ProcurementAgent` rows if you use streaming

---

## 6. Deploy to Mosaic AI Model Serving (10 min)

```bash
databricks serving-endpoints create \
  --name acp_procurement_smoke \
  --config "$(cat /tmp/databricks_serving_endpoint.json)"
```

Wait ~5 min for the endpoint to come up.

---

## 7. Smoke test the end-to-end flow (10 min)

```bash
# Send 35 invocations to the Mosaic AI endpoint
ENDPOINT_URL="${DATABRICKS_HOST}/serving-endpoints/acp_procurement_smoke/invocations"

for i in $(seq 1 35); do
  EXPENSIVE="false"
  (( i % 4 == 0 )) && EXPENSIVE="true"
  curl -s -X POST "$ENDPOINT_URL" \
    -H "Authorization: Bearer $DATABRICKS_TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"messages\":[{\"role\":\"user\",\"content\":\"vendor lookup #$i\"}],\"expensive\":$EXPENSIVE}" \
    > /dev/null
done
```

In the ACP dashboard at
`https://dashboard.acpgovernance.com/agents/databricks-real-smoke/monitor`:

- ✅ Heartbeat count > 0 (one per 5 predict calls = ~7 expected)
- ✅ Cumulative cost > $0 (depends on Foundation Model + token count)
- ✅ At least one Q1 violation (max_iterations=15, 35 invocations)
- ✅ At least one Q11 violation (budget=$2, expensive turns push past)
- ✅ One `databricks.log_model` audit row (from step 5)

In the Databricks workspace (Lakehouse Monitoring on the Inference
Tables):

- ✅ Token count + cost per request matches what ACP saw
- ✅ Quality metrics (relevance, safety) populated by the Mosaic AI
  Gateway evaluator

---

## 8. Recording the validation run

Append to `docs/real-validation-history.md`:

- Date (ISO)
- Operator
- Agent name
- Workspace ID
- Catalog
- Foundation Model used
- Cost incurred (from Databricks billing → System Tables)
- Q1/Q3/Q11/Q13 audit rows confirmed
- Dashboard run URL

This is the artifact a regulator audit asks for: proof that
governance signals fire on a real Mosaic AI deployment with real UC
+ real Foundation Model invocations, not just on a fake ChatAgent.

---

## Troubleshooting

**"Heartbeats reach the dashboard but cost stays at $0"** → your
`predict()` isn't returning `_acp_tokens` / `_acp_cost` in the result
dict. The Foundation Model API does return token usage in its
response — extract it before returning. See `acp.cost_tracker.estimate_cost`
helper if you only have raw token counts.

**"Q1 fires but the agent keeps running"** → Mosaic AI Model Serving
caches the model artifact at endpoint creation. Re-deploy after
changing `max_iterations` (the LoopGuardConfig is read at boot).
Use `databricks serving-endpoints update-config`.

**"Heartbeat returns False every time"** → the serving endpoint runs
in a Databricks-managed VPC. Check that `ACP_DASHBOARD_URL` is in the
endpoint's allowed-egress list. By default Databricks only allows
egress to a small set of internal hosts; configure custom egress at
the workspace level.

**"`wrap_log_model_call` raises ImportError"** → mlflow isn't
installed in your script's environment. Install it
(`pip install mlflow`) or pass an explicit `log_model_callable`
argument.

**"AWS bills surprise me" / "Token costs higher than expected"** →
set `ACP_BUDGET` low enough that Q11 fires before you spend more
than you can stomach. The 3-tier budget (soft warn / approval /
hard block) at 80%/100%/200% means Q11 will hard-block at 2× budget
by default. If you want zero overrun, set `ACP_HARD_BLOCK=1.0`
(`hard_block_pct` to 100%).

---

## Out of scope

- Per-UC-function ACP instrumentation. govern() works at the
  agent + log_model boundaries only. Per-tool ACP signals require
  manual `@adapter.guarded_tool` wrapping before UC registration.
- Databricks Apps (FastAPI-shaped) deployment path — this runbook
  covers Model Serving (the legacy + still-supported path).
  Databricks Apps follows the FastAPI middleware pattern; the
  Copilot Studio webhook adapter is a closer template if you need
  to write that runbook.
- Genie / SQL Warehouse integration. govern() doesn't reach into
  Genie spaces; that's a separate roadmap item.
- Real Foundation Model fine-tuning runs governed by ACP. Q3
  Versioning + Q13 Compliance fire at log_model registration; deeper
  fine-tuning lifecycle integration is its own roadmap item.
