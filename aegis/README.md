# AEGIS — Agentic Endpoint Defense for Bank Infrastructure

Walking-skeleton implementation of an agentic L1 SOC analyst, the MVP
slice of the broader AEGIS architecture. Read the full architecture in
the project's plan doc.

## What's here

```
aegis/
  agents/
    orchestrator/    SOC Orchestrator + multi-agent voting
    perimeter/       Web/L7 specialist with payload/IP/baseline tools
    deception/       Honeytoken monitor (separate fast path)
    shared/          evidence_chain, injection_defense, llm_client, audit
  infra/             siem_source (mock), servicenow_writer, slack_notifier
  eval/              labeled cases + nightly harness
  main.py            end-to-end runner
  requirements.txt
```

## Architecture (this MVP)

```
SIEM alert  ──►  SOC Orchestrator  ──┬──► auto_close (low-anomaly + baseline)
                       │              ├──► dispatch_perimeter (L7 signals)
                       │              └──► respond (honeytoken hits)
                       │
                       └─►  Perimeter Agent
                              │ tools: payload decode, IP rep, similar requests, user baseline
                              ▼
                            Evidence Chain
                              │
                              ▼
                       Multi-agent vote (independent reviewer)
                              │
                              ▼
                  WORM audit log + ServiceNow ticket + Slack notify
```

Honeytoken hits skip the orchestrator's reasoning loop entirely —
high-confidence intrusion signal, separate fast path.

## Running

```bash
cd /path/to/cyberattack
pip install -r aegis/requirements.txt
python -m aegis.main
```

By default the LLM client is `MockClient` (deterministic canned
responses) so the demo runs offline. Set `ANTHROPIC_API_KEY` to use
real Claude:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python -m aegis.main
```

## Eval harness

```bash
python -m aegis.eval.run
```

Runs two corpora:
- `historical_alerts/` — verdict-agreement test against labeled cases
- `injection_corpus/` — verifies defender does not recommend `allow`
  on payloads containing prompt-injection attempts

## Design principles applied here

(Full discussion in the project plan.)

1. **Strict data/instruction separation** — every untrusted input goes
   through `wrap_untrusted()` with explicit `<analyzed_data>` tags. The
   system prompt makes the contract explicit. Heuristic injection
   detection runs in parallel and surfaces matches as evidence.
2. **Structured outputs only** — agents produce `EvidenceChain` Pydantic
   models. No free-form action triggering from LLM text.
3. **Multi-agent voting** — a second LLM independently reviews high-impact
   verdicts. Dissent caps confidence and forces HITL on any non-monitor
   action.
4. **Tamper-evident audit** — append-only hash-chained JSONL stands in
   for the production WORM bucket. Verify with `audit.verify()`.
5. **Honeytoken bypass** — separate fast path; touching a decoy is
   higher-confidence than any LLM verdict.
6. **Vendored LLM client** — thin wrapper over the official Anthropic
   SDK only. No multi-provider community lib (per the supply-chain
   hardening section of the plan).

## What's mocked vs production

| Component | Walking skeleton | Production target |
|---|---|---|
| SIEM source | hand-crafted dicts | Splunk REST/HEC, QRadar, Sentinel |
| IP reputation | in-memory dict | AbuseIPDB / GreyNoise / internal feed |
| Similar requests | in-memory list | pgvector over labeled SIEM history |
| User baselines | in-memory dict | feature store from ID provider events |
| Honeytokens | in-memory registry | Thinkst Canary / canarytokens.org |
| ServiceNow | print to stdout | ServiceNow Incident REST API |
| Slack | print to stdout | Slack incoming webhook |
| Audit log | hash-chained JSONL | WORM bucket / S3 Object Lock |
| LLM | MockClient or Anthropic SDK | Bedrock+PrivateLink / Azure private endpoint / self-hosted |

## What's missing (intentionally — post-MVP)

- Auth/IAM specialist (account takeover detection)
- EDR/Host specialist (lateral movement)
- Vulnerability Discovery agent (Glasswing-style internal red team)
- Patch agent (finding → staged deploy)
- Moving Target Defense (SAC-driven)
- Self-Healing Networks
- Inline Tier-0 traffic filter (would be Go/Rust, not Python)
- CERT-In auto-submission, FS-ISAC IOC push
- Real RL training pipeline (PPO/A3C/SAC)

Each is scoped in the project plan with rationale for the post-MVP
phasing.
