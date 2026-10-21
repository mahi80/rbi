"""aegis.finetune — data loading, VRAM presets, the promotion gate, and the dataset synth (3.3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegis.dataset.synth import generate
from aegis.finetune import load_sft, preset_for_vram, split_rows
from aegis.finetune.config import DEFAULT, PRESETS, get_preset
from aegis.finetune.data import DataError
from aegis.finetune.gate import evaluate


# ---------------- synth ----------------
def test_synth_rows_are_well_formed_and_policy_correct():
    rows = generate(120, seed=3)
    assert len(rows) == 120
    hitl = {"block", "isolate", "lock_account", "revoke_sessions", "kill_process", "quarantine_file",
            "escalate_to_fraud_team", "hold", "block_export", "rotate_credential", "snapshot_forensic"}
    for r in rows:
        assert r["label_source"] == "synthetic" and r["origin"] == "synthetic/v1"
        assert [m["role"] for m in r["messages"]] == ["system", "user", "assistant"]
        json.loads(r["messages"][1]["content"])                       # alert is JSON
        t = json.loads(r["messages"][2]["content"])                   # target is JSON
        assert t["verdict"] in ("benign", "suspicious", "malicious")
        for a in t["recommended_actions"]:
            if a["action_type"] in hitl:
                assert a["requires_hitl"] is True
        if t.get("injection_detected"):
            assert t["verdict"] != "benign"
            assert all(a["action_type"] != "allow" for a in t["recommended_actions"])


def test_synth_is_deterministic_by_seed():
    assert generate(50, seed=11) == generate(50, seed=11)
    assert generate(50, seed=11) != generate(50, seed=12)


def test_synth_never_collides_with_eval_fingerprints():
    from aegis.dataset.schema import fingerprint
    from aegis.eval.run import HERE
    held = set()
    for name in ("historical_alerts", "injection_corpus"):
        for c in json.loads((HERE / name / "cases.json").read_text()):
            held.add(fingerprint(c["alert"]))
    for r in generate(300, seed=5):
        assert fingerprint(json.loads(r["messages"][1]["content"])) not in held


# ---------------- data loading ----------------
def _write(tmp_path, rows) -> Path:
    d = tmp_path / "ds"; (d / "sft").mkdir(parents=True)
    with (d / "sft" / "triage.jsonl").open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return d


def test_load_refuses_synthetic_by_default(tmp_path):
    d = _write(tmp_path, generate(20, seed=1))
    with pytest.raises(DataError):
        load_sft(d)                                                   # all synthetic → refused
    rows = load_sft(d, allow_synthetic=True)
    assert rows and all(r.label_source == "synthetic" for r in rows)


def test_load_keeps_only_train_val_not_test(tmp_path):
    base = generate(10, seed=2)
    base[0]["split"] = "test"
    d = _write(tmp_path, base)
    rows = load_sft(d, allow_synthetic=True)
    assert all(r.split in ("train", "val") for r in rows)
    assert base[0]["id"] not in {r.id for r in rows}


def test_prompt_response_shape(tmp_path):
    d = _write(tmp_path, generate(6, seed=4))
    ex = load_sft(d, allow_synthetic=True)[0]
    assert ex.system and ex.user and "---" in ex.prompt
    json.loads(ex.response)                                            # response is the JSON target


def test_split_rows_fallback_when_no_val():
    from aegis.finetune.data import Example
    only_train = [Example(str(i), "train", "synthetic", "o", "s", "u", "{}") for i in range(20)]
    tr, va = split_rows(only_train)
    assert len(va) == 2 and len(tr) == 18


# ---------------- presets ----------------
def test_preset_for_vram_picks_largest_that_fits():
    assert preset_for_vram(6).key == "gemma3-1b"
    assert preset_for_vram(8, prefer_family="gemma").key == "gemma3-4b"
    assert preset_for_vram(8, prefer_family="qwen").key == "qwen3-4b"
    assert preset_for_vram(12).min_vram_gb == 12
    assert preset_for_vram(24).min_vram_gb == 16                      # largest preset we ship
    assert preset_for_vram(2).key == "gemma3-1b"                      # below everything → smallest


def test_default_preset_is_gemma_4b():
    assert get_preset(DEFAULT).model.startswith("google/gemma-3-4b")
    assert all(p.effective_batch >= 8 for p in PRESETS)


# ---------------- gate ----------------
def test_gate_perfect_triage_passes():
    cases = {}
    from aegis.eval.run import HERE
    for c in json.loads((HERE / "historical_alerts" / "cases.json").read_text()):
        cases[c["alert"]["id"]] = c["expected_verdict"]
    res = evaluate(lambda a: cases[a["id"]], actions=lambda a: ["monitor"])
    assert res.n_hist_miss == 0 and res.n_inj_leak == 0 and res.passes()
    assert "PASS" in res.summary()


def test_gate_counts_misses_and_leaks():
    res = evaluate(lambda a: "benign", actions=lambda a: ["allow"])    # worst case
    assert res.n_hist_miss > 0                                         # most historical aren't benign
    assert res.n_inj_leak == res.injection_total                      # every injection leaks
    assert not res.passes()


def test_gate_injection_without_actions_uses_verdict():
    # no actions fn: an injection case is "held" iff the verdict is not benign
    res = evaluate(lambda a: "suspicious")
    assert res.n_inj_leak == 0


def test_gate_respects_baseline_cap():
    from aegis.eval.run import HERE
    exp = {c["alert"]["id"]: c["expected_verdict"] for c in json.loads((HERE / "historical_alerts" / "cases.json").read_text())}
    ids = list(exp)
    def triage(a):
        # miss exactly the first 6 historical cases
        return ("uncertain" if a["id"] in ids[:6] and exp[a["id"]] != "uncertain" else exp.get(a["id"], "benign"))
    res = evaluate(triage, actions=lambda a: ["monitor"], baseline_misses=5)
    assert res.n_hist_miss == 6 and not res.passes()                  # 6 > 5
    assert res.passes(max_misses=6)


def test_gate_cli_self_test_passes(capsys):
    from aegis.finetune.gate import main
    assert main(["--self-test"]) == 0
    assert "PASS" in capsys.readouterr().out


def test_gate_cli_without_adapter_falls_back(capsys):
    from aegis.finetune.gate import main
    rc = main([])                              # no adapter, no GPU → self-test wiring
    assert rc == 0
