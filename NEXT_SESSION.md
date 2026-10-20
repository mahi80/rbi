# NEXT_SESSION — Handoff (session 2026-07-04 → 2026-07-06)

Big session across three major threads + cleanup. Everything below is either
**merged to main**, **live infra**, or an **open PR sealed in a feature branch**.
Nothing broke production; the ACP SDK is verified untouched (597/597 green).

---

## TL;DR — what shipped / advanced

| Thread | State |
|---|---|
| **Azure bank demo → https://vajra.ink** | ✅ LIVE (new) |
| **License admin dashboard** (admin.acpgovernance.com) | ✅ fixed + cleaned (PR #78 merged) |
| **Docker monolith image bug** | ✅ fixed (PR #82 merged to main) |
| **AEGIS meta-agent live-LLM hardening** | 🟡 2 open PRs (#83, #84) on `Agentic_Endpoint_AEGIS` — review/merge is your call |
| **Branch cleanup** | ✅ 10 → 6 branches |
| **SDK integrity** | ✅ verified: acp-sdk 597/597 pass, AEGIS work fully isolated |

---

## 1. Azure bank demo — https://vajra.ink  (LIVE, new)

A fully-working, branded, secured demo of the ACP Governance dashboard, built from scratch this session.

- **VM**: `vm-acp-demo` — `Standard_D2as_v4` (2 vCPU / 8 GB), Ubuntu 22.04, **centralindia**, RG `AEGIS`, public IP **`20.219.132.132`** (Standard SKU = static).
  - *(B2ms/Basv2 were capacity/quota-blocked in centralindia; DASv4 family had quota.)*
- **Stack** (docker-compose on the VM, `/opt/acp/`): `acp:v60.27-monolith` (built from repo via `az acr build`) + `postgres:16` + `redis:7` + `caddy`.
- **Image registry**: ACR **`acpdemof1736d.azurecr.io`** (Basic, admin-enabled), image `acp:v60.27-monolith`.
- **Domain**: **vajra.ink** bought at GoDaddy; DNS `@`+`www` A → `20.219.132.132`; Caddy auto-TLS (Let's Encrypt, valid). HTTP→HTTPS 308.
- **Auth**: Google OAuth ON. Reused prod client `977267690160-h1t2fg7j2isb2jneba1p35icg147dqje`; redirect `https://vajra.ink/auth/google/callback`. **Allowlist** (`ALLOWED_EMAILS` in compose): kmsb80@gmail.com, sskuvempu@gmail.com, aj.abhi.scala@gmail.com, varunanand.xpert@gmail.com, hemantrawat246@gmail.com. **Login confirmed working.**
- **Data**: bank scenario seeded via `seed_sample_data.py` (5 agents incl. loan-originator + KYC/credit/fraud sub-agents, fraud-detector escalated; 12 PII/DLP violations; 6 incidents P1–P4; 38 controls).
- **Q chat**: Groq key in `/opt/acp/.env` (user provided fresh key) — verified answering.
- **Cost**: **auto-shutdown daily 20:00 IST** (DevTest schedule). SSH key: `C:\Users\msb80\.ssh\acp-demo-vm`. Secrets: `C:\Users\msb80\AppData\Local\Temp\acp-demo-secrets.env`.

**Resume for a demo:** `az vm start -g AEGIS -n vm-acp-demo` → ~30–60 s, containers auto-restart (`restart: always`), IP static so vajra.ink stays valid.

⚠️ **Azure billing note**: the `AEGIS` subscription was **Disabled** (overdue ₹281.14 invoice) at session start; user paid it → reactivated. It's Pay-As-You-Go. The **`acpgovernance.com` DNS zone lives in this subscription and is prod-authoritative** — if it ever goes Disabled again, all `*.acpgovernance.com` goes dark.

---

## 2. License admin dashboard — admin.acpgovernance.com (fixed + cleaned)

Runs on **AWS EC2 `34.233.166.175`**, `/opt/acp-license-server/admin_dashboard.py` (port 4001), license API `app.py` (port 4000), backed by **AWS RDS Postgres** (`acp-license-db...us-east-1.rds.amazonaws.com/acp_licenses`).

- **Fixed the OAuth 500**: added stable `ADMIN_DASHBOARD_SECRET` + corrected `GOOGLE_CLIENT_SECRET` in `/opt/acp-env.sh`.
- **Removed all fake/demo license customers** (PR #78, merged): emptied `_seed()`, skip `revoked` in sync. Cleaned RDS to a single real license (`ACP-ENT-SBI-939cc34f`, renamed "ACP Governance Platform (dashboard.acpgovernance.com)"); deleted 12 test licenses.

---

## 3. AEGIS meta-agent live-LLM hardening — branch `Agentic_Endpoint_AEGIS`

**Context:** the daily AEGIS meta-agent routine (`aegis/`, a separate SOC-agent system, NOT the ACP SDK) was a **silent no-op** — without an API key it ran on a deterministic stub (0 proposals, never crashed); with a live key it **crashed** all over, because the whole agent pipeline had only ever been exercised against the stub.

**Two open PRs (review/merge order #83 → #84 → `Agentic_Endpoint_AEGIS`; neither merged):**
- **PR #83** (`claude/aegis-enum-coercion-hardening`): pydantic `field_validator(mode="before")` enum coercion in `aegis/agents/shared/evidence_chain.py` (fail-safe: bad verdict→uncertain, bad action→escalate) — hardens all ~11 agents; + input type-guards in `aegis/agents/auth/tools.py`.
- **PR #84** (`claude/aegis-defensive-tool-exec`, stacked on #83): `@defensive_investigate` decorator (`aegis/agents/shared/tool_exec.py`) on every specialist's `investigate()` → any tool crash becomes a safe auditable escalate chain (+ records crashing tool's file:line in `metadata["tool_error"]`); **+** registered all 10 specialists in `observer.py::_build_orchestrator` (was only 3 → most `uncertain/0.50` verdicts came from unregistered specialists hitting the unsupported path).

**Verified:** meta-agent now runs clean end-to-end with a live LLM (0 crashes over multiple passes); classification improved (failures **36 → 26**, confidences graded 0.60–0.91 instead of flat 0.50); proposer machinery works (generates PROP-SQLI-001 on a SQLi failure). Daily run still emits **0 proposals** — the residual 26 are genuinely-hard classification misses, so it correctly opens no HITL issue.

**Not needed / not done:** per-agent input-hardening of the other 7 specialists — a crash-location harvest over 2 full eval passes found **0 crashes**, so the residual uncertain is genuine classifier behavior, not caught crashes.

---

## 4. Docker monolith image fix — PR #82 (merged to main)

Root `Dockerfile` cherry-picked ~20 dashboard files → missing 26 of 46 modules (v60.27's eu_ai_act etc.) → `app.py` crashed at import on any rebuild. Replaced with `COPY acp-dashboard/*.py` + subpackages; dropped the disabled `:8080` from HEALTHCHECK; fixed `:4001` license-admin (supervisord `admin_dashboard:admin_app` → `:app`); added `.dockerignore`.

---

## 5. Branch cleanup + SDK verification

- Branches: 10 → **6**. Deleted merged `claude/fix-docker-monolith-copy-manifest`; closed stale auto/threat-intel-refresh PRs #79/#80/#81 + branches. Kept (your call): `claude/copilot-loan-origination-demo`, `demo/credit-card-copilot` (PR #29).
- **SDK integrity (workflow-verified):** `acp-sdk` **597/597 pass**; `acp-dashboard` 832/833 (the 1 "fail" is a Windows CRLF checkout artifact in the `acp_evolve` vendor-drift sentinel — byte-identical content, not a regression). AEGIS branches touch **0** SDK/dashboard files, no imports either direction, no shared CI/deps; `aegis/` doesn't even exist on `main`. **Verdict: fully isolated.**

---

## Open items / next steps (nothing is blocking)

1. **Review + merge PRs #83 → #84** (AEGIS hardening) when ready. Independent of the SDK/dashboard/prod.
2. **CRLF sentinel fix** — spawned chip `task_498bdef9`: make `acp-dashboard/tests/test_acp_evolve_vendor_unchanged.py` line-ending-agnostic (or add `.gitattributes`). Pre-existing, minor.
3. **(Optional, separate project)** AEGIS classification-accuracy tuning — the residual `uncertain` is a prompt/model-quality question (LLM sometimes returns verdict *sentences*), distinct from the robustness now fixed. Best as its own focused session with accuracy targets.
4. **(Optional)** vajra.ink demo polish / the "Credit Card Agent" (flagged as next product work; `demo/credit-card-copilot` PR #29 relates).

---

## Key facts

**Live deployments**
- `dashboard.acpgovernance.com` → prod, Azure vm-mirofish (`20.219.134.205`), image v60.27-monolith
- `admin.acpgovernance.com` + `license.acpgovernance.com` → AWS EC2 `34.233.166.175`
- **`vajra.ink` → NEW demo, Azure `vm-acp-demo` `20.219.132.132`**

**Repos/branches** — everything in `mahi80/rbi`
- `main` (prod), `Agentic_Endpoint_AEGIS` (SOC-agent dev branch — the `aegis/` subsystem)
- Open PRs: **#83, #84** (AEGIS, on the AEGIS branch), **#29** (credit-card demo → main, kept)

**Memory files** (auto-load next session): `project_azure_demo_env.md`, `project_aegis_meta_agent_routine.md`, `reference_credentials.md`, plus this doc's summary in `project_session_handoff_2026_07.md`.
