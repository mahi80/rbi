# acp-sdk changelog

## 0.8.5 — 2026-11-12

### Added — pre-install scanning of agent skills and plugins
- `scanners/scan_skills.py` and the `acp-scan-skills` command: find every agent skill (`SKILL.md`) and plugin (`.claude-plugin/plugin.json`) in a project and scan it with **SkillSpector** (NVIDIA, Apache-2.0), an optional tool the operator installs. Each skill gets a 0-100 risk score and `SAFE` / `CAUTION` / `DO_NOT_INSTALL`. `--fail-on` makes it a CI gate. `acp-scan --skills` attaches the same results to the project report.
- SkillSpector is called as a program, not imported or bundled. It runs with `--no-llm` (nothing leaves the machine) and without this process's credentials. A skill that could not be scanned (tool missing, crash, timeout, incomplete scan) is never reported as safe.
- **Q36 `MCPServerTrust.set_scan_verdict(url, recommendation)`**: a `DO_NOT_INSTALL` verdict blocks that MCP server in strict and tofu modes, allowlisted or not (`MCPServerBlocked.reason == "scan_verdict"`); observe mode records it. A later `SAFE` / `CAUTION` lifts the block.
- Tests: `tests/test_scan_skills.py` (26), replaying two real SkillSpector 2.12 reports.

## 0.8.4 — 2026-11-12

### Fixed — two patterns that stalled on text an attacker can choose
Found while building the ACP gateway, which scans whole prompts with these controls.
- **Q25 `PIIScanner` e-mail pattern was quadratic.** `[a-zA-Z0-9._%+-]+@...` retried from every position inside a long run of address characters: 32 KB of `a.a.a.` took about 5 s per `scan()`. Any agent that scans user or tool text could be stalled by one message. The pattern now starts only at the beginning of a run and has bounded parts; it finds the same addresses.
- **`PolicyLLM` "Bulk email export" library pattern was quadratic** the same way (`(\b\S+@\S+\.\S+\b.*){3,}`). Rewritten with bounded parts; it still means three addresses in one text.
- Regression tests: `tests/test_regex_linear.py` (33): every PII and policy-library pattern against 14 repeated-unit inputs at 64 KB, plus detection parity.

## 0.8.3 — 2026-10-21

### Added
- Q33 rate limiter is configurable through `govern()`: `governance_config["rate_limiter"] = {"global_limit", "window_seconds", "burst_threshold"}` or `ACP_RATE_LIMIT` / `ACP_RATE_WINDOW_SEC` / `ACP_RATE_BURST`. The default stays 100 calls / 60 s. Found by the AEGIS swarm: ~9 governed calls per alert meant the SOC agent blocked itself after the 11th alert in a minute (`ACP-733`).

## 0.8.2 — 2026-10-20

### Fixed — `govern()` with defaults could not run a single tool call
Found while governing the AEGIS SOC orchestrator; both are pre-existing on every 0.x release since Q20/Q30 were wired in (v59.6):
- **Q20 `ACP-720` on every call.** `ACPGuard.pre_tool_call` signed an intent and then called the controls *without* it, so `_AgentAuthControl` always saw `intent=None` under `enable_intent_signing=True` (which `govern()` sets by default). The control also built its own `AgentAuthenticator` + identity, so even a passed intent could never verify. Now: the guard passes the signed intent to `pre_check`, and the Q20 control shares the guard's authenticator/identity (one identity per agent). A forged intent is still rejected.
- **Q30 `ACP-730 DEFAULT_DENY` on every call.** `govern()` closed the tool-permission matrix (`default_deny=True`) with an **empty** allowlist whenever `ACP_ENABLE_ALL_CONTROLS=true` (the default). Now the matrix is closed only when an allowlist is supplied (`governance_config.tool_permissions.allowlist` / `ACP_TOOL_ALLOWLIST`) or the operator says so (`tool_permissions.default_deny` / `ACP_TOOL_DEFAULT_DENY=true`). `_ToolPermissionControl` is always instantiated, so denylists, BU policies and MCP `destructiveHint` escalation apply in open mode too.
- **Q1 / Q11 counted per process, not per request.** `ACPState.iteration_count`, the per-task budget, retry counters and the circuit breaker lived for the guard's whole lifetime, so a governed server tripped Q1 after `max_iterations` calls in total (≈ one loan application, or fifteen SOC alerts). New `ACPGuard.begin_task(task_id=None)` resets the per-task counters (pause flag and audit stream are kept; the previous task's totals ride on the emitted `task_start` event). The LangGraph wrapper now opens a task on every `invoke` / `ainvoke` / `stream` / `astream`; custom agents call `get_guard(agent).begin_task(alert_id)` themselves.
- Regression tests: `tests/test_govern_defaults_run.py` (5), `tests/test_task_boundary.py` (4).

### Added
- `govern()` now attaches the `ACPGuard` it built to the returned agent (`agent._acp_guard`, best-effort) and the new `acp.get_guard(agent)` returns it. Custom / `framework="generic"` agents, where nothing is auto-wrapped, can call `guard.pre_tool_call()` / `post_tool_call()` around their own tool and sub-agent invocations while keeping govern()'s licence check, registry, provider auto-instrumentation and dashboard reporter. First consumer: the AEGIS SOC orchestrator.

## 0.8.1 — 2026-10-20

Headline: **governance blocks are now visible to the dashboard; Q37 blocks are P1 incidents.**

1. **Every `ACPViolation` raised from `pre_tool_call` is audited.** The
   guard emits a `tool_call_end` with `success=False`,
   `span_type="governance_block"`, the control name, code and severity
   before propagating. The reporter already turns that into an audit row
   with `allowed=False` and the code in `reason`
   (`[ACP-737] [Q37_INFRA_GUARD] ...`). Until now every adapter and
   `auto_wrap` re-raised without `post_tool_call`, so a block left only
   the allowed=True `tool_call_start` row behind and the dashboard could
   not see which calls Q1 / Q29 / Q37 actually stopped. This is what the
   dashboard's new `infra_attack` rogue detector (v60.28, Q37 plan Step 2)
   reads.
2. **`AGENT_INFRA_ATTACK` is a P1 incident** (`INCIDENT_RULES`: SLA 5 min,
   notify ciso + security_team) — it was falling through to the P4
   default. `report_from_exception(InfraGuardException)` maps to it.

### New tests

- `tests/test_governance_block_audit.py` — 4 cases: Q37 block → event +
  allowed=False audit row with the code; a Q1 loop-guard block is audited
  the same way; an allowed call emits no block; `AGENT_INFRA_ATTACK` is P1
  and `report_from_exception` maps the Q37 exception.

## 0.8.0 — 2026-10-20

Headline: **Q37 Agent Infrastructure Guard — on by default.**

New control slot (Q1–Q37, no reserved slots). Background in
`docs/plans/q37-agent-infrastructure-guard.md` (2026-10-19): ACP checked
what an agent *decides* but nothing reliably stopped it from reaching the
cloud metadata endpoint, internal hosts or third-party systems — Q26 is
off by default, reads four argument names, and let the AWS IPv6 IMDS
address through even in strict mode.

1. **`acp/controls/infra_guard.py` — `InfrastructureGuard`**, three checks
   on every governed tool call, every string argument scanned (nested
   structures, shell commands):
   - infrastructure deny list (`mode`, default `strict`): `169.254.0.0/16`,
     `fe80::/10`, `fd00:ec2::254`, `100.100.100.200`, `192.0.0.192`,
     `metadata.google.internal` / `metadata` / `instance-data`, and DNS
     names resolving to any of them (`resolve_dns`, default on);
   - per-agent destination allowlist (`allowed_destinations` +
     `allowlist_mode`, default `observe`; private networks denied unless
     listed);
   - outbound attack filter (`attack_filter_mode`, default `observe`):
     SQL / command injection, path traversal, `file://`-class schemes,
     scanning bursts (`scan_burst_threshold` distinct host:port targets
     within `scan_burst_window_sec`).
2. **`ACPGuard` wiring** — `_InfraGuardControl` (priority CRITICAL), raises
   `ACPViolation` `ACP-737` / `Q37_INFRA_GUARD`, files an
   `AGENT_INFRA_ATTACK` incident through Q27 when wired, `disabled_controls=["Q37"]`
   and `InfraGuardConfig(mode="off")` remove it.
3. **`InfraGuardConfig`** on `ACPConfig.infra_guard`; registry entry Q37
   (`signal_pattern` raise + emit_warn + emit_info; RBI Rec 22, EU AI Act
   Art. 15, OWASP LLM06, NIST MANAGE); embedded PRO license reports 37
   controls.

Upgrade note: the deny list ships `strict`, so a tool call that targets a
cloud metadata address now raises. No legitimate agent tool call should;
set `infra_guard.mode="observe"` for one release if you want to confirm
that on your own fleet first. The allowlist and the attack filter never
block until you opt in.

### New tests

- `tests/test_q37_infra_guard.py` — 35 cases: every metadata target of the
  plan (IPv4 / IPv6 IMDS, GCP, Alibaba, Oracle, ECS, link-local, legacy
  names), DNS-to-metadata, nested arguments, `curl` / `nc` / `wget` shell
  targets, prose words never resolved, observe / off modes, extra deny
  hosts, allowlist strict / observe with suffix + CIDR matching, attack
  patterns, scanning burst with a fake clock, incident cross-firing,
  `ACPGuard` integration (`ACP-737`, mode off, `disabled_controls`),
  registry metadata. SDK suite 682 passed.

## 0.7.2 — 2026-10-20

Headline: **the dashboard's automatic pause now actually stops the agent.**

The dashboard answers the heartbeat with `423 Locked` +
`{"status": "paused", "paused_reason": ..., "paused_by": ...}` once Q has
auto-paused an agent (threat-impact scan, dashboard v59.5,
`ACP_THREAT_AUTO_PAUSE=1`) or an operator has set `paused_at`. The reporter
only handled commands carried on a `200` body (`action: pause|stop`), so a
423 was logged as `Heartbeat 423` and the agent kept calling tools — the
automatic kill switch never reached the SDK. Only the manual Pause/Kill
path (agent `status` = paused/killed → `200` + `action`) worked.

1. `ACPDashboardReporter._send_heartbeat()` treats a 423 pause-gate reply
   exactly like `200 + {"action": "pause"}`: `guard._paused = True`, so
   every governed tool call raises `ACP-150` and `should_continue()` is
   False. The next `200` without an `action` resumes the agent (existing
   branch), i.e. the dashboard's unpause flows through unchanged.
2. The license gate's 423 (`{"status": "license_gate_blocked"}`) keeps the
   previous log-only behaviour — a licensing problem never silently stops
   an agent. Unparseable 423 bodies are ignored the same way.
3. The pause reason/actor from the body is logged once per pause.

### New tests

- `tests/test_reporter_pause_gate.py` — 6 cases: pause on 423 blocks tool
  calls (ACP-150) and `should_continue()`; 423 → 200 resumes; repeated 423
  is idempotent; license-gate 423 does not pause; unparseable 423 does not
  pause; reason formatting.

## 0.4.3 — 2026-04-28

Headline: **control signal-pattern convention documented + contract-tested.**

External code review flagged that some controls raise typed exceptions
on violation while others emit structured logs — and 5 controls were
described as "silent". Investigation showed the 5 weren't actually
silent (they emit structured logs with `extra={"event": ...,
"acp_control_q": "Qn"}`), but the convention had never been written
down — and Q32 ProvenanceMarker + Q33 SemanticRateLimiter genuinely
DID lack governance signals. v0.4.3:

1. **Documents the 4-channel convention** in `acp/controls/_meta.py`
   module docstring:
   - `"raise"` — block-severity, halts execution (typed exception)
   - `"emit_warn"` — warn-severity, observability alert
     (`logger.warning(... extra={"event": "control_fired", ...})`)
   - `"emit_info"` — info-severity, audit trail
     (`logger.info(... extra={"event": "control_action", ...})`)
   - `"passive"` — pure utility / helper, no governance signal
2. **Adds `signal_pattern: tuple[str, ...]` to `ControlMeta`** —
   declarative field on every entry in `CONTROL_REGISTRY`. All 36
   controls classified.
3. **Fills in the 2 actually-silent controls**:
   - Q32 ProvenanceMarker: `tag_output()` now emits `control_action`
     with `acp_action="watermark_applied"` so the audit_log records
     every EU AI Act Art. 50 disclosure.
   - Q33 SemanticRateLimiter: each rate-limit-hit branch
     (global/agent/tool/burst) now emits `control_fired` with
     structured fields (limit kind, current rate, retry_after_ms) so
     the dashboard can promote rate-limit hits to incidents.

### New tests

- `tests/test_control_signal_contract.py` — 39 cases:
  - Every channel value in any signal_pattern is in the allowlist
  - "passive" can't combine with other channels
  - Every control declares a signal_pattern (no undeclared)
  - Per-control: declared pattern matches actual source (parametrised
    over 36 controls; grep-asserts the file contains the markers it
    claims). Locks the contract — adding a new control without
    declaring its pattern, or removing a raise/emit while leaving
    the registry stale, will fail CI.

### Tests

- Full SDK suite: 459 passed (was 420 + 39 new = 459).

### Breaking

- None. `ControlMeta.signal_pattern` defaults to `()` for backward
  compatibility; runtime behaviour of every control is unchanged
  except for the new emits in Q32 + Q33 (additive — they couldn't
  break existing code that didn't observe the previously-absent
  signal).

### Upgrading

```bash
pip install --upgrade git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.3#subdirectory=acp-sdk
```

If you author custom controls outside the registry: declare a
`signal_pattern` so future readers (and the dashboard's auto_instrument
layer) understand your control's signal model. See `_meta.py` module
docstring for the full convention.

## 0.4.2 — 2026-04-28

Headline: **`cost_tracker` correctly accumulates cost under asyncio.**

External code review flagged that `acp/cost_tracker.py` used
`threading.local()` — fine for synchronous threads, but it silently
lost cost data when sync work ran inside `loop.run_in_executor` (the
default auto-wrap path for many LangGraph and AsyncIO agents). The
executor thread saw a FRESH empty ledger, recorded its work there, and
threw it away when the thread returned. Customer impact: Q11 CostGate
reported under-counted totals; budget enforcement was silently broken
on async agents.

### Fixes

- **`acp/cost_tracker.py`** — migrated from `threading.local` to
  `contextvars.ContextVar`. Each asyncio Task AND each OS thread now
  inherits the parent context (copy-on-write), so cost flows through
  async-to-sync hand-offs correctly. Public API (`add`, `add_from_usage`,
  `flush`, `peek`) is unchanged. No private-attribute access existed in
  the codebase, so no callers break.

### Tests

- **`tests/test_cost_tracker_async.py`** (NEW) — 4 regression tests:
  1. Sync round-trip (no regression vs. the old behaviour)
  2. Bare-thread isolation (`threading.Thread` target sees a fresh ledger)
  3. Concurrent asyncio Tasks isolated (each has its own accumulator)
  4. `loop.run_in_executor` worker thread inherits parent context — the
     load-bearing assertion that locks in the bug fix.

### Breaking

- None. ContextVar is a strict generalisation of threading.local for
  sync callers; existing sync code paths behave identically. Async
  callers (which were silently buggy) now work correctly.

### Upgrading

```bash
pip install --upgrade git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.2#subdirectory=acp-sdk
```

If you were working around the bug by reading `cost_tracker._local`
directly: that attribute is gone in 0.4.2 (it never existed in the
public API). Use `cost_tracker.peek()` instead.

## 0.4.1 — 2026-04-27

Headline: **PyPI release prep** — Apache-2.0 LICENSE shipped in the wheel,
internal hostnames/IPs scrubbed from the bundled operator guide, and the
Community-tier 5-agent cap is now actually enforced at `govern()` time
(was previously dead code).

### New

- **`LICENSE`** — Apache License 2.0 file at the package root, shipped in
  both wheel and sdist. `pyproject.toml` `license` and classifier updated
  to match.
- **`acp.agent_registry`** — per-machine tracker for distinct agent names
  registered via `govern()`. Backed by `~/.acp/agents.json` (override with
  `ACP_HOME`). API: `register_agent(name, max_agents)`,
  `list_agent_names()`. Idempotent on existing names; atomic write;
  recovers gracefully from a corrupt file.
- **`acp.errors.ACPLicenseLimitError`** — raised by `register_agent()`
  when a previously-unseen name would push the count above the cap.
  Message points the operator at the upgrade URL.
- **5-agent Community-tier cap is now live** in `govern()`. The
  `LicenseClient` is created on every `govern()` call (was previously
  gated on `if license_key:`), so the FREE tier's existing
  `max_agents=5` ceiling now actually clamps. Higher-tier licenses raise
  the cap from the server (PRO=50, ENTERPRISE=server-controlled,
  DASHBOARD_MANAGED=999999).

### Fixes

- `acp/__init__.py` `__version__` was stuck at `0.1.0` while the package
  shipped as 0.4.0; both now sync to `0.4.1`.
- `pyproject.toml` `license = "MIT"` corrected to `Apache-2.0` (the
  intent all along; no LICENSE file was present to disambiguate).
- `pyproject.toml` `[project.urls] Dashboard` removed — Dashboard is a
  hosted service, not a project URL.
- `pyproject.toml` `[tool.hatch.build.targets.sdist] exclude` added to
  keep tests/ out of the sdist (wheel was already excluded via
  `packages = ["acp", "scanners"]`).
- `acp/q_knowledge/ai_guide.md` — operator-specific deployment details
  (host names, IPs, Azure resource group names, internal git URLs)
  replaced with generic placeholders. The dashboard's `ai_guide.md` is
  re-synced from the scrubbed copy.
- Docstring examples and test fixtures in `acp/`, `tests/`, and the
  bundled docs now use generic BU placeholders (`treasury`,
  `manufacturing`) instead of names from the internal test corpus.
- `acp/licensing.py` docstring URL: `license.acp-governance.dev` →
  `license.acpgovernance.com` (matches the live server URL).

### Tests

- `tests/test_agent_registry.py` — 11 new tests covering the cap fires
  at #6, license-key bypass via higher `max_agents`, idempotence on
  existing names, corrupt-JSON recovery, persistence across calls.

### Breaking

- None for end users. Behaviour change: a Community-tier install (no
  `ACP_LICENSE_KEY`, no `ACP_DASHBOARD_URL`) will now refuse to register
  a 6th distinct agent name. The cap was always documented; it just
  wasn't enforced until this release.

### Upgrading

```bash
pip install --upgrade git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.1#subdirectory=acp-sdk
```

If you hit `ACPLicenseLimitError` on upgrade: either consolidate to ≤5
distinct agent names, or set `ACP_LICENSE_KEY` to an enterprise license.
The registry lives at `~/.acp/agents.json` if you need to inspect it.

## 0.4.0 — 2026-04-26

Headline: **Q's full knowledge bundled in the SDK** so a client-premises
install carries the complete operator + CISO guide, even when the
dashboard isn't running.

### New

- **`acp.q_knowledge`** — new sub-package shipping `ai_guide.md`
  (~47 KB) with the SDK wheel:
  - `from acp.q_knowledge import get_guide` → returns the full text
  - `from acp.q_knowledge import GUIDE_PATH` → absolute Path to the .md
  Contents: 33 Q-control catalogue, 11 detector classes,
  Q-control × compliance-framework matrix, RBI FREE-AI 26-rec
  deep-dive (anchored in the Aug 2025 report verbatim), MITRE ATLAS
  attack-technique catalogue (12 techniques mapped to OWASP-LLM +
  defending Q-control), AEGIS-additive stack diagram, operator FAQ,
  CISO objection-handling Q&A.
- `pyproject.toml` `[tool.hatch.build.targets.wheel.force-include]`
  ensures the .md is shipped in the wheel.

### Tests

- Existing 403 tests still pass — knowledge bundling is additive.

### Breaking

- None. The dashboard's `ai_assistant.py` prefers the SDK-bundled
  copy when available, falls back to the dashboard's local
  `ai_guide.md` otherwise — so existing 0.3.0 dashboard installs
  continue to work unchanged.

### Upgrading

```bash
pip install --upgrade git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.0#subdirectory=acp-sdk
# or in the loan-app's container build:
RUN pip install git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.0#subdirectory=acp-sdk
```

After upgrade, the client's agent code can call `get_guide()` to read
Q's knowledge programmatically (e.g., to render an in-app help page
without the dashboard).

---

## 0.3.0 — 2026-04-23 (refresh 2026-04-26)

### 2026-04-26 update — Phase A2 SOLID round 2 (test-only)

- **49 new Phase A2 SOLID tests** for Q12 / Q13 / Q15 / Q16 / Q17 /
  Q18 / Q20 / Q22 / Q23 / Q28 / Q32 / Q33 / Q34 — completing the 18-of-18
  Phase A2 functional control roster. No code changes; tag
  `acp-sdk-v0.3.0` already covers these (tests are not pip-installed,
  but the deeper coverage validates the v0.3.0 surface).
- Full suite: **403 passed** (was 354).

---
## 0.3.0 — 2026-04-23

Headline: **Q36 MCP Server Trust** ships, plus a round of Phase A2 test
depth and a semantic-embedding path for the policy engine.

### New

- **Q36 MCPServerTrust** — TOFU pin + manifest-drift detection + allowlist
  enforcement for MCP servers an agent connects to. Three modes: `strict`
  / `tofu` / `observe`. New exceptions: `MCPServerBlocked`. New helper:
  `compute_manifest_sha256()`. Auto-wires Q27 incidents
  (`MCP_SERVER_UNTRUSTED` P2, `MCP_MANIFEST_DRIFT` P3) on block. Q36 added
  to `CONTROL_REGISTRY` with RBI §21, EU AI Act Article 15, OWASP LLM05
  Supply Chain mappings. Dashboard surface at `/mcp-trust`; ingest
  endpoint at `POST /api/mcp-trust/ingest`.
- **PolicyLLM.embedding_classify()** — semantic nearest-neighbour
  classification of English policies against the intent-category library.
  Works with Azure OpenAI embeddings deployments out of the box, any
  injected `embed_fn` callable, or a deterministic offline hash-embedding
  fallback for tests. Slots in as step 2.5 of `generate_patterns()`.

### Tests

- 19 Q36 unit tests covering all three modes, drift, approval, wildcard
  allowlists, re-pinning, and negative paths.
- 5 Q36 integration tests verifying SDK → dashboard push fires on state
  transitions, is suppressed on happy-path `allow`, and survives
  dashboard downtime without breaking enforcement.
- 18 Phase A2 SOLID tests for Q3 / Q5 / Q7 / Q9 / Q10 (prompt registry,
  saga compensation, quality metrics, determinism schema validation,
  drift detection with JS divergence).
- 7 policy-LLM embedding tests (category ranking, top-k, custom
  `embed_fn`, cache stability, deterministic hash fallback).

Full suite: **354 passed** (was 305).

### Breaking

- None. All additions are purely additive.

### Upgrading

Pin or rebuild your agent container against `acp-sdk==0.3.0` to pick up:
- CERT-In webhook in Q27 (shipped 0.2.x, unchanged)
- Indic-language Q29 patterns (shipped 0.2.x, unchanged)
- Q36 MCP Server Trust (new in 0.3.0)
- PolicyLLM semantic classification (new in 0.3.0)

For the ACP Governance loan-app (`mahi80/loanapp`),
either:

1. **Vendor path** (fastest): copy `acp-sdk/` into the loan-app compose
   build context and `pip install -e ./acp-sdk` in the Dockerfile.
2. **Tag path** (cleaner): `git tag acp-sdk-v0.3.0`, push to the SDK's
   release registry, bump `acp-sdk==0.3.0` in loan-app's
   `requirements.txt`, rebuild.

No code changes required on the loan-app side for either path — the new
features (Q36 especially) are opt-in; Q36 is not wired automatically
until the MCP adapter calls `check_connection()`.

---

## 0.2.x — 2026-04-22 and earlier

See git history for `acp-sdk` under `mahi80/rbi:main`.
