# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-15 (Session 10 — Scope D COMPLETE) | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status |
|--------|--------|
| **`main`** | Session 6-9 merged (e0ff8bb). 179 pytest. 5/8 frameworks verified. |
| **`feat/scope-d-completion`** | Session 10 in progress. 3 commits, +8 tests (179→187), **8/8 frameworks PASS** + Terraform, full doc polish, Scope D audit report. Ready to merge once reviewed. |
| **`feat/multi-framework-verify`** | Merged into main (Session 9). Safe to delete. |
| **`feat/acp-apply-hardening`** | Merged into main (Session 8). Safe to delete. |
| **`feat/governance-map`** | Merged into main (Session 7). Safe to delete. |
| **`feat/evolution-ui`** | main + evolution engine (needs rebase). |

---

## Scope D COMPLETE — Full audit summary

**Sessions 8, 9, 10 shipped.** User's original directive ("Scope D, 2-3 sessions, fully complete") delivered on time, 3 sessions, 18 bug fixes, 8 Python frameworks + Terraform all verified end-to-end. Full audit at **`docs/scope-d-audit.md`** (link it into CLAUDE.md if you want it in-context for future sessions).

### Final framework coverage — 8/8 PASS

| Framework | Verifier | Scanner integration point | Pytest |
|---|---|---|---|
| **LangGraph Supervisor** | PASS 7/0/0 | `create_react_agent` + `create_supervisor` + `.compile()` | ✅ |
| **Azure AI Agent Service** | PASS 7/0/0 | `AIProjectClient.create_agent` + `create_and_process_run` | ✅ |
| **AWS Bedrock / Strands** | PASS 7/0/0 | `Agent(model=…, tools=[…])` class instantiation | ✅ |
| **Databricks Mosaic / MLflow** | PASS 7/0/0 | `ChatAgent` subclass + `agent = MyAgent()` instantiation | ✅ |
| **Microsoft Copilot Studio** | PASS 7/0/0 | `ActivityHandler` subclass + `bot = MyBot()` instantiation | ✅ |
| **MCP** | PASS 7/0/0 | `FastMCP("name")` / `Server("name")` class instantiation | ✅ |
| **CrewAI** | PASS 7/0/0 | `Crew(agents=[…], tasks=[…])` class instantiation | ✅ |
| **OpenAI Agents SDK** | PASS 7/0/0 | `Agent(name=…, instructions=…, tools=[…])` class instantiation | ✅ |

### Terraform coverage (Session 10 new)

| Resource type | Scanner | Patcher | Notes |
|---|---|---|---|
| `aws_lambda_function` | ✅ | ✅ | ACP_* injected into `environment.variables`, idempotent |
| `google_cloud_run_v2_service` | ✅ | ⚠️ detect only | Use ConfigMap/Secret module instead |
| `google_cloud_run_service` (v1) | ✅ | ⚠️ detect only | Legacy, manual |
| `azurerm_container_app` | ✅ | ⚠️ detect only | Dynamic blocks, needs HCL parser |
| `aws_ecs_task_definition` | ✅ | ⚠️ detect only | `container_definitions` is JSON-in-HCL |

Wired into `apply_report` as Step 7 alongside Dockerfile and K8s manifest generation.

### Test state after Scope D

```
cd acp-sdk && python -m pytest tests/ -v
→ 187 passed, 2 pre-existing cost warnings in ~0.6s

for fw in langgraph azure_agent bedrock databricks copilot mcp crewai openai_agents; do
  python scripts/verify_acp_integration.py --fixture-only --framework $fw
done
→ 8/8 PASS
```

### Control count — final answer

| Metric | Count |
|---|---|
| `_Control` subclasses defined in `guard.py` | **32** |
| Active under `govern()` + `ACP_ENABLE_ALL_CONTROLS=true` | **32** |
| Q-slots in the architecture (Q6, Q20, Q25, Q26, Q27 reserved empty) | **35** |
| Aggregate keys in `get_controls_status()` | **~55** |

**"35 controls" reconciled to "32 active controls (Q1–Q35 with 5 reserved slots)"** across **42 files** (README, CLAUDE.md, SDK docstrings, scanner templates, frontend UI, Helm chart, migration comments, client demo scripts, PDF generator, enterprise deployment docs). Only 3 intentional references remain: `SESSION_HANDOFF.md` grep cmd, `docs/acp-35-controls.md` disclaimer, `scripts/banking_demo_agent.py` unrelated "banking scenarios".

---

## What Was Built (Session 10 — April 15, 2026)

**Scope D step 3 of 3 — closeout.** Added MCP, CrewAI, OpenAI Agents SDK fixtures; new `scan_terraform.py` scanner + `patch_terraform()` in `acp_apply.py`; doc polish sweep (42 files); final audit report.

### Session 10 commits (branch `feat/scope-d-completion`)

Commit **`da3cfb4`** — `feat(scope-d): MCP + CrewAI + OpenAI + Terraform + remove class-name FP gate`
- Removed class-name-based framework detection from `visit_ImportFrom` (imports only now — unambiguous).
- MCP: `FastMCP`/`Server`/`MCPServer` → compilation, demoted `call_tool`/`list_tools`/`mount` to invocation.
- CrewAI: `Crew(...)` → compilation, demoted `kickoff` to invocation.
- OpenAI Agents: new FRAMEWORK_CALLS entry with `Agent(...)` → compilation.
- Replaced hardcoded `code_to_add` templates (MCP was using `result = govern(result, ...)` with undefined `result`; CrewAI was hardcoding `crew`). All frameworks now extract LHS from `current_code`.
- New `acp-sdk/scanners/scan_terraform.py` — regex-based HCL scanner for 5 resource types.
- New `patch_terraform()` in `acp_apply.py` — injects ACP env vars into `aws_lambda_function` environment blocks, idempotent, creates the block if missing.
- Wired into `apply_report` as Step 7.
- `BUILTIN_FIXTURES` grew 5 → 8 (added mcp, crewai, openai_agents fixtures with realistic imports + Dockerfile).
- +3 framework tests + 5 Terraform tests (179 → 187 pytest, 0 regressions).

Commit **`ba82e5b`** — `docs: reconcile 35 -> 32 across 42 files + Scope D audit report`
- 42 files touched via two batched replacement passes.
- New `docs/scope-d-audit.md` — authoritative final audit with framework pass matrix, Terraform coverage, full list of 18 Scope D bug fixes across Sessions 8–10, known out-of-scope items, and how-to-verify commands.

---

## What Was Built (Session 9 — April 15, 2026, earlier)

**Scope D step 2 of 3: multi-framework verification.** Session 8 hardened the LangGraph apply path. Session 9 extends verifier coverage + scanner detection to 4 more major frameworks and fixes framework-specific bugs as found. Now 5 of the 8 target frameworks are verified end-to-end.

### Framework coverage after Session 9

| Framework | Verifier status | Scanner strategy | Notes |
|---|---|---|---|
| **LangGraph / Supervisor** | PASS 7/0/0 | `create_react_agent` + `create_supervisor` + `.compile()` matched as calls | Session 8 baseline, unchanged. |
| **Azure AI Agent Service** | PASS 7/0/0 | `AIProjectClient.create_agent` + `create_and_process_run` matched as calls | 2 IPs per fixture, exercises multi-IP apply. |
| **AWS Bedrock / Strands** | PASS 7/0/0 | `Agent(...)` class call matched as compilation | `.run()` demoted to invocation (Session 9 fix). No more dead-code-after-return. |
| **Databricks Mosaic / MLflow** | PASS 7/0/0 | `ChatAgent`/`ResponsesAgent` subclass + `agent = MyAgent()` instantiation (tracked in `visit_ClassDef` + `visit_Call`) | MLflow `log_model`/`save_model`/etc demoted to invocation (Session 9 fix). No more malformed `mlflow.pyfunc.log_model(artifact_path = govern(...))`. |
| **Microsoft Copilot Studio** | PASS 7/0/0 | `ActivityHandler`/`TeamsActivityHandler`/`DialogBot`/`DialogAndWelcomeBot` subclass + `bot = MyBot()` instantiation | New in Session 9. Python Bot Framework path only; YAML topic files still require dedicated `scan_copilot_studio.py`. |
| **MCP** | not tested | `mcp` imports + `call_tool` matched as compilation | Queued for Session 10 fixture + test. |
| **CrewAI** | not tested | `Crew`, `Agent`, `Task`, `kickoff()` | Queued for Session 10. |
| **OpenAI Agents SDK** | not tested | no dedicated scanner, generic fallback | Queued for Session 10. |
| **Terraform / IaC** | not supported | no scanner exists | Queued for Session 10 (`scan_terraform.py`). |

### Session 9 fixes landed (branch `feat/multi-framework-verify`)

Commit **b22181a** — `fix(scanner): universal import gate + per-framework integration points`

1. **Universal import gate in `UniversalVisitor.visit_Call`** — Before flagging any call as a framework integration point, require the framework to already be in `self.detected_frameworks` from an earlier Import/ImportFrom. Kills `crewai`/`openai_agents`/`evoagentx` cross-framework false positives on clean bedrock/LangGraph files. Replaces the Session 8 bedrock-specific `.run()` filter with a uniform rule. Detection happens exclusively in `visit_Import`/`visit_ImportFrom`/`visit_ClassDef`, not from call matches.
2. **Bedrock `.run()` → invocation** — was generating dead-code govern wraps after `return agent.run(query)` inside function bodies.
3. **Bedrock `Agent(...)` → compilation** — the real integration point at module scope. Now `agent = Agent(…)` gets wrapped cleanly.
4. **Databricks subclass tracking** (`visit_ClassDef` + `visit_Call`) — `class MyAgent(ChatAgent):` + `agent = MyAgent()` is now the integration point. MLflow `log_model`/`save_model`/`load_model`/`set_model` demoted to invocation; they have no sensible LHS identifier to wrap and previously produced syntactically-invalid `mlflow.pyfunc.log_model(artifact_path = govern(...))`.
5. **Copilot Python Bot Framework subclass tracking** (`visit_ClassDef` + `visit_Call`) — `class MyBot(ActivityHandler):` + `bot = MyBot()` is now detected by the universal scanner. Previously returned 0 integration points, forcing operators to use `scan_copilot_studio.py` directly.
6. **Dead-code guard in `apply_file_integration_points`** — Refuses to insert govern() calls immediately after `return`/`raise`/`yield`/`break`/`continue`. Emits a `[!]` warning change status instead. Prevents generating unreachable code when a real integration point happens to have a variant call inside a function body.

Commit **3a6eb98** — `feat(verifier): --framework flag + 4 new framework fixtures + E2E tests`

- `scripts/verify_acp_integration.py` refactored from a single LangGraph fixture to a `BUILTIN_FIXTURES` dict keyed by framework name.
- New CLI flag: `--framework {langgraph|azure_agent|bedrock|databricks|copilot}`. Fixtures stay inline (no separate files under `tests/fixtures/`) so the verifier stays a drop-in single-file tool.
- Removed the stale Session 8 `agent = govern(agent)` warning — now obsolete given the scanner's import gate.
- `acp-sdk/tests/test_acp_apply.py` gained 4 new framework regression tests (one per new framework), driven by in-process `UniversalScanner` + `apply_report` calls for speed and hermeticity.

### Test state after Session 9

```
cd acp-sdk && python -m pytest tests/ -v
→ 179 passed, 2 warnings in ~0.5s (was 175 at end of Session 8)

for fw in langgraph azure_agent bedrock databricks copilot; do
  python scripts/verify_acp_integration.py --fixture-only --framework $fw
done
→ 5/5 PASS, 7 checks each, 0 warnings
```

### What I explicitly did NOT do this session

- **Merge `feat/multi-framework-verify` to main** — branch is sitting for user review.
- **Deploy anything**. Same as Sessions 7/8: shared-system actions need sign-off.
- **MCP, CrewAI, OpenAI Agents SDK fixtures** — queued for Session 10.
- **Terraform / IaC scanner** — queued for Session 10.
- **Doc sweep of the ~25 remaining "32 active controls" mentions** — queued for Session 10 polish.
- **Perfect Copilot YAML topic support** — the Python Bot Framework path now works, but YAML topic files (`.pva.yaml`, topic JSON) still require the dedicated `scan_copilot_studio.py`. The universal scanner + `acp_apply` cannot insert govern() into YAML. This is documented as a hard limit in the Copilot fixture docstring and the verifier output.

---

## What Was Built (Session 8 — April 15, 2026, earlier)

**Scope D hardening — step 1 of 3.** User committed to "2-3 sessions, fully complete" after the Session 7 audit surfaced 6 real gaps in the LangGraph apply path. Session 8 closed the code gaps on LangGraph; Sessions 9 and 10 extend to the other frameworks + Terraform.

### Bug fixes landed (branch `feat/acp-apply-hardening`)

Commit **1840157** — `fix(acp_apply): multi-IP drift, bedrock run() FP, Dockerfile install, UTF-8, +32 controls`
1. **`file_already_governed` over-skip** — Multi-agent files (LangGraph Supervisor, CrewAI, etc.) only wrapped the first integration point and silently dropped the rest. Replaced with per-point `integration_point_already_wrapped()` + a new `apply_file_integration_points()` that batches all IPs per file, processes bottom-up so earlier insertions don't shift later targets, and injects the `from acp import govern` import once at the end. Old `apply_integration_point` kept for single-IP back-compat.
2. **Bedrock `.run()` false positive** — bare `run(q)` in LangGraph clients was matched as `bedrock .run()` and generated `agent = govern(agent, …)` where `agent` was undefined. Scanner now requires `isinstance(node.func, ast.Attribute)` AND `bedrock` in `detected_frameworks` before matching.
3. **Dockerfile no-install-layer gap** — `patch_dockerfile` now detects pip/poetry/uv/pipenv/conda install commands. If none is found (distroless, multi-stage venv copy, etc.) it injects an explicit `RUN pip install --no-cache-dir acp-sdk` before `CMD`, alongside the existing ENV block.
4. **Windows cp1252 crash** — module-level `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` in both `acp_scanner.py` and `acp_apply.py`. Covers CLI, programmatic `apply_report()` from the onboarding flow, and pytest.
5. **`_ToolPermissionControl` dormant under `ACP_ENABLE_ALL_CONTROLS=true`** — `govern.py` now passes `tool_permissions=ToolPermissionConfig(default_deny=_enable_all)`. Runtime active control classes: 31 → **32**.

Commit **617e918** — `test(acp_apply): +4 Session 8 regression tests, verifier warning cleanup`
- `test_apply_wraps_all_integration_points_in_one_file` — 4-IP LangGraph Supervisor fixture, asserts all 4 govern() calls land, exactly one import, CLI args replaced, output is valid Python.
- `test_apply_injects_pip_install_when_dockerfile_has_no_install_layer` — distroless Dockerfile, asserts `RUN pip install --no-cache-dir acp-sdk` is injected before `CMD`.
- `test_apply_leaves_existing_install_layer_alone` — inverse of the above.
- `test_govern_activates_32_control_classes_with_enable_all` — calls `govern()` with `ACP_ENABLE_ALL_CONTROLS=true`, asserts `_ToolPermissionControl` is active and total `_Control` count ≥ 32.
- Verifier cleanup: removed stale multi-IP warning that fired on the now-fixed bug.

Commit **836aee9** — `docs: reconcile control count 35 -> 32 (top-level docs)`
- `CLAUDE.md`, `README.md`, `docs/acp-35-controls.md` updated.
- `CLAUDE.md`: "32 active governance controls" → "32 active governance controls across Q1-Q35 (Q6, Q20, Q25, Q26, Q27 are reserved empty slots)".
- `README.md`: 8 occurrences replaced.
- `docs/acp-35-controls.md`: added an authoritative note at the top explaining the 35 vs 32 distinction.
- **~25 other docs under `docs/` still say "32 active controls"** — queued for Session 10 polish.

Commit **3068d8e** — `tools: add verify_acp_integration.py sandbox verifier` (landed earlier in Session 8)
- `scripts/verify_acp_integration.py` — runs `acp_scanner` → `acp_apply` → filesystem verification → runtime `govern()` control count check → colored PASS/FAIL report. CI-friendly (exit code 0/1). Built-in LangGraph Supervisor fixture via `--fixture-only`. Used as the ground-truth regression tool for Sessions 8/9/10.

### Test state after Session 8
```
cd acp-sdk && python -m pytest tests/ -v
→ 175 passed, 2 warnings in ~0.5s (was 171 at end of Session 7)

python scripts/verify_acp_integration.py --fixture-only
→ 7 passes, 0 failures, 0 warnings. PASS.
```

### What I explicitly did NOT do this session
- **Merge to main** — the branch is sitting at `feat/acp-apply-hardening` waiting for user review. No touches to `main`.
- **Deploy anything** to `dashboard.acpgovernance.com` or to the loan AKS cluster. Same as Session 7: explicit sign-off required for shared-systems actions.
- **Implement Q6/Q20/Q25/Q26/Q27 as real controls.** User decision in Session 8: reconcile docs to 32 rather than write 5 new controls.
- **Clean up the other ~25 doc files** that still say "32 active controls". Queued for Session 10 polish.

---

## NEXT SESSION — Session 10: final cleanup and completion

**Scope D step 3 of 3.** Five of eight target frameworks are now verified (Session 9). Session 10 closes out the remaining three frameworks, adds Terraform scanner support, does the doc polish pass, and produces the final audit report.

### Priorities (in order)

**P1: Merge `feat/multi-framework-verify` to main.** 2 commits: b22181a (scanner + apply fixes), 3a6eb98 (verifier + tests). 179 tests green, 5/5 frameworks pass verifier. Low risk — all changes are backwards-compatible additions or defect fixes.

**P2: MCP fixture + scanner verification.** The universal scanner already has `mcp` entries in `FRAMEWORK_CALLS` (`call_tool`, `list_tools`, `mount`). Build a minimal fixture that imports `mcp` or `fastmcp`, registers a tool, and calls `call_tool`. Run the verifier. Fix anything that breaks. Add one E2E test.

**P3: CrewAI fixture + scanner verification.** `FRAMEWORK_CALLS` has `kickoff()` + `execute_task()` for CrewAI. Build a fixture with `Agent`, `Task`, `Crew` classes from `crewai`, then `crew.kickoff()`. The import gate added in Session 9 should prevent Crew's `Agent` class from colliding with bedrock's `Agent` class. Verify, fix bugs, add test.

**P4: OpenAI Agents SDK fixture.** The scanner has no dedicated entries for OpenAI Agents. Either add new `FRAMEWORK_CALLS` entries (`runner.run`, `agents.create`, …) or verify the generic fallback wraps something sensible. Fixture needs `from openai import OpenAI` and whatever the Agents SDK calls. Verify, fix, test.

**P5: Terraform / IaC scanner — new feature.**
- New file: `acp-sdk/scanners/scan_terraform.py`. Parses `.tf` files (HCL) using a simple regex-based parser (HCL is tractable enough for grep-level detection; full HCL parsing would need `python-hcl2`).
- Detects `resource "aws_ecs_task_definition" "…"` + `container_definitions`, `aws_lambda_function` + `environment {}`, `google_cloud_run_service` + `env`, `azurerm_container_app` + `env`.
- New function in `acp_apply.py`: `patch_terraform(project_root, bu, budget, tier, dashboard_url, api_key, dry_run)`. Parallels `patch_dockerfile`. Adds ACP env var entries into the matching resource blocks.
- `scan_terraform.py` also needs to be wired into `acp_scanner.py`'s file-scanning loop (currently only `.py` and `.json`).
- Add to `acp_apply.apply_report`'s Step 5/6 output.
- Verify on a minimal Terraform fixture.

**P6: Doc polish — sweep ~25 remaining docs.** After Sessions 7/8 reconciled CLAUDE.md, README.md, and docs/acp-35-controls.md, ~25 other docs under `docs/` still say "32 active controls". Grep and fix:
```bash
rg -l "32 active controls|all 35|35 governance" --glob '!SESSION_HANDOFF.md' --glob '!docs/acp-35-controls.md'
```
Each file likely has 1-3 occurrences. Expected result: 0 stale mentions across the repo after this pass.

**P7: Final Scope D audit report — `docs/scope-d-audit.md`.** Single markdown file with:
- Full pass/fail matrix: 8 frameworks × 7 verifier checks + runtime control count = 64 cells.
- Framework-by-framework notes on what wrapping strategy each uses.
- Known limitations (e.g. Copilot YAML topics still manual, Terraform resource types covered, etc.).
- `How to re-run`: one-liner to reproduce.
- Link from CLAUDE.md at the top so future sessions have it in-context.

**P8: Update SESSION_HANDOFF.md to "Scope D complete".** Rewrite the top sections to describe the completed state. Queue up Session 11 (or leave it empty — Scope D is done).

**Estimated scope**: one full session. If P5 (Terraform scanner) turns out to need real HCL parsing or gets complicated, split it out into its own session and ship the rest as Scope D done-except-Terraform.

### Known issue carried forward from Session 9

**CLAUDE.md snapshot in this conversation context is stale.** The instructions in this repo's CLAUDE.md still describe `main` / `feat/evolution-ui` state from before Session 6, not the current post-Session-8-merge state. It's not inaccurate (the additional branches just aren't listed), but Session 10 should update CLAUDE.md's Branches section alongside the doc polish pass.

**Claim at end of Session 10**: "ACP governance verified end-to-end against 8 major agent frameworks (LangGraph, Azure Agent, Copilot Studio, Databricks Mosaic, AWS Bedrock, MCP, CrewAI, OpenAI) plus Terraform/K8s deployment paths. 32 active controls, 3 reserved Q slots, zero known bugs in the onboarding apply path."

---

## Session 7 work (for reference, already on main)

All 5 Session 6 priorities shipped and merged at commit 0b95878:
- **P1** (`rawathemant246/Loan-origination-Agents:97cfe78`): 14 conditional output fields across 11 EvoAgentX agents flipped to `required=False`.
- **P4** (`5f4e29c`): ACP Apply E2E tests, 3 tests (164→167).
- **P5** (`2a99ca0`): `pipeline_progress` WebSocket events + `useAgentWebSocket` hook + Governance Map Live/Polling indicator.
- **P3** (`221bcfe`): Claude Opus via Azure AI Foundry adapter (`azure-ai-inference` SDK, optional dependency).
- **P2**: Merge `feat/governance-map` → main (`0b95878`) + Session 7 handoff (`04c5a5d`).

---

## Live Deployments (unchanged since Session 7)

| Service | URL | Status |
|---------|-----|--------|
| ACP Dashboard | https://dashboard.acpgovernance.com | OLD (Session 5) — needs redeploy to pick up Session 6+7+8 |
| Grafana | https://monitor.acpgovernance.com | unchanged |
| Langfuse | https://langfuse.acpgovernance.com | unchanged |
| License Server | https://license.acpgovernance.com | unchanged |
| Loan App (AKS) | http://20.10.235.153:8000 | OLD image — Session 7 P1 fix not yet rolled out |

---

## Test Commands
```bash
cd acp-sdk && python -m pytest tests/ -v           # 175 tests, ~0.5s
python scripts/e2e_healthcheck.py                   # 53 E2E (needs live dashboard)
python scripts/api_connectivity_check.py            # 27 API endpoints (needs live dashboard)
python scripts/banking_demo_agent.py                # 9-framework demo
python scripts/verify_acp_integration.py --fixture-only   # Scope D verifier, 7 checks
kubectl get pods -n loan-underwriting
curl http://20.10.235.153:8000/api/v1/health
```

---

## Credentials
See: `~/.claude/projects/.../memory/reference_credentials.md`

---

*Owner: Mahendra (kmsb80@gmail.com) | ACP v0.4.0 | April 15, 2026 | Session 8 of 3-session Scope D*
