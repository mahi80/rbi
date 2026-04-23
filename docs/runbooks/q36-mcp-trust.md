# Q36 MCP Server Trust — Operator Runbook

**Ships in**: v45 (2026-04-23)
**Dashboard page**: `https://dashboard.acpgovernance.com/mcp-trust`
**SDK module**: `acp.controls.mcp_trust.MCPServerTrust`
**DB table**: `mcp_server_trust` (alembic `023`)

---

## What Q36 does

Every agent that talks to an MCP server inherits that server's tool supply
chain. Q20 authenticates the *agent*; Q36 authenticates the *server* by
pinning its TLS fingerprint and its tool-manifest hash on first connection,
then blocking any subsequent drift until an operator has reviewed it.

Three modes:

| Mode | Behaviour | When to use |
|---|---|---|
| `strict` | Reject any MCP URL not on the explicit per-BU allowlist | Banking, regulated |
| `tofu` | Trust on first use; block on fingerprint or manifest drift | Enterprise default |
| `observe` | Log everything, never block | Dev / staging / onboarding a new MCP fleet |

---

## Day-to-day: approving a `pending` record

A record lands in `pending` the first time an agent connects to an MCP
server in TOFU mode without an allowlist entry. The pin exists, but
nothing has been approved yet.

1. Open `/mcp-trust` on the dashboard.
2. Filter by **Pending Review**.
3. Click **Details** on the row — verify the `agent_id`, `mcp_url`, and
   the manifest SHA-256 match what you expect.
4. Click **Approve**, enter your operator email, optional notes (why
   you're approving), and submit.
5. Record flips to **Trusted**. Subsequent connections match the pin and
   go through without paging.

---

## Incident response: `MCP_MANIFEST_DRIFT` (P3)

This fires when the tool manifest hash from a pinned server has changed.
Either the server shipped a legitimate update, or it's been tampered with.

**Steps:**

1. The incident auto-lands on `/incidents` with type `MCP_MANIFEST_DRIFT`
   and a 4-hour SLA. The agent connection has already been blocked.
2. Cross-reference the vendor's changelog / release notes for the MCP
   server.
3. If the change is legitimate:
   - Pull the new tool manifest, recompute its SHA-256 (use
     `compute_manifest_sha256()` from `acp.controls.mcp_trust` if you
     have the list in Python, or any equivalent canonical-JSON hash).
   - On `/mcp-trust`, click **Re-pin** on the drifted row.
   - Enter the new manifest SHA in the "New tool manifest" field.
   - Submit. Record flips to **Trusted** with the new baseline.
4. If the change is **not** expected:
   - Leave the record as `drifted` / `blocked`.
   - Escalate to the security team (the incident already pages them).
   - Investigate upstream (supply-chain compromise, proxy rewrite, DNS
     hijack). Do **not** re-pin until root cause is identified.

---

## Incident response: `MCP_SERVER_UNTRUSTED` (P2)

Fires on:

- A strict-mode connection to a URL not on the allowlist.
- A TLS fingerprint drift in TOFU mode (the cert changed).

This is a 30-minute SLA, pages CISO + security team.

**Steps:**

1. If it's a TLS fingerprint drift: almost always a legit cert rotation.
   Verify with the server operator, then **Re-pin** with the new
   fingerprint.
2. If strict-mode rejection: either add the URL to the allowlist
   (genuine new MCP server onboarded) or leave it blocked (unauthorised
   connection attempt — the block did its job).
3. To add an allowlist entry for a running agent, restart the agent
   with `MCPServerTrust(mode="strict", allowlist={"<bu>": ["<url>"]})`.
   Allowlists are currently in-memory only; persistent allowlist config
   ships with onboarding-wizard integration in v46.

---

## Emergency: roll to `observe` for a misbehaving rollout

If you're getting a wave of false positives (e.g. you onboarded 30 new
MCP servers simultaneously and most of them need pinning), switch the
affected agents to `observe` mode to stop the noise while you review:

```python
# Inside agent startup code:
guard._mcp_trust.set_mode("observe")
```

Records still get recorded, so you can audit what agents connected to.
Switch back to `tofu` once the fleet is clean.

---

## Deleting a record (force re-TOFU)

Occasionally you want to clear a pin entirely — for example, an agent
was decommissioned and the record is stale. On `/mcp-trust`:

1. Click **Delete** on the row.
2. Confirm.
3. Next time an agent with the same `agent_id` connects to the same
   `mcp_url`, it will re-TOFU from scratch.

---

## Troubleshooting

**"No records on /mcp-trust even though my agent connects to MCP servers"**

- Check that `ACP_DASHBOARD_URL` is set in the agent container env so
  the SDK can push records.
- Check that the agent code actually calls
  `guard._mcp_trust.check_connection(...)` on MCP handshakes. Q36 is
  not auto-wired from every framework adapter yet — MCP adapters call
  it explicitly.
- Tail the agent logs for `[Q36]` entries — the audit row fires on
  every connection even if the dashboard push fails.

**"`check_connection` raises `missing_manifest` in TOFU mode"**

- Expected. TOFU requires a manifest hash on every call — otherwise it
  can't detect drift. Compute one with
  `compute_manifest_sha256(tool_definitions)`.

**"Manifest drift keeps re-firing for the same server"**

- The server is shipping a non-deterministic tool list (e.g. timestamps
  in tool descriptions). Either stabilise the server or switch that
  agent to `observe` until the server is fixed — a flapping pin is
  worse than no pin because it trains operators to ignore the alert.

---

## Related controls

- **Q20 AgentAuthenticator** — agent-side identity (the symmetric half).
- **Q27 IncidentManager** — paging for MCP_SERVER_UNTRUSTED +
  MCP_MANIFEST_DRIFT; CERT-In webhook for Indian regulated entities.
- **Q29 InjectionFirewall** — scans MCP tool *results* for prompt
  injection after Q36 has decided the server itself is trustworthy.
- **Q13 ComplianceTracker** — exposes Q36 records as RBI §7 evidence.
- **Q32 Provenance** — watermarks can embed the MCP manifest SHA so
  audit artifacts trace back to the originating tool catalogue.

---

## API reference

Every endpoint requires the `X-API-Key` header.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/mcp-trust?status=drifted&bu=fin` | List records, filterable |
| `GET` | `/api/mcp-trust/{id}` | Fetch one record |
| `POST` | `/api/mcp-trust/ingest` | Upsert a record (SDK-side) |
| `POST` | `/api/mcp-trust/{id}/approve` | Operator flip to trusted |
| `POST` | `/api/mcp-trust/{id}/re-pin` | New manifest/fingerprint baseline |
| `DELETE` | `/api/mcp-trust/{id}` | Clear the pin (forces re-TOFU) |

Ingest body shape:

```json
{
  "agent_id": "agent_lending_loan_processing_disbursement_3aacaf",
  "bu": "lending",
  "mcp_url": "https://mcp.example.com",
  "tls_fingerprint": "ab:cd:...",
  "tool_manifest": "3c5d...",
  "status": "pending|trusted|drifted|blocked",
  "mode": "strict|tofu|observe"
}
```
