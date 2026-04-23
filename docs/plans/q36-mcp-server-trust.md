# Q36 — MCP Server Trust & Attestation

**Status**: Design-only (next sprint, ~3 dev-days). Reserves Q36 slot.
**Driver**: Everyone converging on MCP means every agent has an external
tool supply-chain. Q20 AgentAuthenticator authenticates the agent; nothing
today authenticates the MCP *server* the agent talks to.

## Threat Model

1. **URL hijack** — attacker swaps an MCP server URL (env var, DNS, proxy)
   for a malicious one. Agent fetches "legitimate-looking" tools that
   exfiltrate data or return prompt-injection-laden results.
2. **Tool drift** — a legitimate MCP server ships a new tool definition
   overnight; agent silently starts using it without review.
3. **Supply-chain compromise** — upstream MCP server image is compromised
   at the build stage; tool definitions look unchanged but execution
   behaviour is modified.
4. **Cross-tenant MCP poisoning** — MCP server shared across tenants
   returns tool results tainted by another tenant's request.

## Proposed Control: Q36 — MCP Server Trust

### State model

Per `(agent_id, mcp_server_url)` pair, track:
- `first_seen_at` — timestamp of first connection
- `tls_fingerprint_sha256` — pinned on first connection (TOFU — trust on first use)
- `tool_manifest_sha256` — SHA-256 of canonicalised tool list + schemas
- `last_manifest_check_at`
- `allow_listed_by` (operator email, empty for TOFU-only)

### Three enforcement modes

| Mode | Behaviour | Recommended for |
|---|---|---|
| `strict` | Reject any MCP server not on the explicit allowlist for this BU/agent | Banking, regulated |
| `tofu` | Trust on first use; flag + block on any subsequent fingerprint or manifest change until operator approves | Enterprise default |
| `observe` | Log everything, never block | Dev / non-prod |

### New API surface

```python
from acp.controls.mcp_trust import MCPServerTrust

mcp_trust = MCPServerTrust(
    mode="tofu",
    allowlist={"fin-bu": ["https://mcp.acme-finance.com", ...]},
    guard=self,
)

# Called at agent init / every MCP connection
mcp_trust.check_connection(
    agent_id=ctx.agent_id,
    bu=ctx.bu,
    mcp_url="https://mcp.example.com",
    tls_fingerprint_sha256="ab:cd:...",
    tool_manifest_sha256="3c5...",
)
# → raises MCPServerBlocked on policy violation
# → emits audit row q36_mcp_trust.{allow|block|tofu_pinned|manifest_drift}
```

### Audit + incident integration

- Every connection emits a `q36_mcp_trust.*` audit row
- On block: auto-page Q27 IncidentManager with `incident_type=MCP_SERVER_UNTRUSTED`
  (new entry in `INCIDENT_RULES`, P2 severity, 15-min SLA, notify security team)
- On manifest drift: P3 incident with diff in the description

### Integration points with existing controls

- **Q20 AgentAuthenticator**: already authenticates agents. Q36 mirrors the
  shape for servers. Shared key-rotation logic can live in a new
  `acp.controls._trust_base` module.
- **Q29 InjectionFirewall**: already runs `scan_tool_result()` on MCP
  responses. Q36 adds the "should we even trust this server" layer one
  step earlier.
- **Q32 Provenance**: when Q36 records a manifest_sha256, Q32's watermarks
  can include the MCP server fingerprint so audit artifacts trace back to
  the originating tool catalogue.
- **Q13 ComplianceTracker**: MCP server identity + tool manifest hash feed
  directly into RBI §7 ("third-party service provider oversight") evidence.

## Data model (new migration)

```sql
CREATE TABLE mcp_server_trust (
    id               VARCHAR(64) PRIMARY KEY,
    agent_id         VARCHAR(128) NOT NULL,
    bu               VARCHAR(64),
    mcp_url          VARCHAR(512) NOT NULL,
    tls_fingerprint  VARCHAR(128),
    tool_manifest    VARCHAR(128),
    first_seen_at    TIMESTAMPTZ NOT NULL,
    last_seen_at     TIMESTAMPTZ NOT NULL,
    status           VARCHAR(16),      -- trusted / pending / blocked
    approved_by      VARCHAR(128),
    approved_at      TIMESTAMPTZ,
    notes            TEXT,
    UNIQUE (agent_id, mcp_url)
);
```

## Dashboard surface

New page `/mcp-trust` under Security sidebar group:
- Table of all (agent × MCP server) pairs
- Status badge (Trusted / TOFU-pending / Drifted / Blocked)
- "Approve" button per row (operator RBAC)
- Manifest diff viewer on drift detection
- Per-server audit timeline

## Test plan (~15 tests)

- TOFU pins fingerprint on first call
- Fingerprint drift blocks + emits incident
- Manifest drift blocks + emits incident with diff
- Strict mode rejects URL not on allowlist
- Observe mode logs everything, never blocks
- Allow-list wildcard (`https://*.internal.acme.com`)
- Operator approve transitions pending → trusted
- Mode-switching at runtime (hot reload)
- Concurrent agents on same MCP server (shared pin)
- TLS fingerprint rotation handled via version marker
- Integration: Q27 incident auto-created on block
- Integration: Q13 compliance mapping includes Q36 artifact
- Integration: audit row for every state transition
- Negative: malformed MCP URL → controlled rejection (not crash)
- Negative: missing `tool_manifest_sha256` in TOFU mode → block with reason

## Rollout

1. Day 1: `acp-sdk/acp/controls/mcp_trust.py` + unit tests
2. Day 2: dashboard page `/mcp-trust` + API endpoints + migration
3. Day 3: integration tests + guide section + runbook for drift-resolution

## Non-goals (explicitly out of scope)

- MCP server impersonation via valid-but-untrusted CA — would require mTLS.
  Ship TOFU + manifest-pinning first; add mTLS in a follow-up.
- Semantic analysis of tool definitions — that's Q29's job on the result
  side; Q36 only trusts/distrusts the server, not the tools' intent.
- MCP server vendor attestation (signing by registry) — depends on
  ecosystem maturity; revisit in 6 months.

## Decision needed

Does this get the Q36 slot, or do we extend Q20 to cover
"external-service identity" generally (covering MCP + A2A + webhook
sinks in one broader control)? Recommend Q36 dedicated because the
audit narrative for RBI auditors is clearer when MCP has its own line
in the report.
