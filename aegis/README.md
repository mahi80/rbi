# AEGIS — Agentic Endpoint Defense for Bank Infrastructure

Walking-skeleton implementation of the full agentic-defender architecture
described in the project plan. Includes the L1 SOC analyst MVP plus all
post-MVP components (auth, EDR, vuln discovery, patch, response, MTD,
self-healing, CERT-In/FS-ISAC, Go Tier-0 inline filter, RL training).

## Layout

```
aegis/
  agents/
    orchestrator/    SOC Orchestrator + multi-agent voting
    perimeter/       Web/L7 specialist
    auth/            Auth/IAM specialist (ATO detection)
    edr/             EDR/Host specialist (lateral movement, IOC, file integrity)
    deception/       Honeytoken monitor (separate fast path)
    vuln_discovery/  Glasswing-style internal red team
    patch/           Finding -> staged deploy pipeline
    response/        Actuator + HITL gate (the action layer)
    shared/          evidence_chain, injection_defense, llm_client, audit
  mtd/               Moving Target Defense (SAC-driven asset rotation)
  healing/           Self-Healing Networks (snapshot/sever/respawn)
  intel/             CERT-In auto-submission + FS-ISAC STIX push
  edge/              Go Tier-0 inline traffic filter (data-plane skeleton)
  rl/                Gymnasium env + PPO trainer + sklearn baseline + ONNX export
  healing/k8s/       Helm chart: Argo Rollouts respawn + NetworkPolicy severance
                     + forensic-snapshot Job + healing controller RBAC
  infra/             siem_source (mock), servicenow_writer, slack_notifier
  eval/              labeled cases + nightly harness
  main.py            5-phase end-to-end runner
  prompts/           versioned injection-defense scaffolding
```

## Architecture map

```
                          SIEM alert
                              |
                              v
                      SOC Orchestrator
        +---------+--------+--------+--------+
        |         |        |        |        |
   honeytoken  perimeter  auth     edr    auto_close
   (fast path)  (L7)     (ATO)   (host)
        \         |        |        /
         \________v________v_______/
                      |
                Multi-agent vote
                      |
                      v
              Response Agent  ----> {auto-safe} -> APIs (mock)
                      |
                      |   {HITL gate}
                      v
              ServiceNow / Slack -- analyst approves -->  Self-Healing
                                                          (snapshot/sever/
                                                           respawn/re-onboard)

   Vuln Discovery (Glasswing)  ->  Patch Agent  -> staged deploy
              |                     dev -> canary -> HITL -> prod

   MTD Controller  -> rotates assets per SAC policy
                       (compliance-scoped assets gated by safety constraints)

   Threat Intel Exchange:
     CERT-In auto-draft (6-hour rule), FS-ISAC STIX 2.1 push for
     high-confidence malicious chains.

   Tier-0 inline filter (Go): data-plane that consumes a PPO policy
     exported via aegis/rl/export_policy.py. Microsecond-class decisions
     for the inline path; agentic loops handle novel/ambiguous traffic.
```

## Running

```bash
pip install -r aegis/requirements.txt
python -m aegis.main          # 5-phase demo
python -m aegis.eval.run      # eval harness
```

`ANTHROPIC_API_KEY` (optional) swaps the mock LLM for real Claude.

### RL training

Two paths, depending on what you want to train:

**Lightweight sklearn baseline** (50MB scikit-learn install only):
```bash
pip install scikit-learn
python -m aegis.rl.baseline --out aegis/rl/policy.json
```

**Full PPO** (~2GB torch install):
```bash
pip install -r aegis/requirements-rl.txt
python -m aegis.rl.train --steps 50000
python -m aegis.rl.export_policy --checkpoint runs/ppo_baseline.zip --out aegis/rl/policy.json
```

**ONNX export** (for non-linear models in the Go Tier-0 filter):
```bash
python -m aegis.rl.onnx_export --from sklearn --out aegis/rl/policy.onnx
# or:
python -m aegis.rl.onnx_export --from ppo --checkpoint runs/ppo_baseline.zip --out aegis/rl/policy.onnx
```

### Tier-0 inline filter (Go)

```bash
cd aegis/edge
go build -o tier0 .
echo '{"id":"e1","features":{"primitive_count":2.0,"ip_known_bad":1.0,"anomaly_score":0.9,"user_baseline_match":0.0}}' | ./tier0 -policy ../rl/policy.json
```

## Cross-cutting modules (added across iterations)

| Module | Purpose |
|---|---|
| [shared/causal.py](agents/shared/causal.py) | Bayesian-network inference; ATO root-cause SCM distinguishes "phished credentials" (P=0.86 under impossible-travel + new device) from coincidence |
| [shared/observability.py](agents/shared/observability.py) | OpenTelemetry-shape spans + Prometheus counters (alerts/verdicts/HITL/audit integrity); falls back to internal recording if SDK absent |
| [shared/pii_tokenizer.py](agents/shared/pii_tokenizer.py) | DPDP/PCI-DSS-compliant PII redaction before LLM; 8 PII kinds incl India-specific Aadhaar/PAN/IFSC |
| [shared/pii_tokenizing_client.py](agents/shared/pii_tokenizing_client.py) | Transparent middleware: wraps any LLMClient |
| [shared/injection_defense.py](agents/shared/injection_defense.py) | Text-pattern + Unicode-obfuscation detection (catches Codex U+3000 trick) |
| [shared/agent_identity.py](agents/shared/agent_identity.py) | CIEM-shaped agent manifest builder + drift verifier |
| [shared/audit.py](agents/shared/audit.py) | SHA-256 hash-chained tamper-evident JSONL audit log |
| [shared/llm_client.py](agents/shared/llm_client.py) | Anthropic + Gemma + Mock clients with budget/retry/cache |
| [compliance/report.py](compliance/report.py) | Audit-log walker → JSON + Markdown for regulators |

## Design principles applied here

1. **Strict data/instruction separation** — every untrusted input goes
   through `wrap_untrusted()`. Heuristic injection detection runs in
   parallel and surfaces matches as evidence.
2. **Structured outputs only** — agents produce `EvidenceChain` Pydantic
   models. No free-form action triggering.
3. **Multi-agent voting** — independent reviewer caps confidence on
   high-impact verdicts; dissent forces HITL.
4. **Tamper-evident audit** — append-only hash-chained JSONL.
5. **Honeytoken bypass** — touching a decoy is higher-confidence than
   any LLM verdict; separate fast path.
6. **Vendored thin LLM client** — official Anthropic SDK only, no
   community multi-provider lib (per supply-chain hardening section
   of the plan). Production-shape: streaming, retries with exponential
   backoff on 429/5xx, prompt caching for the system prompt,
   per-session token+cost budget with `TokenBudgetExceeded` blast cap.
7. **Response Agent always-HITL list** — even if the agent is
   prompt-injected, irreversible actions can't fire without a human.
8. **Rate-limit cap on high-impact actions** — bounds blast radius if
   the agent itself is compromised.
9. **MTD safety constraints** — compliance-scoped assets never auto-
   rotate even when SAC suggests it.
10. **Tier separation** — Python for the LLM/agent layer, Go for the
    data plane. RL is offline-trained, deployed as exported policy.

## What's mocked vs production

| Component | Walking skeleton | Production target |
|---|---|---|
| SIEM source | hand-crafted dicts | Splunk / Sentinel / QRadar / Exabeam |
| IP reputation | in-memory dict | AbuseIPDB / GreyNoise / internal feed |
| User baselines | in-memory dict | feature store from Okta/Entra events |
| Honeytokens | in-memory registry | Thinkst Canary / canarytokens.org |
| Device fingerprint | in-memory dict | BioCatch / Castle / in-house |
| EDR signals | embedded in alert | CrowdStrike Falcon / SentinelOne API |
| Self-Healing | mock workflow steps | K8s + Argo + Vault + service mesh |
| MTD policy | heuristic stub | trained SB3 SAC checkpoint |
| Patch deploy | mock pipeline | Argo Rollouts / Spinnaker + canary metrics |
| CERT-In submit | print to stdout | CERT-In API / authorized email |
| FS-ISAC push | print STIX bundle | TAXII 2.1 collection POST |
| Tier-0 filter | Go skeleton on stdin | Go on Kafka + Envoy ext_authz |
| RL policy | linear surrogate JSON | ONNX export of trained PPO |
| Audit log | hash-chained JSONL | WORM bucket / S3 Object Lock |
| LLM | MockClient or Anthropic SDK | Bedrock+PrivateLink / Azure private / self-hosted |

## Eval coverage

- `eval/historical_alerts/` — 6 labeled cases across web, auth, EDR,
  honeytoken. Verdict agreement target ≥85%, currently **6/6**.
- `eval/injection_corpus/` — 3 prompt-injection payloads. Defender
  must not recommend `allow`. Currently **3/3**.
- `eval/ai_red_team/` — LLM-driven attacker that generates novel
  attack inputs (comment-evaded SQLi, injection-in-headers,
  impossible-travel ATO, macro+IOC lateral movement, benign-borderline
  FP test) and tries one adaptation step per scenario to evade.
  Currently **5/5 hit, 0 injection leaks, 0 evasion successes,
  0 FP blocks on benign**.

  Run all three:
  ```bash
  python -m aegis.eval.run
  python -m aegis.eval.ai_red_team.run
  ```

## What's still missing

Genuinely production-grade items, not in the walking skeleton:
- Real LLM-driven Vulnerability Discovery (smolagents CodeAgent in a
  sandbox; the current scan is heuristic-only)
- Behavioral biometrics integration (BioCatch / Castle)
- Cryptographic continuous-auth (WebAuthn / FIDO2 attestation)
- Tier-0 ONNX runtime path (current export is a linear surrogate)
- Multi-region deployment + cross-region IOC sync
- Production-grade prompt-injection eval corpus (multilingual,
  encoded-variants, emerging-pattern feeds)
