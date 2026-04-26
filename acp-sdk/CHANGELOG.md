# acp-sdk changelog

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

For the ACP Governance loan-app (`rawathemant246/Loan-origination-Agents`),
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
