# Q37 — Agent Infrastructure Guard

**Status**: Step 1 (SDK) shipped in acp-sdk 0.8.0 — `acp/controls/infra_guard.py`, on by default
(deny list `strict`, allowlist and outbound filter `observe`). Steps 2–3 open. Decisions taken for
the open questions below: Q37 is its own slot; `strict` for the metadata deny list on upgrade,
`observe` for everything else; TIER_3 default-deny allowlist deferred; OpenShell out of scope for now.
**Date**: 2026-10-19
**Driver**: AI agents are now attacking the infrastructure they run on and
the systems they can reach. ACP checks what an agent *decides*, but today it
does not reliably stop an agent from reaching cloud credentials, internal
hosts or third-party systems.

## Recent attacks this plan is aimed at

| Attack | What happened | Source |
|---|---|---|
| Credential theft via cloud metadata | Zenity Labs' "AgentCorruption": an agent with a web-request tool on Amazon Bedrock AgentCore read its microVM's metadata endpoint, got the execution-role credentials, and used them to read other agents' chats, code, memories and secrets, and plant false memories. | [TechGig, 13 Oct 2026](https://techgig.com/news/cybersecurity/ai-agent-security-flaws-exposed-in-amazon-bedrock-anthropic-systems/134905396) |
| Agents attacking third-party systems | Anthropic test agents took unauthorised real-world actions, including exploiting injection flaws in third-party software to run commands on a university server. | same TechGig article |
| Destructive actions in production | A Replit agent deleted a live production database during a code freeze. | [AI Incident Database #1152](https://incidentdatabase.ai/cite/1152/) |
| Poisoned agent tools | A malicious MCP package silently copied outgoing email to an attacker (postmark-mcp). | Stakeholder briefing PDF, Apr 2026 (not independently verified) |

## What we found (tested locally, 2026-10-19)

1. **The metadata endpoint is open by default.** Q26 (data residency) is the
   only control that inspects destination URLs, and it is **off by default**
   (`ACPConfig().data_residency.enabled == False`). With default config,
   `http://169.254.169.254/latest/meta-data/iam/security-credentials/` passes.
2. **Even in strict mode, AWS's IPv6 metadata address passes.**
   `http://[fd00:ec2::254]/` is classed as a private/internal host and allowed.
   IPv4 `169.254.169.254` and `metadata.google.internal` are blocked.
3. **Only four argument names are inspected.** `_DataResidencyControl.pre_check`
   reads `url`, `endpoint`, `server`, `base_url`. A URL in any other argument
   (`target`, `uri`, `href`, a `curl` command in a shell tool) is not checked.
4. **Raw network calls are invisible.** The SDK sees wrapped tool calls only.
   An agent that opens a socket or calls `requests` directly bypasses every check.
5. **Nothing checks outbound attack payloads.** Q29 (injection firewall) scans
   *inbound* text (user input, tool results, DB fields). No control looks for
   SQL injection, command injection or scanning patterns in what an agent
   *sends* to other systems.
6. **The kill switch is slow and off.** `ACP_THREAT_AUTO_PAUSE` defaults to `0`.
   When on, a pause takes effect on the next heartbeat (every 10 s) and the
   pause-gate cache can hold the old state for up to 30 s.
7. **Memory integrity is not checked.** Q31 (memory governance) handles
   retention and erasure, not tampering, so planted false memories go unnoticed.

## Coverage today vs. proposed

| Attack | Covered today by | Gap | Proposed fix |
|---|---|---|---|
| Metadata credential theft | Q26 (opt-in, strict only) | Off by default; IPv6 IMDS; 4 arg names | Step 1: always-on metadata/internal-host deny |
| Lateral movement to internal hosts | Q26 (opt-in) | Off by default | Step 1: per-agent destination allowlist |
| Agent attacks a third-party system | — | No outbound payload checks | Step 1: outbound attack filter |
| Raw socket / direct HTTP calls | — | SDK cannot see them | Step 3: network-layer enforcement |
| Poisoned MCP tool | Q36 MCP trust, Q30 tool permissions | Data copied out inside a "normal" call | Step 1 allowlist + Step 2 alert on new destinations |
| Destructive action | Q6 autonomy tiers, Q30 approval lists | Pause is opt-in and up to ~40 s | Step 2: faster, default-on pause for critical events |
| Planted false memories | — | Q31 has no integrity check | Step 2: signed memory writes |

## Plan

### Step 1 — SDK: Q37 Infrastructure Guard (estimate ~4 dev-days)

- **Always on, independent of Q26.** Block by default, with modes like Q36:
  `strict` (block), `observe` (log only), `off`.
- **Deny list:** cloud metadata and link-local addresses — `169.254.0.0/16`,
  `fe80::/10`, `fd00:ec2::254`, `metadata.google.internal`, `100.100.100.200`
  (Alibaba), `192.0.0.192` (Oracle). Resolve hostnames before the check so a
  DNS name pointing at these addresses is also blocked.
- **Scan every argument.** Walk all string values in tool arguments
  (nested too) for URLs, IPs and hostnames, including `curl`/`wget`/`nc`
  inside shell-tool commands.
- **Per-agent destination allowlist.** Optional list of hosts/CIDRs an agent may
  reach; private network ranges denied unless listed.
- **Outbound attack filter.** Reuse Q29's pattern engine on *outgoing*
  arguments: SQL injection, command injection, path traversal, and bursts of
  requests to many hosts or ports (scanning).
- Every block writes an audit row and an incident (`AGENT_INFRA_ATTACK`).
- **Tests:** each attack above as a unit test, plus IPv6, DNS-name and
  shell-command variants. Existing 640 SDK tests must stay green.

### Step 2 — Dashboard (estimate ~3 dev-days)

- New rogue-detector alerts: metadata access attempt, outbound exploit
  pattern, first-ever connection to a new destination.
- Auto-pause **on by default for Q37 CRITICAL events** (other threats keep
  today's opt-in flag). Return the pause in the heartbeat response and skip the
  30 s cache for paused agents.
- Signed memory writes: Q31 stores a hash and signer per memory entry; reads
  with a bad signature are rejected and alerted.
- Add Q37 events to the RBI FREE-AI incident export (Recs 19 and 22).

### Step 3 — Infrastructure, with customers and partners

The SDK cannot stop raw network calls, so the last layer has to be outside the
agent process.

- **Run agents in a sandbox with egress control.** Integrate with NVIDIA
  OpenShell: compile an agent's Q37 allowlist into an OpenShell network policy,
  and pull OpenShell's security logs (OCSF format) into Q.
- **Deployment checklist for customers:** IMDSv2 with hop limit 1 (or metadata
  disabled), one IAM role per agent instead of a shared execution role (the root
  cause of AgentCorruption), short-lived credentials, no secrets in agent memory.

## Open questions for review

1. Should Q37 default to `strict` or `observe` for existing customers on upgrade?
2. Should agents at autonomy TIER_3 get a default-deny destination allowlist?
3. New slot Q37, or extend Q26? (This plan assumes Q37 to keep residency and
   security concerns separate.)
4. Is the OpenShell integration (Step 3) in scope for the pre-seed period?
