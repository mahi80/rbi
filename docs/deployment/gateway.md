# ACP Gateway

The ACP Gateway is an MCP-native proxy that sits between agents and tools, enforcing all governance controls at the network layer.

## Architecture

```
Agent (any framework) → ACP Gateway → Tool/API
                            │
                            ├── Q1: Loop check (iteration count)
                            ├── Q2: Policy check (OPA rules)
                            ├── Q6: Autonomy check (user role → tier)
                            ├── Q11: Cost check (budget remaining)
                            ├── Q18: Tenant check (BU isolation)
                            ├── Q4: Audit log (every call recorded)
                            └── Alert engine (PagerDuty/Slack)
```

## How It Works

Every tool call goes through the gateway:

1. **Pre-flight** (`POST /v1/tool/check`): Agent asks "can I call this tool?"
   - Gateway checks iteration limits, autonomy tier, budget, tenant isolation
   - Returns `allowed: true/false` with reason

2. **Tool execution**: Agent calls the tool directly

3. **Post-flight** (`POST /v1/tool/complete`): Agent reports result
   - Gateway records tokens, cost, success/failure
   - Updates session state, checks budget alerts

## Running Locally

```bash
cd acp-gateway
pip install -r requirements.txt
python -m app.main
# Gateway running at http://localhost:8080
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ACP_GATEWAY_HOST` | `0.0.0.0` | Bind address |
| `ACP_GATEWAY_PORT` | `8080` | Port |
| `ACP_MAX_ITERATIONS` | `15` | Default iteration limit |
| `ACP_DATABASE_URL` | (postgres) | Audit log database |
| `ACP_REDIS_URL` | (redis) | Session state store |

## Integration with Agents

```python
import httpx

GATEWAY = "http://localhost:8080"

# Before each tool call
resp = httpx.post(f"{GATEWAY}/v1/tool/check", json={
    "tool_name": "sap_create_po",
    "user_role": "manager",
    "business_unit": "hindalco",
    "session_id": "sess_abc",
})

if resp.json()["allowed"]:
    result = call_tool(...)
    # Report completion
    httpx.post(f"{GATEWAY}/v1/tool/complete", params={
        "session_id": "sess_abc",
        "tool_name": "sap_create_po",
        "tokens_used": 500,
        "cost_usd": 0.01,
    })
else:
    print(f"Blocked: {resp.json()['reason']}")
```
