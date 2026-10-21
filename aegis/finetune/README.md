# AEGIS fine-tune — the Tier-1 triage first-pass (roadmap 3.3)

Fine-tune a small open LLM (QLoRA) to be the fast, cheap first-pass triage model. The frontier
model stays the voter/judge; the tuned model handles the easy majority sub-second and on-prem,
so alert payloads never leave the bank. It slots into AEGIS through the existing `GemmaClient`
backend — the voter is already designed to be a different model family — so there is no new
plumbing: `LLM_BACKEND=gemma AEGIS_MODEL=<adapter-path>`.

## The honest state

The **pipeline** is built and tested here; the **real training data is not here yet**.
`sft/triage.jsonl` only fills with human-labelled rows once `v60.28` is live and analysts have
approved/rejected a few hundred alerts. Until then, prove the pipeline end to end on synthetic
data — clearly marked, and refused by the trainer unless you opt in.

## 1. Make a dataset

```bash
# scaffold — synthetic, to prove the pipeline (not a bank model):
python -m aegis.dataset synth --out datasets/synth-v1 --n 600 --seed 7

# real — once v60.28 is live and analysts have labelled alerts:
python -m aegis.dataset export --out datasets/aegis-triage-v1 --dashboard --since <last>
```

The synth set is the exact `sft/triage.jsonl` shape (system/user/assistant; JSON alert in, JSON
triage out), balanced across the ten specialist domains **plus a supply-chain domain** and three
verdicts, with an injection slice, a **CVE-signal overlay** (`--cve-pct`, default 35 %) and a
leakage guard against the held-out eval cases.

**CVE + supply chain are in the training data as *policy*, not facts.** A CVE row carries abstract
flags — `cve_known_exploited` (KEV), `cvss_band`, `affects_deployed_component`, `exploit_maturity`,
`patch_available` — and the target encodes the reaction: actively exploited **and** deployed →
`malicious`, `T1203`, escalate to the patch team; only one of those true → `suspicious`, monitor.
Refs are `CVE-SYN-NNNN`, a namespace that cannot collide with a real CVE, so the model learns to
cite the reference it is given and never to invent one. The supply-chain rows (SCA / registry proxy /
CI / model registry: typosquat, hash mismatch, unexpected post-install, maintainer takeover,
poisoned model weights → `T1195.002` / `T1195.001` / `AML.T0010`) use synthetic package names for
the same reason. Which CVEs exist *right now* and whether they hit this bank's estate is live
enrichment at inference (threat-intel store, `intel_enrich` swarm worker, threat-impact detector) —
a CISA KEV / NVD feed consumer is the natural next addition there. Every row is tagged
`label_source="synthetic"`, and `aegis.finetune.train` refuses it unless you pass
`--allow-synthetic`.

## 2. Your GPU → your model

`preset_for_vram(gb)` picks the largest model that trains comfortably in 4-bit QLoRA:

| VRAM | Default preset | Also fits |
|---|---|---|
| 6 GB | `gemma3-1b` | |
| **8 GB** | **`gemma3-4b`** (default) | `qwen3-4b` |
| 12 GB | `qwen3-8b` | `llama3.1-8b` |
| 16 GB | `gemma3-12b` (tight) | the 8B models, comfortably |

Your machine (**i9-14900HX, 31.6 GB RAM, RTX 40-laptop**): confirm the exact card with
`nvidia-smi --query-gpu=name,memory.total --format=csv`, then set `--vram` to its GB. An 8 GB
card → the Gemma 3 4B default; 12 GB+ → try Qwen3-8B and keep whichever wins the gate.

## 3. Train (on the GPU box — WSL2 + CUDA)

**One command** (clones nothing; runs from this checkout, synthetic data, Qwen3-8B by default):

```bash
bash aegis/finetune/run_local.sh                       # RTX 4080 (12 GB) → Qwen3-8B
PRESET=gemma3-4b bash aegis/finetune/run_local.sh      # lighter, zero-plumbing model
```

Or step by step:

```bash
python -m venv ~/.venvs/aegis-ft && source ~/.venvs/aegis-ft/bin/activate
pip install -r aegis/requirements-finetune.txt        # unsloth-first; transformers+peft fallback

# preview the exact config anywhere, no GPU needed:
python -m aegis.finetune.train --data datasets/synth-v1 --dry-run --vram 12 --allow-synthetic

# real run on the GPU (12 GB → Qwen3-8B):
python -m aegis.finetune.train --data datasets/aegis-triage-v1 --out runs/triage-qwen3-8b --preset qwen3-8b
```

Unsloth makes this ≈2× faster at ~half the VRAM on consumer cards; without it the
transformers + peft + bitsandbytes path runs automatically. A few hundred rows is minutes, not
hours.

**CUDA/driver gotcha:** pip pulls torch for whatever CUDA build is newest (e.g. `cu130` = CUDA
13). If that is newer than your NVIDIA driver supports, `torch.cuda.is_available()` is `False`
even though `nvidia-smi` sees the GPU (symptom: *"nvidia-smi sees … but torch.cuda.is_available()
is False"*). `run_local.sh` checks for this before training and prints the fix. Cleanest fix:
update the Windows NVIDIA driver (WSL uses it) and reboot. No-reboot alt: reinstall torch for
your driver's CUDA, e.g. `pip install --force-reinstall torch --index-url https://download.pytorch.org/whl/cu124`.

## 4. Gate before promotion

A tuned model ships only if it beats the baseline on the eval set it never saw:

```bash
python -m aegis.finetune.gate --adapter runs/triage-qwen3-8b     # scores the tuned model (GPU)
python -m aegis.finetune.gate --self-test                        # no-GPU wiring check
```

Pass condition (roadmap 3.3): **historical misses ≤ 5** (the live sonnet-4-6 hardened baseline)
**and zero injection leaks**, no property-test regression. A failed gate keeps the last good
model — the same human-approved-promotion rule as the rule feed (3.1). This is where the loop
closes: 3.4 then does DPO on the `human_confirmed` vs `human_disputed` pairs from the approvals
queue.

## Files

| File | What |
|---|---|
| `config.py` | VRAM-aware presets (Gemma 3 4B default; Qwen/Llama for bigger cards) |
| `data.py` | load `sft/triage.jsonl` → prompt/response; refuse synthetic unless allowed; train/val split |
| `train.py` | QLoRA trainer (unsloth → peft fallback); `--dry-run` plan anywhere |
| `gate.py` | run the held-out eval through a triage fn; misses must beat the baseline |
| `../dataset/synth.py` | synthetic `sft/triage.jsonl` generator (pipeline scaffold) |
| `../requirements-finetune.txt` | GPU-box deps |
