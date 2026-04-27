# Contributing to ACP

Thanks for testing or contributing to the ACP Governance Platform. This page tells you what's expected, what's protected, and how the platform team handles your work.

---

## TL;DR (read this even if you skip the rest)

| You are a... | Do |
|---|---|
| **External tester** running the stress-test (no GitHub write access) | File **issues** for findings. No fork needed unless you want to propose a fix. |
| **Trusted collaborator** with `Write` access to the repo (most common path) | `git push origin feature/your-branch` directly → open PR → CODEOWNER review → CODEOWNER merges. You **cannot** push to `main` or merge your own PR — branch protection blocks both. |
| **Outside contributor** without collaborator access, proposing a code fix | **Fork** the repo → branch → PR back. Same review gate. |
| **Platform team member** | Same as collaborator — push to a feature branch → PR → CODEOWNER merge. Direct push to `main` is blocked even for you. |

**Why this works**: branch protection treats everyone the same. Collaborator access lets devs work IN the repo (less friction than forking) but they still can't bypass the merge gate. The CODEOWNER (`@mahi80`) is the only person who can ship to `main`.

---

## What's protected

`main` is protected on GitHub. The following are blocked for everyone:

- ❌ Direct pushes to `main`
- ❌ Force pushes to `main`
- ❌ Branch deletion of `main`
- ❌ Merging a PR without an approval from a CODEOWNER (`@mahi80`)
- ❌ Merging a PR with failing CI checks (`acp-verifier.yml` must pass)

This is enforced at the GitHub repo level — your local git can refuse to push or `gh pr merge` will return 403.

---

## Stress-test workflow (most external contributors)

If you're running the Copilot stress-test checklist or any other framework integration test:

1. **Clone read-only**: `git clone https://github.com/mahi80/rbi.git` — you don't need write access.
2. **Install the SDK**: `pip install git+https://github.com/mahi80/rbi.git@acp-sdk-v0.4.0#subdirectory=acp-sdk` (this is a tagged release; you don't need to fork).
3. **Build your test agent in your OWN repo** — don't put your test app inside `mahi80/rbi`. Your agent's source lives wherever you want; ACP is just a dependency.
4. **Run the checklist** at `docs/copilot-stress-test-checklist.md` against your install of ACP (`$ACP_DASHBOARD_URL`).
5. **File findings as issues** using the [Stress-test finding](../../issues/new/choose) template. Each finding gets:
   - The exact step from the checklist
   - What you expected vs what happened
   - Logs / metrics / audit-row evidence (PII-redacted)
   - Your agent_id + ACP image tag + SDK version
6. **Don't ship a PR for the finding itself** — the platform team will triage, decide on a fix, and ship it. You'll be tagged when it lands.

---

## Code-fix workflow (rare; only if you have a tested fix)

If you've identified a fix and want to contribute it:

1. **Fork** `mahi80/rbi` to your own GitHub account.
2. **Branch** off `main` in your fork: `git checkout -b fix/q25-pii-redaction-edge-case`.
3. **Add a test** that fails before your fix and passes after. The platform-team rule: every behaviour change ships with a regression test.
4. **Run the full suite locally**: `cd acp-dashboard && python -m pytest tests/ -q` — must show 371+ passing.
5. **Open a PR** from your fork to `mahi80/rbi:main`. Use the PR template.
6. **CI gate**: the `acp-verifier.yml` workflow runs on PR. Must pass.
7. **CODEOWNER review**: `@mahi80` is auto-requested. They'll either approve, request changes, or close with rationale.
8. **Merge happens by the CODEOWNER**, not you. You'll get a notification.

---

## What NOT to do

- ❌ Don't push secrets, API keys, session tokens, or any PII into any commit, comment, issue, or PR — even if you're testing PII handling. The audit-log will catch it but please don't make Q's job harder.
- ❌ Don't open a PR that touches more than one logical concern. One PR = one fix.
- ❌ Don't change `acp-dashboard/alembic/versions/` numbering — migrations are append-only and the head must move forward.
- ❌ Don't change `acp-license-server/` — that's a centralised service the platform team operates separately.
- ❌ Don't disable failing tests to make CI pass — fix the underlying issue or revert.
- ❌ Don't run the live system at the same dashboard URL as the platform team's demo. Use your own install (on-prem / your cloud account / Docker Compose).

---

## Stress-test "Done = ship a report" checklist

After completing the stress-test, file a single summary issue using the **Stress-test finding** template, then attach a markdown report at `tests-reports/copilot-stress-test-YYYY-MM-DD.md` (in YOUR fork or wherever you want — the platform team will pull it for the v60 release notes).

The summary report should cover:
- ✅ Which controls fired correctly (out of 25 in Tier 1)
- ⚠️ Which fired with surprises
- 🔴 Which failed to fire
- 📊 Latency p50/p95/p99 per control class
- 💸 Total cost burned during the test (Azure / OpenAI / Groq billing)

---

## Getting unstuck

- **Q chat** is the fastest help: `curl -sk -X POST -H "Content-Type: application/json" "$ACP_DASHBOARD_URL/ai/ask" -d '{"text":"how do I X?"}'` — Q answers from the operator guide in <3 s.
- **Conformance map**: `docs/rbi-free-ai-conformance.md` — every RBI Rec mapped to specific controls + curl commands.
- **Architecture doc**: `docs/sdk-dashboard-architecture.md` — how `govern()` connects your agent to the dashboard.
- **Deployment guide**: `docs/deploy-enterprise.md` — install ACP on your own infra (Azure / AWS / GCP / on-prem / Helm).

If you're truly stuck, file an issue using the **General question** template — the platform team will respond within 1 business day.

---

_Last refreshed: 2026-04-27._
