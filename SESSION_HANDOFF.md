# ACP Governance Platform — Session Handoff

**Last updated**: 2026-04-15 (Session 8) | **Repo**: https://github.com/mahi80/rbi

## Resume Command
```
Read SESSION_HANDOFF.md. Repo is mahi80/rbi.
```

---

## Branches

| Branch | Status |
|--------|--------|
| **`main`** | Session 6+7 merged (0b95878). 171 pytest. Ready to deploy to prod. |
| **`feat/acp-apply-hardening`** | Session 8 in progress. 4 commits, +4 tests (171→175), 0 regressions. Ready to merge once reviewed. |
| **`feat/governance-map`** | Merged to main via --no-ff; safe to delete. |
| **`feat/evolution-ui`** | main + evolution engine (needs rebase). |

---

## What Was Built (Session 8 — April 15, 2026)

**Scope D hardening — step 1 of 3.** User committed to "2-3 sessions, fully complete" after the Session 7 audit surfaced 6 real gaps in the LangGraph apply path. Session 8 closes the code gaps on LangGraph; Sessions 9 and 10 extend to the other frameworks + Terraform.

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
- `CLAUDE.md`: "35 governance controls" → "32 active governance controls across Q1-Q35 (Q6, Q20, Q25, Q26, Q27 are reserved empty slots)".
- `README.md`: 8 occurrences replaced.
- `docs/acp-35-controls.md`: added an authoritative note at the top explaining the 35 vs 32 distinction.
- **~25 other docs under `docs/` still say "35 controls"** — queued for Session 10 polish.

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
- **Clean up the other ~25 doc files** that still say "35 controls". Queued for Session 10 polish.

---

## NEXT SESSION — Session 9: multi-framework verification

Extend the verifier and acp_apply coverage to the other major frameworks. **Don't merge `feat/acp-apply-hardening` to main until Session 9 passes** — that way any framework-specific bugs we find get fixed on the same branch, one review cycle.

### Priorities (in order)

**P1: Merge `feat/acp-apply-hardening` to main** once user has reviewed the Session 8 diff. Four commits: 1840157, 617e918, 836aee9, 3068d8e. 175 tests green, 0 regressions.

**P2: Fixture repos for 4 additional frameworks.** Mirror the LangGraph Supervisor fixture pattern:
- `acp-sdk/tests/fixtures/azure_agent_repo/` — Azure AI Agent Service client (`AIProjectClient.agents.create_agent(...)`, `create_thread(...)`, `create_run(...)`)
- `acp-sdk/tests/fixtures/copilot_studio_repo/` — Microsoft Copilot Studio topic JSON + Power Automate flow
- `acp-sdk/tests/fixtures/databricks_mosaic_repo/` — MLflow log_model / deploy pattern
- `acp-sdk/tests/fixtures/bedrock_agentcore_repo/` — Strands `Agent(model=..., tools=[...])` + `.run()`

Each fixture should have a realistic import set, a minimal Dockerfile, and a requirements.txt / pyproject.toml — enough to trip any framework-specific false positives or missing integration points.

**P3: Extend `verify_acp_integration.py` with `--framework` flag.**
```bash
python scripts/verify_acp_integration.py --fixture-only --framework azure_agent
python scripts/verify_acp_integration.py --fixture-only --framework copilot
python scripts/verify_acp_integration.py --fixture-only --framework databricks
python scripts/verify_acp_integration.py --fixture-only --framework bedrock
```
Picks the right built-in fixture per framework. Runs the same 7 checks.

**P4: Run the verifier per framework, fix bugs as found.** Expect:
- Each scanner probably has its own false positives (bedrock is not the only framework with `.run()` matching). Fix the same way we fixed bedrock.
- Some frameworks may need new wrapping strategies in `acp_apply.build_govern_code()` — e.g. Copilot Studio uses YAML, not Python, so the "insert `govern()` at line X" model doesn't apply cleanly.
- Databricks MLflow registration might need a decorator-style wrap instead of assignment.

**P5: Add one E2E test per framework** to `test_acp_apply.py`. Total tests: 175 → 179-182 depending on how many frameworks need separate tests.

**Estimated scope**: one full session. If we hit a framework that needs substantial new work (e.g. Copilot Studio YAML rewriting), split it out and carry to Session 10.

---

## Session 10 — MCP, CrewAI, OpenAI, Terraform, doc polish

Final cleanup pass. Deliverables:

1. **MCP, CrewAI, OpenAI Agents SDK fixtures + verifier coverage** — same pattern as Session 9 but three more frameworks.
2. **Terraform / IaC scanner** — new `scan_terraform.py` that parses `.tf` files and injects ACP env vars into `aws_ecs_task_definition`, `aws_lambda_function`, `google_cloud_run_service`, `azurerm_container_app` resources. Plus a `patch_terraform()` in `acp_apply.py` parallel to `patch_dockerfile`.
3. **Doc polish** — sweep the ~25 remaining docs that say "35 controls" and update to "32 active controls" (or "Q1-Q35 with 5 reserved slots"). Grep command:
   ```bash
   rg -l "35 controls|all 35|35 governance" --glob '!SESSION_HANDOFF.md'
   ```
4. **Final audit report** — produce a single markdown file `docs/scope-d-audit.md` with the full pass/fail matrix: 8 frameworks × 7 verifier checks = 56 cells. Link it from CLAUDE.md.
5. **Update SESSION_HANDOFF.md** to reflect "Scope D complete".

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
