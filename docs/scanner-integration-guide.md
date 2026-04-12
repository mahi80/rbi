# ACP Scanner Integration Guide

How to scan a customer's AI agent codebase and integrate ACP governance — automatically or manually.

## Prerequisites

```bash
pip install acp-sdk    # or: pip install -e ./acp-sdk
```

## Option A: Automatic (2 Commands)

### Step 1: Scan the customer codebase

```bash
# Scan and save report
acp-scan /path/to/customer/code -o report.json

# Or run directly:
python acp-sdk/scanners/acp_scanner.py /path/to/customer/code -o report.json
```

The scanner auto-detects the framework (LangGraph, Azure AI, Bedrock, Databricks, Copilot Studio, CrewAI, OpenAI Agents SDK) and outputs a JSON report with:
- `integration_points` — exact file + line where `govern()` should be inserted
- `sdk_requirements` — wrapping strategy, async/sync, node count
- `recommended_config` — agent name, budget, max_iterations, tier

### Step 2: Apply governance

```bash
# Preview changes (safe — no files modified)
acp-apply report.json --dry-run --bu acme --budget 2.0

# Apply for real
acp-apply report.json \
  --bu acme \
  --budget 2.0 \
  --tier TIER_2 \
  --dashboard-url http://20.198.71.19 \
  --api-key sk-acme-acp-2026

# With backup files
acp-apply report.json --backup --bu acme --budget 2.0
```

This automatically:
1. Inserts `from acp import govern` at the top of each file
2. Inserts `govern()` call at the detected integration point
3. Creates `.env.acp` with recommended configuration
4. Adds `acp-sdk` to `requirements.txt` or `pyproject.toml`

### CLI Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--bu` | `default` | Business unit name |
| `--budget` | `3.0` | Cost budget in USD |
| `--tier` | `TIER_2` | Autonomy tier (TIER_1/TIER_2/TIER_3) |
| `--dashboard-url` | — | ACP dashboard URL |
| `--api-key` | — | ACP API key for agent auth |
| `--dry-run` | off | Preview changes without modifying files |
| `--backup` | off | Create .bak copies before modifying |

---

## Option B: Manual (Step by Step)

### Step 1: Run the scanner

```bash
python acp-sdk/scanners/acp_scanner.py /path/to/customer/code -o report.json
```

### Step 2: Read the report

Open `report.json` and look at `integration_points`:

```json
{
  "integration_points": [
    {
      "file": "src/app/graph/builder.py",
      "line": 185,
      "current_code": "compiled = graph.compile(checkpointer=checkpointer)",
      "framework": "langgraph",
      "method": "govern",
      "code_to_add": "from acp import govern\ncompiled = govern(compiled, \"my-app\", bu=\"{{ACP_BU}}\", budget={{ACP_BUDGET}})",
      "insert_after": true
    }
  ]
}
```

### Step 3: Add import

At the top of the file listed in the integration point, add:

```python
from acp import govern
```

### Step 4: Add govern() call

Find the line from `current_code` and add `govern()` after it:

```python
# BEFORE:
compiled = graph.compile(checkpointer=checkpointer)

# AFTER:
compiled = graph.compile(checkpointer=checkpointer)
compiled = govern(compiled, "my-app", bu="acme", budget=2.0)
```

### Step 5: Set environment variables

Create `.env.acp` (or add to your existing `.env` / `docker-compose.yml`):

```bash
ACP_AGENT_NAME=my-app           # from recommended_config.agent_name
ACP_BU=acme                     # your business unit
ACP_BUDGET=2.0                  # from recommended_config.budget
ACP_TIER=TIER_2                 # from recommended_config.tier
ACP_MAX_ITERATIONS=25           # from recommended_config.max_iterations
ACP_DASHBOARD_URL=http://20.198.71.19
ACP_API_KEY=sk-acme-acp-2026
ACP_HEARTBEAT_SEC=10
```

### Step 6: Install SDK

```bash
pip install acp-sdk    # or add to requirements.txt
```

### Step 7: Test

1. Start your app
2. Open the ACP dashboard
3. Verify your agent appears in the Overview page
4. Run a query and check the Audit Log for ALLOWED/BLOCKED events

---

## Understanding the Scanner Report

### integration_points

| Field | Description |
|-------|-------------|
| `file` | Relative path to the source file |
| `line` | Line number of the compilation/creation point |
| `current_code` | The actual code at that line (for validation) |
| `framework` | Detected framework (langgraph, azure, bedrock, etc.) |
| `method` | Integration method — always `govern` |
| `code_to_add` | Template code with `{{ACP_BU}}`/`{{ACP_BUDGET}}` placeholders |
| `insert_after` | Whether to insert after (true) or before (false) the line |

### sdk_requirements

| Field | Description |
|-------|-------------|
| `primary_framework` | The main framework detected |
| `wrapping_strategy` | How ACP wraps the agent internally (e.g., `pregel_node_ainvoke`) |
| `needs_async_wrapper` | Whether async wrapping is needed |
| `node_count` | Number of graph nodes (LangGraph) |
| `tool_count` | Number of tools detected |
| `execution_mode` | sync / async / both |

### recommended_config

| Field | Description |
|-------|-------------|
| `agent_name` | Derived from project directory name |
| `budget` | Recommended cost budget (USD) |
| `max_iterations` | Loop guard limit (node_count + 6, min 15) |
| `tier` | Recommended autonomy tier |

---

## Troubleshooting

**Scanner finds no integration points:**
- The codebase may not use a recognized framework pattern
- Check if `.compile()`, `.create_agent()`, or similar calls exist
- Try the framework-specific scanner (e.g., `scan_langgraph.py`) for more detail

**Code drift warning during apply:**
- The code at the reported line doesn't match `current_code`
- The file was modified after scanning — re-run the scanner: `acp-scan /path -o report.json`

**Already governed warning:**
- The file already contains `govern(` — the tool skips to prevent double-wrapping
- If you need to re-apply, remove the existing `govern()` call first

**Agent not appearing in dashboard:**
- Check `ACP_DASHBOARD_URL` is set and reachable
- Check `ACP_API_KEY` matches the dashboard's expected key
- Check application logs for ACP registration errors

---

## AEGIS Vulnerability Scanner (Onboarding Portal)

When agents are submitted through the **self-service onboarding portal**, both the ACP governance scanner and the AEGIS vulnerability scanner (`mahi80/antivirus`) run automatically against the provided repository URL.

**How it works:**
1. BU Head submits an agent onboarding request with a Git repo URL
2. ACP governance scanner detects the framework and generates integration points
3. AEGIS vulnerability scanner runs 4 modules: Custom AST, Agent Intent, Compromised Packages (1594 CVE entries from `vuln_db.json`), Token Exfiltration
4. A PDF vulnerability report is generated and attached to the request
5. BU Head reviews and approves (Level 1)
6. CIO reviews the vulnerability report and governance scan, then approves (Level 2)
7. Agent is registered and config template is created

The vulnerability report is visible to both BU Head and CIO in the onboarding portal approval screens.

---

## Example: Jindal Stainless Integration

```bash
# 1. Scan Jindal's NL2SPARQL pipeline
acp-scan clients/jindal/ -o jindal_report.json

# 2. Apply with Jindal-specific config
acp-apply jindal_report.json \
  --bu jindal \
  --budget 3.0 \
  --dashboard-url http://20.198.71.19 \
  --api-key sk-jindal-acp-2026

# Result: govern() inserted at builder.py line 185
# All 19 LangGraph nodes now governed by 24 ACP controls
```
