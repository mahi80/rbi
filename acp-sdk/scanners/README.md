# ACP Agent Framework Scanners

Scan any AI agent codebase, auto-detect the framework, and generate/apply ACP governance integration.

## Quick Start

```bash
# Install
pip install -e ./acp-sdk

# Step 1: Scan a codebase (auto-detect framework)
acp-scan /path/to/client/code -o report.json

# Step 2: Preview changes (safe — no files modified)
acp-apply report.json --dry-run --bu acme --budget 2.0

# Step 3: Apply governance automatically
acp-apply report.json \
  --bu acme \
  --budget 2.0 \
  --tier TIER_2 \
  --dashboard-url http://20.198.71.19 \
  --api-key sk-acme-acp-2026
```

Or run directly without installing:

```bash
python acp-sdk/scanners/acp_scanner.py /path/to/code -o report.json
python acp-sdk/scanners/acp_apply.py report.json --bu acme --budget 2.0
```

## What the Scanner Does

1. Walks all `.py` and `.json` files in the target directory
2. Uses AST parsing to detect AI framework patterns (imports, class defs, compilations, tool defs)
3. Identifies the **primary framework** and **integration points** (exact file + line)
4. Outputs a JSON report with:
   - `integration_points` — where to insert `govern()`
   - `sdk_requirements` — wrapping strategy, async/sync, node/tool counts
   - `recommended_config` — agent name, budget, max_iterations, tier
   - `agents` — detected agent definitions

## What the Apply Tool Does

1. Reads the scanner JSON report
2. Inserts `govern()` call at each integration point (with proper indentation)
3. Adds `from acp import govern` import to each modified file
4. Generates `.env.acp` with recommended configuration
5. Adds `acp-sdk` to `requirements.txt` or `pyproject.toml`
6. Auto-registers discovered agents with the ACP dashboard

## Supported Frameworks

| Framework | Scanner File | Detects |
|-----------|-------------|---------|
| **All** (universal) | `acp_scanner.py` | Auto-detects framework, generates integration report |
| LangGraph | `scan_langgraph.py` | StateGraph, `.compile()`, nodes, edges, prebuilt agents |
| Azure AI Foundry | `scan_azure_agent.py` | AIProjectClient, `.create_agent()`, FunctionTool, polling |
| AWS Bedrock / Strands | `scan_aws_bedrock.py` | Strands Agent(), `@tool`, boto3, `serve_a2a()` |
| Databricks Mosaic AI | `scan_databricks.py` | ChatAgent, `mlflow.log_model()`, Unity Catalog, deploy |
| Copilot Studio | `scan_copilot_studio.py` | Topics JSON/YAML, Bot Framework, Power Automate flows |
| CrewAI | `acp_scanner.py` | Crew(), Agent() definitions |
| OpenAI Agents SDK | `acp_scanner.py` | openai.agents patterns |

## Scanner CLI Flags

```
acp-scan /path/to/project [-o OUTPUT_FILE] [--diff PREVIOUS_REPORT]

  /path/to/project     Directory to scan (required)
  -o OUTPUT_FILE       Save JSON report to file
  --diff PREV.json     Compare with previous scan (show changes)
```

## Apply CLI Flags

```
acp-apply report.json [OPTIONS]

  report.json          Scanner JSON report (required)
  --bu NAME            Business unit name (default: "default")
  --budget AMOUNT      Cost budget in USD (default: 3.0)
  --tier TIER          Autonomy tier: TIER_1/TIER_2/TIER_3 (default: TIER_2)
  --dashboard-url URL  ACP dashboard URL (enables auto-registration)
  --api-key KEY        ACP API key for dashboard auth
  --dry-run            Preview changes without modifying files
  --backup             Create .bak files before modifying
```

## Scanner Output Format

```json
{
  "scan_version": "1.0.0",
  "project_root": "/path/to/project",
  "frameworks_detected": ["langgraph"],
  "primary_framework": "langgraph",
  "integration_points": [
    {
      "file": "src/app/graph/builder.py",
      "line": 185,
      "current_code": "compiled = graph.compile(checkpointer=checkpointer)",
      "framework": "langgraph",
      "method": "govern",
      "code_to_add": "from acp import govern\ncompiled = govern(compiled, ...)",
      "insert_after": true
    }
  ],
  "sdk_requirements": {
    "primary_framework": "langgraph",
    "wrapping_strategy": "pregel_node_ainvoke",
    "needs_async_wrapper": true,
    "node_count": 19,
    "tool_count": 5,
    "execution_mode": "async"
  },
  "recommended_config": {
    "agent_name": "my-project",
    "budget": 3.0,
    "max_iterations": 25,
    "tier": "TIER_2"
  }
}
```

## Wrapping Strategies

The scanner determines the best wrapping strategy for `govern()`:

| Strategy | When Used | Framework |
|----------|-----------|-----------|
| `pregel_node_ainvoke` | Async LangGraph graph | LangGraph |
| `pregel_node_invoke` | Sync LangGraph graph | LangGraph |
| `tool_node_func` | LangGraph with ToolNode | LangGraph |
| `tool_func_wrapper` | Tool wrapping | CrewAI, Bedrock |
| `function_tool_wrapper` | FunctionTool wrapping | Azure AI |
| `mlflow_model_wrapper` | Before mlflow.log_model | Databricks |
| `on_invoke_tool_async` | Async tool invocation | OpenAI Agents |
| `generic_tool_scan` | Fallback | Unknown |

## Example: Scanning Jindal

```bash
# Scan Jindal's NL2SPARQL pipeline
acp-scan clients/jindal/ -o jindal_report.json

# Output:
#   Framework: LangGraph
#   Strategy: pregel_node_ainvoke
#   Nodes: 19, Tools: 5
#   Integration point: src/app/graph/builder.py:185

# Apply with Jindal config
acp-apply jindal_report.json \
  --bu jindal \
  --budget 3.0 \
  --dashboard-url http://20.198.71.19 \
  --api-key sk-jindal-acp-2026

# Result:
#   [+] govern() inserted at builder.py:186
#   [+] import added
#   [+] .env.acp created
#   [+] acp-sdk added to requirements.txt
#   [+] jindal-nlsparql agent registered in dashboard
```

## File Structure

```
scanners/
  __init__.py              Package init
  acp_scanner.py           Universal scanner (710 lines) — all frameworks
  acp_apply.py             Auto-apply tool (400 lines) — govern + register
  scan_langgraph.py        LangGraph-specific scanner (527 lines)
  scan_azure_agent.py      Azure AI Foundry scanner (539 lines)
  scan_aws_bedrock.py      AWS Bedrock/Strands scanner (565 lines)
  scan_databricks.py       Databricks Mosaic AI scanner (571 lines)
  scan_copilot_studio.py   Copilot Studio scanner (663 lines)
  README.md                This file
```

## Full Guide

See [Scanner Integration Guide](../../docs/scanner-integration-guide.md) for the complete onboarding playbook (auto + manual).


## Agent skills and plugins (`acp-scan-skills`)

Agent skills (Claude Code, Codex CLI, Gemini CLI, Cursor) run with the developer's privileges. `acp-scan-skills`
finds every skill (`SKILL.md`) and plugin (`.claude-plugin/plugin.json`) under a path and scans each with
[SkillSpector](https://github.com/NVIDIA/skillspector) (NVIDIA, Apache-2.0).

```bash
pip install "git+https://github.com/NVIDIA/skillspector"     # optional tool; not bundled with acp-sdk
acp-scan-skills .                          # scan every skill in the project
acp-scan-skills . --fail-on CAUTION        # CI gate: exit 1 on CAUTION or worse
acp-scan . --skills -o report.json         # add the results to the project report
```

| Exit code | Meaning |
|---|---|
| 0 | Nothing at or above `--fail-on` (default `DO_NOT_INSTALL`) |
| 1 | At least one skill is at or above it |
| 2 | A skill could not be scanned — tool missing, crash, timeout. Never treated as a pass |

- Runs offline by default (`--no-llm`). `--llm` turns on SkillSpector's model review, which sends file content
  to whatever provider SkillSpector is configured with.
- `ACP_SKILLSPECTOR_BIN` points at the executable when it is not on `PATH`.
- The report keeps each issue's id, category, pattern, severity, file and line. The matched text is dropped.
- To act on a verdict at runtime: `MCPServerTrust.set_scan_verdict(mcp_url, "DO_NOT_INSTALL")` blocks that MCP
  server for every agent.
- Static analysis only: it reads the skill, it does not watch it run. Runtime behaviour is what ACP's controls
  are for.
