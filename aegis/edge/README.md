# Tier-0 inline filter (Go)

Purpose: per-request allow/block/escalate decisions at bank scale
(millions of req/s). Python's GIL and per-call cost rule it out for
this hot path; Go gives microsecond decisions, low memory, single-binary
deployment, and a smaller supply-chain surface than a Python container.

## What's here

`tier0.go` reads JSON-lines events from stdin and applies a policy
loaded from `--policy <path>`, emitting JSON-lines decisions on stdout.

The policy file is a linear classifier as a stand-in for a real PPO
model. To export from a trained PPO checkpoint, run:

```bash
python -m aegis.rl.export_policy --checkpoint runs/ppo_baseline.zip --out aegis/rl/policy.json
```

## Build & run

```bash
cd aegis/edge
go build -o tier0 .
echo '{"id":"e1","features":{"primitive_count":2.0,"ip_known_bad":1.0}}' | ./tier0 -policy ../rl/policy.json
```

## Production seams to wire later

| Seam | Stand-in | Production |
|---|---|---|
| Input | stdin JSONL | Kafka consumer (segmentio/kafka-go or sarama) |
| Output | stdout JSONL | Kafka produce + Envoy ext_authz response |
| Policy | linear classifier JSON | ONNX or torchserve for the trained PPO |
| Observability | none | OpenTelemetry traces + Prometheus metrics |
| HITL on block | flag in output | Slack approval webhook + ticket creation |

## Why Go (not Python or Rust)

- Concurrency model fits the I/O pattern (Kafka fan-in/fan-out).
- Static binary -> smaller supply-chain surface than a Python container
  with pip dependencies (LiteLLM-class risk reduction).
- Faster startup than Python -> matters for self-healing respawns.
- Rust is also viable; Go chosen here for ecosystem maturity in the
  service-mesh / Kafka tooling banks already use.
