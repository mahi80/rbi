# Production Deployment Guide

How to deploy ACP-governed agents on real infrastructure. Covers Databricks, Azure AI Foundry, LangGraph on containers, and Kubernetes.

---

## The Gap: Demo vs Production

| In demos | In production |
|----------|---------------|
| Mock tool functions | Real SAP BAPI calls, real databases |
| No actual LLM calls | Real Claude/GPT-4o/Llama API calls |
| In-memory state | PostgreSQL + Redis + Langfuse |
| Single process | Kubernetes pods, Docker containers, cloud services |
| `python demo.py` | CI/CD pipeline, Helm deploy, model serving endpoint |

**ACP SDK stays the same in both.** You just swap mock tools with real ones.

---

## Option 1: Databricks Mosaic AI (Recommended for ABG)

### Why Databricks
- Unity Catalog gives you BU isolation out of the box
- MLflow handles versioning, evaluation, and deployment
- Model Serving gives you auto-scaling endpoints
- Lakehouse Monitoring handles drift detection
- Managed infrastructure — no K8s to manage

### Step-by-Step

**Step 1: Create Databricks notebook**

```python
# Cell 1: Install
%pip install acp-sdk openai mlflow[databricks]>=3.1

# Cell 2: Configure ACP (1-line approach)
from acp import govern
# agent = govern(agent, "hindalco-procurement", bu="hindalco", budget=1.0)

# Or full config for advanced control:
from acp import ACPConfig, ACPGuard, LoopGuardConfig, CostConfig, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.databricks import DatabricksAdapter
from acp.controls.policy_engine import Policy, PolicyEngine

config = ACPConfig(
    agent_name="hindalco-procurement",
    agent_version="1.0.0",
    loop_guard=LoopGuardConfig(max_iterations=15),
    cost=CostConfig(budget_per_task_usd=1.0),
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="hindalco"),
)
guard = ACPGuard(config)
adapter = DatabricksAdapter(guard)

# Business rules in CODE (Q2)
policies = PolicyEngine()
policies.add_policy(Policy(
    name="credit_limit",
    check=lambda ctx: ctx.get("amount", 0) <= 1_000_000,
    deny_message="Amount exceeds Rs.10L credit limit",
    applies_to=["create_po"],
))
```

**Step 2: Build the agent with real LLM calls**

```python
# Cell 3: Real agent using OpenAI (or Databricks Foundation Model API)
import mlflow
from openai import OpenAI

# Use Databricks Foundation Model API
client = OpenAI(
    api_key=dbutils.secrets.get("acp", "llm_api_key"),
    base_url=f"{spark.conf.get('spark.databricks.workspaceUrl')}/serving-endpoints",
)

class ProcurementAgent(mlflow.pyfunc.ResponsesAgent):
    def __init__(self):
        self.guard = ACPGuard(config)
        self.adapter = DatabricksAdapter(self.guard)
        self.policies = policies

    @mlflow.trace
    def predict(self, messages, **kwargs):
        tools = [
            {"type": "function", "function": {"name": "search_suppliers", ...}},
            {"type": "function", "function": {"name": "create_po", ...}},
        ]

        for turn in range(config.loop_guard.max_iterations):
            if not self.guard.should_continue():
                break

            response = client.chat.completions.create(
                model="databricks-meta-llama-3-1-70b-instruct",
                messages=messages,
                tools=tools,
                temperature=config.determinism.temperature,
            )

            # Track cost (Q11)
            if response.usage:
                self.guard.post_tool_call("llm_call",
                    tokens_used=response.usage.total_tokens,
                    cost_usd=response.usage.total_tokens * 0.00001)

            msg = response.choices[0].message
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    # ACP governance on every tool call
                    self.guard.pre_tool_call(tc.function.name, args=json.loads(tc.function.arguments))
                    result = self._execute_tool(tc.function.name, json.loads(tc.function.arguments))
                    self.guard.post_tool_call(tc.function.name, result=result, success=True)
            else:
                return msg.content

    def _execute_tool(self, name, args):
        # Q2: Policy check before execution
        self.policies.evaluate(name, args)

        if name == "search_suppliers":
            # Real SAP call via Unity Catalog function
            return spark.sql(f"SELECT * FROM acp_hindalco.suppliers WHERE product = '{args['product']}'").toPandas().to_dict()
        elif name == "create_po":
            # Real SAP BAPI call (via connector)
            return sap_connector.create_po(**args)
```

**Step 3: Log and deploy**

```python
# Cell 4: Log to MLflow
with mlflow.start_run():
    model_config = adapter.get_model_config()
    mlflow.log_params({
        "acp.agent": config.agent_name,
        "acp.version": config.agent_version,
        "acp.max_iterations": config.loop_guard.max_iterations,
        "acp.budget": config.cost.budget_per_task_usd,
    })
    mlflow.pyfunc.log_model(
        artifact_path="agent",
        python_model=ProcurementAgent(),
        registered_model_name=model_config["registered_model_name"],
    )

# Cell 5: Deploy to serving endpoint
from databricks.sdk import WorkspaceClient
w = WorkspaceClient()

endpoint_config = adapter.get_serving_endpoint_config()
w.serving_endpoints.create(
    name=endpoint_config["name"],
    config=endpoint_config["config"],
)
# Agent is now live at: https://your-workspace.databricks.com/serving-endpoints/acp-hindalco-procurement/invocations
```

**Step 4: Query the deployed agent**

```python
# From any application:
from databricks import sql

response = client.chat.completions.create(
    model="apps/acp-hindalco-procurement",
    messages=[{"role": "user", "content": "Find aluminium suppliers for PR-1234, 5000kg"}],
)
```

---

## Option 2: LangGraph on Container Service (Azure Container Apps / AWS ECS / GCP Cloud Run)

### Architecture

```
Client App
    |
    v
Load Balancer (Azure Front Door / AWS ALB / GCP LB)
    |
    v
Container Service (2+ replicas)
    |-- LangGraph Agent + ACPGuard
    |-- ACP Gateway (sidecar or separate service)
    |
    v
External Services: SAP, Databases, LLM APIs
```

### Step-by-Step

**Step 1: Build the LangGraph agent**

```python
# app/agent.py
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from acp import ACPConfig, ACPGuard
from acp.adapters.langgraph import LangGraphAdapter

config = ACPConfig(agent_name="procurement", ...)
guard = ACPGuard(config)
adapter = LangGraphAdapter(guard)

llm = ChatOpenAI(model="gpt-4o", temperature=0)

@adapter.guarded_node
def agent_node(state):
    response = llm.invoke(state["messages"])
    return {"messages": [response]}

@adapter.guarded_node
def tool_node(state):
    # Real tool execution with ACP governance
    last_msg = state["messages"][-1]
    results = execute_tools(last_msg.tool_calls)  # Your real SAP/DB calls
    return {"messages": results}

builder = StateGraph(AgentState)
builder.add_node("agent", agent_node)
builder.add_node("tools", tool_node)
builder.add_edge("tools", "agent")
builder.add_conditional_edges("agent", adapter.should_continue_edge,
    {"continue": "tools", "end": END, "escalate": "human"})
builder.set_entry_point("agent")

graph = builder.compile()
```

**Step 2: Wrap in FastAPI**

```python
# app/main.py
from fastapi import FastAPI
from app.agent import graph, adapter

app = FastAPI()

@app.post("/chat")
async def chat(message: str, user_role: str = "manager"):
    result = graph.invoke(
        {"messages": [HumanMessage(content=message)]},
        config=adapter.get_graph_config(),
    )
    return {"response": result["messages"][-1].content}

@app.get("/health")
async def health():
    return {"status": "healthy", "agent": "procurement"}
```

**Step 3: Dockerize**

```dockerfile
# Dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Step 4: Deploy to Azure Container Apps**

```bash
# Build and push
az acr build --registry acpregistry --image acp-procurement:v1 .

# Deploy
az containerapp create \
  --name acp-procurement \
  --resource-group rg-acp \
  --image acpregistry.azurecr.io/acp-procurement:v1 \
  --target-port 8000 \
  --min-replicas 2 \
  --max-replicas 10 \
  --env-vars \
    OPENAI_API_KEY=secretref:openai-key \
    LANGFUSE_PUBLIC_KEY=secretref:langfuse-pk \
    ACP_DATABASE_URL=secretref:db-url
```

**Or deploy to AWS ECS:**

```bash
# Build and push to ECR
aws ecr get-login-password | docker login --username AWS --password-stdin $ECR_URL
docker build -t acp-procurement .
docker tag acp-procurement:latest $ECR_URL/acp-procurement:v1
docker push $ECR_URL/acp-procurement:v1

# Deploy via Copilot or CDK
aws ecs create-service --cluster acp --service-name procurement --task-definition acp-procurement:1 --desired-count 2
```

**Or deploy to GCP Cloud Run:**

```bash
gcloud run deploy acp-procurement \
  --image gcr.io/your-project/acp-procurement:v1 \
  --port 8000 \
  --min-instances 2 \
  --max-instances 10 \
  --set-env-vars "OPENAI_API_KEY=..."
```

---

## Option 3: Kubernetes (Helm)

### Step-by-Step

```bash
# 1. Build images
docker build -t acp-gateway:0.1.0 ./acp-gateway
docker build -t acp-dashboard:0.2.0 ./acp-dashboard
docker build -t acp-procurement:1.0.0 ./your-agent

# 2. Push to registry
docker push your-registry/acp-gateway:0.1.0
docker push your-registry/acp-dashboard:0.2.0
docker push your-registry/acp-procurement:1.0.0

# 3. Deploy infrastructure
cd infra/terraform/aws  # or azure/gcp/on-prem
terraform init
terraform apply -var="db_password=your-secure-password"

# 4. Deploy ACP services
helm install acp-gw infra/helm/acp-gateway -f infra/helm/values/values-aws.yaml
helm install acp-ui infra/helm/acp-dashboard -f infra/helm/values/values-aws.yaml

# 5. Deploy your agent
kubectl apply -f your-agent/k8s/deployment.yaml
```

---

## Option 4: Azure AI Foundry

```python
# Deploy to Azure AI Foundry Agent Service
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

client = AIProjectClient(
    endpoint="https://acp-hindalco.services.ai.azure.com/api/projects/acp-hindalco",
    credential=DefaultAzureCredential(),
)

# Create agent with ACP governance
agent = client.agents.create_agent(
    **adapter.get_agent_config(),
    instructions=open("prompts/procurement.txt").read(),
    tools=[sap_tool, supplier_tool],
)

# Create thread and run
thread = client.agents.create_thread()
run = client.agents.create_run(
    thread_id=thread.id,
    agent_id=agent.id,
    **adapter.get_thread_config(),  # max_turns, approval_required
)
```

---

## Option 5: Microsoft Copilot Studio

### Why Copilot Studio
- No-code / low-code — business users can build agents
- Native Teams integration — approvals via Teams cards
- Power Platform ecosystem — Power Automate for workflows
- Entra ID (Azure AD) — enterprise SSO built in
- DLP policies via Power Platform admin center

### Architecture

```
User (Teams / Web / SharePoint)
    |
    v
Copilot Studio Agent
    |-- Topics (conversation flows)
    |-- ACP Governance Topic (auto-checks before actions)
    |-- MCP Tools (connected to ACP Gateway)
    |-- Power Automate Flows (TIER_2 approvals)
    |
    v
ACP Gateway (MCP Proxy)
    |-- Policy enforcement on every tool call
    |-- Audit logging
    |-- Cost tracking
    |
    v
Backend Tools: SAP, Database, Email
```

### Step-by-Step

**Step 1: Generate ACP governance configs**

```python
# Run this once to generate all Copilot Studio artifacts
from acp import ACPConfig, ACPGuard, AutonomyConfig, AutonomyTier, TenantConfig
from acp.adapters.copilot_studio import CopilotStudioAdapter
import json

config = ACPConfig(
    agent_name="copilot-procurement",
    autonomy=AutonomyConfig(default_tier=AutonomyTier.TIER_2),
    tenant=TenantConfig(business_unit="hindalco"),
)
guard = ACPGuard(config)
adapter = CopilotStudioAdapter(guard)

# Save each artifact as JSON for import
with open("governance_topic.json", "w") as f:
    json.dump(adapter.generate_governance_topic(), f, indent=2)

with open("escalation_topic.json", "w") as f:
    json.dump(adapter.generate_escalation_topic(), f, indent=2)

with open("dlp_policy.json", "w") as f:
    json.dump(adapter.get_dlp_policy(), f, indent=2)

with open("approval_flow.json", "w") as f:
    json.dump(adapter.get_approval_flow_definition(), f, indent=2)

with open("environment_config.json", "w") as f:
    json.dump(adapter.get_environment_config(), f, indent=2)

print("All artifacts saved. Import into Copilot Studio + Power Platform.")
```

**Step 2: Create Copilot Studio agent**

1. Go to [copilotstudio.microsoft.com](https://copilotstudio.microsoft.com)
2. Click **Create** > **New copilot**
3. Name: `Hindalco Procurement Assistant`
4. Language: English
5. Click **Create**

**Step 3: Import governance system topic**

1. In your copilot, go to **Topics** > **System** > **+ Add**
2. Click **Import from JSON** (or recreate manually)
3. Paste the content from `governance_topic.json`
4. This adds:
   - **CheckAutonomyTier**: Validates user's AAD group matches required tier
   - **CheckIterationLimit**: Prevents conversation loops
   - **EscalateToHuman**: Transfers to live agent if governance check fails
   - **LoopDetected**: Shows message and escalates

**Step 4: Connect MCP tools via ACP Gateway**

1. In your copilot, go to **Tools** > **+ Add tool**
2. Select **Model Context Protocol (MCP)**
3. MCP Server URL: `https://acp-gateway.your-domain.com/mcp`
   (Point at ACP Gateway, NOT directly at SAP)
4. Authentication: **OAuth 2.0** (via Entra ID)
5. Available tools appear: `sap_query_inventory`, `sap_create_po`, etc.

```
Copilot Studio connects to:

    ACP Gateway (https://acp-gateway:8080/mcp)
        |
        +-- Q1: Loop check
        +-- Q6: Autonomy check (AAD group → tier)
        +-- Q18: Tenant check (hindalco only)
        +-- Q2: Policy check (credit limit, CPCB)
        +-- Q11: Cost tracking
        +-- Q4: Audit log
        |
        v
    SAP MCP Server (actual SAP BAPI calls)
```

**Step 5: Set up Teams approval flow (TIER_2)**

1. Go to [make.powerautomate.com](https://make.powerautomate.com)
2. Click **Create** > **Instant cloud flow**
3. Trigger: **When Copilot Studio calls a flow**
4. Add step: **Start and wait for an approval**
   - Approval type: **Approve/Reject — First to respond**
   - Title: `ACP Agent Action: sap_create_po`
   - Assigned to: `procurement-managers@hindalco.com`
   - Details: Dynamic content from Copilot (supplier, amount, item)
5. Add condition: **If approved → continue, else → deny**
6. Add step: **Send response back to Copilot**

The approval card appears in Teams:

```
┌─────────────────────────────────────────┐
│ ACP Agent Action Approval               │
│                                         │
│ Agent: copilot-procurement              │
│ Action: sap_create_po                   │
│ Supplier: ABC Corp                      │
│ Amount: Rs.225,000                      │
│ BU: hindalco                            │
│                                         │
│ Requested by: Operator Raj Kumar        │
│                                         │
│   [✓ Approve]    [✗ Reject]             │
└─────────────────────────────────────────┘
```

**Step 6: Apply DLP policy**

1. Go to [admin.powerplatform.microsoft.com](https://admin.powerplatform.microsoft.com)
2. Navigate to **Data Policies** > **+ New Policy**
3. Name: `ACP_hindalco_DLP` (from `dlp_policy.json`)
4. Configure:
   - **Business data group**: SAP connector, internal databases
   - **Non-business data group**: Social media, external APIs
   - **Blocked**: Connectors that could leak BU data
5. Apply to environment: `ACP_hindalco`

**Step 7: Set up BU-isolated environment**

1. Go to Power Platform Admin Center > **Environments**
2. Click **+ New**
3. Name: `ACP_hindalco` (from `environment_config.json`)
4. Type: **Sandbox** (for HIGH risk agents) or **Production**
5. Security group: `SG_hindalco_Copilot_Users`
6. Enable:
   - Audit logs
   - Microsoft Purview integration
   - Microsoft Sentinel monitoring

**Step 8: Configure AAD groups for autonomy tiers**

1. Go to [entra.microsoft.com](https://entra.microsoft.com) > **Groups**
2. Create three groups:
   - `Copilot_ReadOnly` → TIER_1 (operators: can query, summarize, recommend)
   - `Copilot_Managers` → TIER_2 (managers: agent acts, human approves via Teams)
   - `Copilot_Admins` → TIER_3 (CDO/CISO: agent acts autonomously)
3. In Copilot Studio > **Settings** > **Authentication**:
   - Method: **Manual** with Entra ID
   - Map group membership to conversation variables
   - Governance topic checks `user.aad_group` against tier requirements

**Step 9: Publish and test**

1. Click **Publish** in Copilot Studio
2. Add channels:
   - **Microsoft Teams** (primary for ABG)
   - **Web chat** (embed in SharePoint/intranet)
   - **Custom website** (via Direct Line)
3. Test in Teams:
   - Type: "Find aluminium suppliers for 5000kg"
   - Copilot searches via ACP Gateway → SAP
   - Copilot recommends supplier
   - Type: "Create a PO for Rs.2.25L"
   - Governance topic checks AAD group → TIER_2
   - Power Automate sends Teams approval card to manager
   - Manager approves in Teams
   - Copilot creates PO via ACP Gateway → SAP
   - Audit logged via ACP Gateway

### How RLHF Works with Copilot Studio

```
Copilot conversation completed
    |
    v
Copilot Analytics (built-in)
    |-- CSAT score per conversation
    |-- Topic resolution rate
    |-- Escalation rate (= override rate for RLHF)
    |
    v
Export to ACP FeedbackCollector
    |-- CSAT < 3 = negative reward
    |-- Escalation = override signal
    |-- Resolution = positive reward
    |
    v
RLHF Reward Model → evolveRL → Updated topic content
    |
    v
Re-import governance topic JSON into Copilot Studio
(updated by evolution engine)
```

### Copilot Studio vs Code-First Agents

| Aspect | Copilot Studio | Code-First (LangGraph/Databricks) |
|--------|---------------|-----------------------------------|
| **Who builds** | Business analysts, no-code | Developers |
| **Speed** | Hours to deploy | Days to deploy |
| **Flexibility** | Limited to topics + tools | Full programmatic control |
| **Teams integration** | Native (built-in channel) | Custom webhook |
| **ACP governance** | Via governance topic + DLP + MCP Gateway | Direct SDK integration |
| **RLHF** | Via analytics export | Direct feedback capture |
| **Best for** | Customer-facing, FAQ, simple workflows | Complex multi-step procurement |
| **ABG use case** | Internal helpdesk, simple approvals | Procurement, maintenance, dispatch |

---

---

## Option 6: CrewAI (Multi-Agent Crew on Container/K8s)

### Architecture

```
FastAPI or Flask Web App
    |
    v
CrewAI Crew (orchestrator)
    |-- Agent 1: Researcher   (TIER_1, read-only, @guarded_tool)
    |-- Agent 2: Analyst      (TIER_1, read-only, @guarded_tool)
    |-- Agent 3: Executor     (TIER_2, write, @guarded_tool + approval)
    |-- Agent 4: Reporter     (TIER_2, write, @guarded_tool)
    |
    +-- ACPGuard per agent
    +-- ACP Gateway for tool calls
    +-- Langfuse for tracing
```

### Step-by-Step

**Step 1: Build the CrewAI agent**

```python
# app/crew.py
from crewai import Agent, Task, Crew, Process
from acp import ACPConfig, ACPGuard, AutonomyTier
from acp.adapters.crewai import CrewAIAdapter

config = ACPConfig(agent_name="procurement-crew", ...)
guard = ACPGuard(config)
adapter = CrewAIAdapter(guard)

# Tools wrapped with ACP governance
@adapter.guarded_tool
def search_suppliers(query: str) -> str:
    """Search SAP for suppliers. ACP checks: loop, cost, autonomy, tenant."""
    return sap_connector.search(query)

@adapter.guarded_tool
def create_po(supplier: str, amount: float) -> str:
    """Create PO in SAP. ACP blocks TIER_1 users, enforces credit limit."""
    policies.evaluate("create_po", {"supplier": supplier, "amount": amount, "cpcb_cert": True})
    return sap_connector.create_po(supplier, amount)

researcher = Agent(
    role="Procurement Researcher",
    goal="Find the best CPCB-certified suppliers at lowest cost",
    tools=[search_suppliers],
    **adapter.get_agent_config(),  # max_iter=15, verbose=True, memory=True
)

executor = Agent(
    role="Procurement Executor",
    goal="Create purchase orders for approved recommendations",
    tools=[create_po],
    **adapter.get_agent_config(),
)

research_task = Task(
    description="Find top 3 aluminium suppliers for PR-{pr_id}, {quantity}kg",
    agent=researcher,
    **adapter.get_task_config(),  # human_input for TIER_2
)

po_task = Task(
    description="Create PO for the recommended supplier",
    agent=executor,
    **adapter.get_task_config(supervised=True),  # Always needs approval
    callback=adapter.task_callback,
)

crew = Crew(
    agents=[researcher, executor],
    tasks=[research_task, po_task],
    process=Process.sequential,
    verbose=True,
)
```

**Step 2: Wrap in web app**

```python
# app/main.py
from fastapi import FastAPI
from app.crew import crew

app = FastAPI()

@app.post("/procurement")
async def run_procurement(pr_id: str, item: str, quantity: int):
    result = crew.kickoff(inputs={
        "pr_id": pr_id, "item": item, "quantity": quantity,
    })
    return {"result": str(result), "metrics": guard.get_metrics()}
```

**Step 3: Deploy**

```bash
# Docker
docker build -t acp-crew-procurement .
docker run -p 8000:8000 -e OPENAI_API_KEY=... acp-crew-procurement

# Or Kubernetes
helm install crew ./helm/crew-agent -f values-aws.yaml

# Or Azure Container Apps
az containerapp create --name acp-crew --image acp-crew-procurement:v1 --target-port 8000
```

---

## Option 7: AutoGen (Multi-Agent Conversation on Container/K8s)

### Architecture

```
WebSocket / REST API
    |
    v
AutoGen GroupChat
    |-- AssistantAgent: "Procurement AI"  (system_message from prompt registry)
    |-- UserProxyAgent: "Manager"          (human_input_mode=TERMINATE for TIER_2)
    |-- AssistantAgent: "Compliance AI"    (checks CPCB, credit limits)
    |
    +-- All tools wrapped with acp_tool decorator
    +-- is_termination_msg = not guard.should_continue()
    +-- max_consecutive_auto_reply from ACPConfig
```

### Step-by-Step

**Step 1: Build the AutoGen agents**

```python
# app/autogen_agent.py
import autogen
from acp import ACPConfig, ACPGuard

config = ACPConfig(agent_name="autogen-procurement", ...)
guard = ACPGuard(config)

# ACP tool wrapper (works with any framework)
import functools
def acp_tool(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        guard.pre_tool_call(func.__name__, args=kwargs)
        try:
            result = func(*args, **kwargs)
            guard.post_tool_call(func.__name__, result=result, tokens_used=300, cost_usd=0.003, success=True)
            return result
        except Exception as e:
            guard.post_tool_call(func.__name__, success=False, error=str(e))
            raise
    return wrapper

@acp_tool
def search_suppliers(query: str) -> str:
    return sap.search(query)

@acp_tool
def create_po(supplier: str, amount: float) -> str:
    policies.evaluate("create_po", {"supplier": supplier, "amount": amount, "cpcb_cert": True})
    return sap.create_po(supplier, amount)

# Configure AutoGen with ACP limits
llm_config = {
    "model": "gpt-4o",
    "temperature": config.determinism.temperature,
    "api_key": os.environ["OPENAI_API_KEY"],
}

assistant = autogen.AssistantAgent(
    name="Procurement_AI",
    system_message=prompt_registry.get_active().prompt_text,  # From ACP versioning
    llm_config=llm_config,
    max_consecutive_auto_reply=config.loop_guard.max_iterations,
    is_termination_msg=lambda msg: not guard.should_continue(),
)

compliance_agent = autogen.AssistantAgent(
    name="Compliance_AI",
    system_message="You verify CPCB certification and credit limits for all suppliers.",
    llm_config=llm_config,
)

user_proxy = autogen.UserProxyAgent(
    name="Manager",
    human_input_mode="TERMINATE",  # TIER_2: supervised
    max_consecutive_auto_reply=5,
    function_map={
        "search_suppliers": search_suppliers,
        "create_po": create_po,
    },
)

# For multi-agent conversation
group_chat = autogen.GroupChat(
    agents=[assistant, compliance_agent, user_proxy],
    messages=[],
    max_round=config.loop_guard.max_iterations,
)
manager = autogen.GroupChatManager(groupchat=group_chat, llm_config=llm_config)
```

**Step 2: Wrap in web app**

```python
# app/main.py
from fastapi import FastAPI

app = FastAPI()

@app.post("/chat")
async def chat(message: str):
    user_proxy.initiate_chat(manager, message=message)
    return {
        "messages": [msg["content"] for msg in group_chat.messages[-3:]],
        "metrics": guard.get_metrics(),
    }
```

**Step 3: Deploy**

```bash
# Docker
docker build -t acp-autogen .
docker run -p 8000:8000 -e OPENAI_API_KEY=... acp-autogen

# Or K8s
kubectl apply -f autogen-deployment.yaml

# Or Azure Container Apps
az containerapp create --name acp-autogen --image acp-autogen:v1 --target-port 8000
```

### AutoGen + ACP Swarm (200 agents)

```python
from acp.controls.swarm import ACPSwarm

swarm = ACPSwarm("autogen-swarm", global_budget_usd=100, max_concurrent_agents=50)

# Register each AutoGen agent in the swarm
for i in range(200):
    guard = swarm.register_agent(f"autogen-agent-{i}")
    # Each agent gets its own guard with per-agent limits
    # Swarm tracks global budget, concurrency, cross-agent loops

# GroupChat with ACP governance:
# - max_round from ACPConfig
# - is_termination_msg from guard.should_continue()
# - Tool calls wrapped with acp_tool
# - Swarm.pre_tool_call() for global checks
# - guard.pre_tool_call() for per-agent checks
```

---

## What Stays the Same Across ALL Deployments

```python
# This code is IDENTICAL whether you run locally, on Databricks, K8s, or Azure:

from acp import ACPConfig, ACPGuard
config = ACPConfig(agent_name="procurement", ...)
guard = ACPGuard(config)

guard.pre_tool_call("sap_create_po", args={...})
guard.post_tool_call("sap_create_po", result={...}, cost_usd=0.01)

if guard.should_continue():
    # keep going
```

The SDK is deployment-agnostic. You change how you host the agent, not how you govern it.

---

## Quick Deploy: EC2 + Docker Compose

The fastest way to get dashboard + gateway running on AWS:

```bash
# 1. Launch EC2 (t3.medium, Ubuntu 22.04, 30GB EBS)
#    Open ports: 22 (SSH), 3000 (dashboard), 8080 (gateway)

# 2. Install Docker
ssh ubuntu@your-ec2
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker ubuntu
sudo apt install -y docker-compose-plugin
logout && ssh ubuntu@your-ec2  # re-login for docker group

# 3. Clone and deploy
git clone https://github.com/mahi80/ACP_governance_framework-.git
cd ACP_governance_framework-/infra/docker-compose

# 4. Create .env
cat > .env << 'EOF'
ACP_DASHBOARD_SECRET_KEY=your-random-64-char-key
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
OAUTH_REDIRECT_BASE=http://your-ec2-ip:3000
EOF

# 5. Start everything
docker compose up -d

# 6. Verify
curl http://localhost:3000/health   # Dashboard
curl http://localhost:8080/health   # Gateway
```

**Connect agents from anywhere:**

```bash
# On the machine running your agent
pip install acp-sdk httpx

export ACP_DASHBOARD_URL=http://your-ec2-ip:3000
python my_agent.py
# Agent appears in dashboard within 10 seconds
```

---

## Decision Matrix: Which Platform to Use

| Factor | Databricks | LangGraph Container | Kubernetes | Azure Foundry | Copilot Studio | CrewAI | AutoGen |
|--------|-----------|-------------------|------------|---------------|---------------|--------|---------|
| **Best for** | Data + ML agents | Custom agents | 200-agent swarms | Microsoft ecosystem | No-code, Teams | Multi-agent crews | Conversational AI |
| **Who builds** | Data scientists | Developers | DevOps + Dev | Developers | Business analysts | Developers | Researchers |
| **Setup effort** | Low (managed) | Medium | High | Low (managed) | Very Low | Medium | Medium |
| **Scaling** | Auto | Auto (container) | Manual (HPA) | Auto | Auto (managed) | Container-based | Container-based |
| **Monitoring** | MLflow + Lakehouse | Langfuse | Langfuse + Grafana | Foundry + Purview | Copilot Analytics | Langfuse | Langfuse |
| **Teams integration** | No | Webhook | Webhook | Yes | **Native** | Webhook | Webhook |
| **SAP integration** | Spark connector | Direct BAPI | Sidecar proxy | Azure connector | MCP via Gateway | Direct BAPI | Direct BAPI |
| **RLHF** | MLflow eval + Review App | Direct SDK | Direct SDK | Foundry eval | Analytics export | task_callback | UserProxy feedback |
| **ACP integration** | DatabricksAdapter | LangGraphAdapter | ACPGuard + Swarm | AzureAIFoundryAdapter | CopilotStudioAdapter | CrewAIAdapter | acp_tool wrapper |
| **ABG use case** | Analytics, ML agents | Custom procurement | 200-agent swarms | Compliance-heavy | Helpdesk, approvals | Multi-step workflows | Research, experiments |
