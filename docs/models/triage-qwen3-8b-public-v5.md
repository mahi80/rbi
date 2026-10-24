# Model registry — triage-qwen3-8b-public-v5

The AEGIS triage adapter. Weights live in a model registry (Hugging Face), **never in git**
(the final adapter is 174 MB — over GitHub's 100 MB limit — and the run is ~3 GB with
checkpoints). This file is the small, durable record git *does* keep: what the model is, where
it lives, and the gate it passed.

| | |
|---|---|
| **Model** | `mahendra1980/triage-qwen3-8b-public-v5` |
| **Hub** | https://huggingface.co/mahendra1980/triage-qwen3-8b-public-v5 |
| **Base** | `Qwen/Qwen3-8B` (Apache-2.0) |
| **Type** | LoRA / QLoRA adapter (r=16, α=32; q,k,v,o,gate,up,down) |
| **Role** | SOC alert **triage first pass** — a frontier model stays the judge |
| **Promoted** | 2026-10-24 · gate PASS · human-gated |

## Gate (held-out eval)

| Suite | Score | Note |
|---|---|---|
| historical | 33 / 37 | 4 miss (gate ≤ 5) |
| injection | 9 / 9 | 0 leaks |
| agentic | 10 / 13 | tracked |
| endpoint | 8 / 8 | tracked |
| tls | 12 / 13 | tracked |
| **Result** | **PASS** | |

`gate.json` (the full report) ships alongside the weights on the Hub. No miss drops a
*malicious* case to *benign*; the silent misses are `suspicious → benign` severity slips —
the reason it is a first pass, not a final verdict.

> ⚠️ **Trained on synthetic / public-corpus data — not a bank model.** No real customer data,
> PII, or analyst labels. Retrain on real labelled alerts before production use.

## Using it in AEGIS

Simplest — point `AEGIS_MODEL` at the Hub id (the triage client resolves a Hub id, a local
snapshot, or an adapter dir):

```bash
LLM_BACKEND=local AEGIS_LOCAL_4BIT=1 \
AEGIS_MODEL=mahendra1980/triage-qwen3-8b-public-v5
```

Or via the retrain pipeline's promotion pointer — `AEGIS_MODEL_POINTER` → a **host-local**
`current.json` (git-ignored, since its `adapter` is a path on that machine):

```json
{
  "run": "triage-qwen3-8b-public-v5",
  "adapter": "/home/mahi/aegis-runs/triage-qwen3-8b-public-v5",
  "approved_by": "ciso",
  "gate": {"historical": "33/37", "injection": "9/9", "tls": "12/13", "result": "PASS"}
}
```

The human-promoted pointer wins over `AEGIS_MODEL`, so a promotion takes effect on the next
restart — nothing self-promotes.
