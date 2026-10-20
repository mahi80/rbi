# Scope D — Final Audit Report

**Sessions 8, 9, 10 (April 15, 2026) — ACP scanner + apply end-to-end
verification across every supported framework.**

Scope D was the 3-session hardening effort to prove that
`scanners/acp_apply.py` + `scanners/acp_scanner.py` (the code path
invoked by the dashboard onboarding flow when a CIO clicks "approve")
actually produces valid, deployable governance integration for every
framework ACP claims to support. The effort was prompted by a
Session 7 audit that surfaced 6 real bugs on even the LangGraph
path. This document is the final state.

## Verifier result — 8 of 8 Python frameworks PASS

The reusable verifier at `scripts/verify_acp_integration.py` runs the
full `scanner → apply → runtime` pipeline against a built-in fixture
for each supported framework. Run it yourself:

```bash
for fw in langgraph azure_agent bedrock databricks copilot mcp crewai openai_agents; do
  python scripts/verify_acp_integration.py --fixture-only --framework $fw
done
```

### Pass matrix

| # | Framework | Primary integration point | Scanner | Apply | Runtime (32 ctrls) | Overall |
|---|---|---|---|---|---|---|
| 1 | **LangGraph Supervisor** | `create_react_agent` + `create_supervisor` + `.compile()` | PASS | PASS | PASS | **PASS** |
| 2 | **Azure AI Agent Service** | `AIProjectClient.create_agent` + `create_and_process_run` | PASS | PASS | PASS | **PASS** |
| 3 | **AWS Bedrock / Strands** | `Agent(model=…, tools=[…])` class instantiation | PASS | PASS | PASS | **PASS** |
| 4 | **Databricks Mosaic / MLflow** | `ChatAgent` subclass + `agent = MyAgent()` instantiation | PASS | PASS | PASS | **PASS** |
| 5 | **Microsoft Copilot Studio** | `ActivityHandler` subclass + `bot = MyBot()` instantiation | PASS | PASS | PASS | **PASS** |
| 6 | **MCP (Model Context Protocol)** | `FastMCP("name")` / `Server("name")` class instantiation | PASS | PASS | PASS | **PASS** |
| 7 | **CrewAI** | `Crew(agents=[…], tasks=[…])` class instantiation | PASS | PASS | PASS | **PASS** |
| 8 | **OpenAI Agents SDK** | `Agent(name=…, instructions=…, tools=[…])` class instantiation | PASS | PASS | PASS | **PASS** |

Each PASS cell means:
- **Scanner**: `UniversalScanner` detects the framework from imports, finds the correct integration point(s), generates valid `code_to_add` for each one, and does not raise false positives for other frameworks on the same file.
- **Apply**: `apply_report` inserts `govern()` calls at the correct line numbers, produces syntactically valid Python (`ast.parse` succeeds on the output), writes `.env.acp`, patches `requirements.txt`, patches the Dockerfile, and generates the 4 K8s manifests (namespace, configmap, deployment, service). No dead code is left inside function bodies.
- **Runtime**: after apply, calling `govern()` with `ACP_ENABLE_ALL_CONTROLS=true` activates **32 `_Control` classes** (the total across Q1–Q35; Q6, Q20, Q25, Q26, Q27 were reserved empty Q slots at the time of this audit). *Superseded:* v59.6 wired Q20/Q25/Q26/Q27/Q36 into `ACPGuard` — all 36 slots are active; Q26 = `DataResidencyGuard`.

### Pytest count

`acp-sdk/tests/test_acp_apply.py` has 19 dedicated end-to-end tests:

- **3 original P4 tests** (Session 7): dry-run, full apply, idempotency
- **4 Session 8 regression tests**: multi-IP wraps, Dockerfile no-install-layer, Dockerfile existing install, 32 control classes
- **4 Session 9 framework tests**: Azure, Bedrock, Databricks, Copilot
- **3 Session 10 framework tests**: MCP, CrewAI, OpenAI Agents SDK
- **5 Session 10 Terraform tests**: Lambda with env, Lambda without env, idempotent, mixed resources, scan_terraform detection

Full acp-sdk pytest: **187 passed**, 2 pre-existing cost warnings, ~0.6s.

## Infrastructure — Terraform support

Session 10 added `acp-sdk/scanners/scan_terraform.py` (regex-based HCL
scanner) and `patch_terraform()` in `acp-sdk/scanners/acp_apply.py`.

### Terraform resource coverage

| Resource type | Scanner detects | Patcher injects ACP env | Notes |
|---|---|---|---|
| `aws_lambda_function` | YES | **YES** | Adds ACP_* keys to existing `environment { variables = {} }` block, or creates the block if missing. Idempotent. |
| `google_cloud_run_v2_service` | YES | NO (detected only) | Flagged in scanner output. Operator must add ACP env vars via ConfigMap/Secret module reference. |
| `google_cloud_run_service` (v1) | YES | NO (detected only) | Same — legacy v1, patch manually. |
| `azurerm_container_app` | YES | NO (detected only) | Same — template.container.env is a repeated block; safe automated patching needs a full HCL parser, deferred. |
| `aws_ecs_task_definition` | YES | NO (detected only) | `container_definitions` is a JSON-encoded string inside HCL — scanner flags it and reports `safe_to_patch=False` so operators know to handle it manually. |

The Terraform scanner and patcher are wired into `apply_report` as
Step 7, run automatically alongside the Dockerfile patch and K8s
manifest generation. For clients using Kubernetes (the majority), the
ConfigMap generated at Step 6 already carries all the ACP env vars,
so Cloud Run / Container Apps / ECS typically don't need extra
Terraform patching — they reference the ConfigMap or a Secret that
`patch_terraform` does not have to touch.

### Known Terraform limitations

1. The scanner is **regex-based**, not a full HCL parser. Deeply
   nested modules, dynamic blocks, and `for_each` expressions may be
   missed. Always review the scanner output on a real module before
   running `acp_apply` non-dry-run.
2. Cloud Run / Container Apps / ECS patching is **queued for a future
   session**. The scanner reports them so operators at least know
   what's there; the patcher leaves them alone.
3. `kubernetes_deployment` resources are detected and flagged as
   "prefer patching k8s/deployment.yaml instead". The scanner does
   not rewrite them.

## Bug fixes landed across Scope D

This is the full list of bugs the three Scope D sessions fixed.

### Session 8 (`feat/acp-apply-hardening`, merged at `a2029fa`)

1. **`file_already_governed` over-skip** — multi-agent files (LangGraph Supervisor, CrewAI, Autogen, etc.) only wrapped the first integration point and silently dropped the rest. Replaced with per-point `integration_point_already_wrapped()` + a new `apply_file_integration_points()` that processes each file atomically, bottom-up, with a single import insertion.
2. **Bedrock `.run()` false positive v1** — `return agent.run(query)` inside a function body generated dead-code `agent = govern(agent, …)` after the return. Session 8 added a bedrock-specific filter; Session 9 later generalized this into a universal import gate.
3. **Dockerfile no-install-layer gap** — `patch_dockerfile` added `ENV ACP_*` but relied on the client's existing `RUN pip install`. Distroless / multi-stage / poetry / uv Dockerfiles never got acp-sdk into the image. Added `_dockerfile_has_install_layer()` detection + injection of an explicit `RUN pip install acp-sdk` when none is found.
4. **Windows cp1252 stdout crash** — `acp_scanner.py` and `acp_apply.py` both printed box-drawing Unicode (`─`, `→`, `—`) and crashed on Windows cp1252 terminals. Module-level `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` added at import time covers CLI, programmatic calls from the onboarding flow, and pytest.
5. **`_ToolPermissionControl` dormant under `ACP_ENABLE_ALL_CONTROLS=true`** — `govern.py` forgot to pass `tool_permissions=ToolPermissionConfig(default_deny=_enable_all)`. Q30 was defined in `guard.py:1943` but never instantiated. Active classes: 31 → **32**.

### Session 9 (`feat/multi-framework-verify`, merged at `e0ff8bb`)

6. **Universal import gate** in `UniversalVisitor.visit_Call`. Before flagging any call as a framework integration point, require the framework to already be in `self.detected_frameworks` from an earlier import. Kills cross-framework false positives uniformly (crewai / openai_agents / evoagentx matching on generic verbs like `run` / `execute` / `compile` / `predict`).
7. **Bedrock `.run()` → invocation** — the method call is never the right wrapping point; the `Agent(...)` instantiation is. Generalized fix.
8. **Bedrock `Agent(...)` → compilation** — added as a real integration point so module-level `agent = Agent(...)` gets wrapped cleanly.
9. **Databricks subclass tracking** in `visit_ClassDef` + `visit_Call` — `class MyAgent(ChatAgent):` + `agent = MyAgent()` is now the integration point. MLflow `log_model`/`save_model`/`load_model`/`set_model` demoted to invocation (wrapping them previously produced malformed `mlflow.pyfunc.log_model(artifact_path = govern(...))` because the scanner couldn't extract a sensible LHS identifier).
10. **Copilot Python Bot Framework subclass tracking** — `class MyBot(ActivityHandler):` + `bot = MyBot()` is now detected by the universal scanner. Previously returned 0 integration points, forcing operators to use `scan_copilot_studio.py` directly. YAML topic files still require the dedicated scanner (they are fundamentally not Python and `govern()` cannot be inserted into YAML).
11. **Dead-code guard in `apply_file_integration_points`** — refuses to insert govern() calls immediately after `return`/`raise`/`yield`/`break`/`continue`. Emits a `[!]` warning change status. Prevents unreachable code.

### Session 10 (`feat/scope-d-completion`, this session)

12. **Remove class-name-based framework detection** in `visit_ImportFrom`. The class-name path caused cross-framework false positives where `Agent` (shared by bedrock, crewai, openai_agents) imported from `strands` would set `detected_frameworks = {bedrock, crewai, openai_agents}`. Detection now flows exclusively from the imported MODULE path.
13. **MCP `FastMCP` / `Server` / `MCPServer`** added to `FRAMEWORK_CALLS` as compilation. `call_tool` / `list_tools` / `mount` demoted to invocation (they are runtime actions, not integration points).
14. **CrewAI `Crew(...)`** added to `FRAMEWORK_CALLS` as compilation. `kickoff` / `execute_task` are invocations.
15. **OpenAI Agents SDK `Agent(...)`** added to `FRAMEWORK_CALLS` as compilation. New framework entry.
16. **Hardcoded `code_to_add` templates** in `acp_scanner._generate_govern_call` replaced with LHS extraction from `current_code`. MCP was generating `result = govern(result, …)` (undefined `result`), CrewAI was hardcoding `crew` even when the client named its variable differently. Now every framework extracts the actual LHS identifier and uses it.
17. **Terraform support** — new `scan_terraform.py` + `patch_terraform()` in `acp_apply.py`, wired into `apply_report` as Step 7. See the Terraform section above.
18. **Doc reconciliation — 42 files updated** (across Sessions 8 + 10) — "35 controls" → "32 active controls" everywhere except the 3 intentional references (SESSION_HANDOFF.md's grep command, `docs/acp-35-controls.md`'s disclaimer header, `scripts/banking_demo_agent.py`'s "35 banking scenarios" unrelated string).

## Control count — final answer

| Metric | Count | Notes |
|---|---|---|
| `_Control` subclasses defined in `guard.py` | **32** | Canonical source of truth. |
| Active under `govern()` + `ACP_ENABLE_ALL_CONTROLS=true` | **32** | `_init_controls()` instantiates every class when enable flags are on. Q30 (`_ToolPermissionControl`) was added in Session 8. |
| Q-slots in the architecture doc | **35** | Q1 through Q35. Five slots (Q6, Q20, Q25, Q26, Q27) were reserved at the time of this audit. *Superseded by v59.6 — all Q1–Q36 active.* |
| Controls reported by `get_controls_status()` keys | **~55** | 32 control-class entries plus ~23 aggregate data fields (`tracing`, `quality`, `drift`, `compliance`, `sla`, …). |

The "35 controls" marketing number has been reconciled across 42
files (top-level README, CLAUDE.md, docs/, deploy/, helm, frontend
UI, SDK docstrings, scanner templates, demo scripts) to **"32 active
controls (Q1–Q35 with 5 reserved slots)"**.

## Open work — what Scope D did NOT do

The following are explicitly out of scope for Scope D and remain as
future work:

- **YAML-based Copilot Studio topic files**. `scan_copilot_studio.py`
  already handles the YAML / JSON topic path, but `acp_apply.py` cannot
  inject `govern()` into YAML. The wrapping strategy for topics is
  `copilot_topic_import`, a manual operator action (import an ACP
  governance topic JSON into the client's Copilot Studio workspace).
- **Full HCL parser** for Terraform. `scan_terraform.py` uses regex,
  which is enough for flat single-file modules but not for modules
  that use `for_each`, nested modules, or dynamic blocks.
- **Cloud Run / Container Apps / ECS env var injection** via
  Terraform. Detected but not patched this release. Operators should
  add ACP env vars via the ConfigMap / Secret module that their
  deployment already references.
- **Ruby / Go / TypeScript agents**. Scope D is Python-only. ACP's
  strategy for non-Python agents is an MCP gateway — the client's
  MCP server runs Python, and the non-Python agent talks to it.
- **A2A protocol adapter** — `scan_aws_bedrock.py` detects `serve_a2a`
  for bedrock, but the universal scanner's `a2a` framework entries
  are untested. No A2A fixture in Session 9 or 10.

## How to re-verify

One command per framework:

```bash
for fw in langgraph azure_agent bedrock databricks copilot mcp crewai openai_agents; do
  python scripts/verify_acp_integration.py --fixture-only --framework $fw
done
```

All 8 frameworks should print `PASS — integration is expected to work
end-to-end.` Failing exit code (1) means something regressed.

Full pytest:

```bash
cd acp-sdk && python -m pytest tests/ -v
```

Expected: **187 passed**, 2 pre-existing cost warnings.

---

*Scope D complete 2026-04-15 across Sessions 8–10. Owner: Mahendra
(kmsb80@gmail.com). Verifier: `scripts/verify_acp_integration.py`.
Ground truth: `acp-sdk/acp/guard.py::_init_controls`, `acp-sdk/scanners/acp_scanner.py::UniversalVisitor`.*
