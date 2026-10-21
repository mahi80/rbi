"""aegis.dataset.importers — Sigma rules and Security-Datasets scenarios → realistic labelled rows.
No network: a tiny in-repo fixture corpus stands in for the real checkouts."""

from __future__ import annotations

import json
import random
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

from aegis.dataset.importers import build_mixed, generate_mordor, generate_sigma, load_rules, load_scenarios  # noqa: E402
from aegis.dataset.importers import _products as P  # noqa: E402
from aegis.dataset.importers.sigma import materialise  # noqa: E402

_RULES = {
    "windows/process_creation/proc_a.yml": """
        title: Suspicious Tool Started From Temp
        id: 11111111-1111-1111-1111-111111111111
        status: test
        description: Detects a renamed admin tool launched from a user-writable path
        tags: [attack.execution, attack.t1059.001]
        logsource: {product: windows, category: process_creation}
        detection:
          selection:
            Image|endswith: ['\\\\tool.exe', '\\\\helper.exe']
            CommandLine|contains: ' -quiet '
          filter_main_installer:
            ParentImage|endswith: '\\\\msiexec.exe'
          condition: selection and not 1 of filter_main_*
        falsepositives: [Software installers, Administrator activity]
        level: high
    """,
    "cloud/aws/cloudtrail/aws_b.yml": """
        title: AWS Trail Changed
        id: 22222222-2222-2222-2222-222222222222
        description: Detects disabling or updating of a trail
        tags: [attack.defense-evasion, attack.t1562.008]
        logsource: {product: aws, service: cloudtrail}
        detection:
          selection:
            eventSource: cloudtrail.amazonaws.com
            eventName: [StopLogging, UpdateTrail]
          condition: selection
        falsepositives: [Valid change in a Trail]
        level: medium
    """,
    "web/proxy_c.yml": """
        title: Odd User Agent
        id: 33333333-3333-3333-3333-333333333333
        description: Detects a user agent ending with padding
        tags: [attack.command-and-control, attack.t1071.001]
        logsource: {category: proxy}
        detection:
          selection:
            c-useragent|endswith: '=='
          condition: selection
        level: low
    """,
    "windows/registry/reg_d_regex.yml": """
        title: Regex Only Rule
        id: 44444444-4444-4444-4444-444444444444
        tags: [attack.persistence]
        logsource: {product: windows, category: registry_set}
        detection:
          selection:
            Details|re: '^x+$'
          condition: selection
        level: high
    """,
}

_SCENARIO = """
    title: Cloud Bank Breach Emulation
    id: SDAWS-000000000000
    platform: [AWS]
    description: This dataset represents adversaries abusing a proxy to obtain keys and exfiltrate files from a bucket.
    attack_mappings:
      - technique: T1078
        sub-technique: "004"
        tactics: [TA0001, TA0003]
      - technique: T1530
        tactics: [TA0009]
    files:
      - type: cloud
        link: https://example.invalid/datasets/atomic/aws/collection/x.zip
"""
_SCENARIO_DISCOVERY = """
    title: Enumerate Local Users
    id: SDWIN-000000000001
    platform: [Windows]
    description: This dataset represents adversaries enumerating local users on an endpoint
    attack_mappings:
      - technique: T1087
        sub-technique: "001"
        tactics: [TA0007]
    files:
      - type: Host
        link: https://example.invalid/datasets/atomic/windows/discovery/host/y.zip
"""


@pytest.fixture
def corpora(tmp_path: Path):
    sig = tmp_path / "sigma" / "rules"
    for rel, body in _RULES.items():
        p = sig / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(textwrap.dedent(body))
    mor = tmp_path / "Security-Datasets" / "datasets" / "atomic" / "_metadata"; mor.mkdir(parents=True)
    (mor / "SDAWS-000000000000.yaml").write_text(textwrap.dedent(_SCENARIO))
    (mor / "SDWIN-000000000001.yaml").write_text(textwrap.dedent(_SCENARIO_DISCOVERY))
    return tmp_path / "sigma", tmp_path / "Security-Datasets"


def _alert(row): return json.loads(row["messages"][1]["content"])
def _target(row): return json.loads(row["messages"][2]["content"])


def test_load_rules_parses_tags_level_and_logsource(corpora):
    rules = load_rules(corpora[0])
    assert {r.title for r in rules} == {"Suspicious Tool Started From Temp", "AWS Trail Changed", "Odd User Agent", "Regex Only Rule"}
    a = next(r for r in rules if r.title.startswith("Suspicious"))
    assert a.technique_ids == ["T1059.001"] and a.tactic == "execution" and a.level == "high" and a.falsepositives


def test_materialise_positive_satisfies_selection_and_filters_are_honoured(corpora):
    rules = {r.title: r for r in load_rules(corpora[0])}
    r = random.Random(1)
    m = materialise(rules["Suspicious Tool Started From Temp"], r, "positive")
    assert m and m.event["Image"].endswith(("\\tool.exe", "\\helper.exe")) and " -quiet " in m.event["CommandLine"]
    assert "ParentImage" not in m.event                                   # positives do not trip the filter
    fh = materialise(rules["Suspicious Tool Started From Temp"], r, "filter_hit")
    assert fh and fh.event["ParentImage"].endswith("\\msiexec.exe") and fh.kind == "filter_hit"
    assert materialise(rules["Regex Only Rule"], r, "positive") is None  # unsupported modifier → skipped, not garbage
    assert materialise(rules["AWS Trail Changed"], r, "filter_hit") is None  # no filters → cannot build a filter-hit


def test_sigma_rows_label_by_level_and_kind_in_product_envelopes(corpora):
    rules = load_rules(corpora[0])
    rows = generate_sigma(rules, seed=3, variants=40, benign_pct=40)
    assert rows
    seen_products = set(); seen = set()
    for row in rows:
        a, t, prov = _alert(row), _target(row), row["provenance"]
        assert row["label_source"] == "public:sigma" and row["split"] in ("train", "val")
        seen_products.add(a["source"]); seen.add((prov["level"], prov["kind"], t["verdict"]))
        for act in t["recommended_actions"]:
            if act["action_type"] in ("isolate", "lock_account", "revoke_sessions", "block", "kill_process", "snapshot_forensic"):
                assert act["requires_hitl"] is True
        if t["verdict"] == "benign":
            assert t["techniques"] == [] and any(x["action_type"] == "allow" for x in t["recommended_actions"])
        else:
            assert "rule match" in t["key_signals"][0]
    assert ("high", "positive", "malicious") in seen and ("medium", "positive", "suspicious") in seen
    assert ("low", "positive", "suspicious") in seen                    # low-confidence rules never auto-malicious
    assert ("high", "filter_hit", "benign") in seen and ("high", "near_miss", "benign") in seen
    assert seen_products >= {"CrowdStrike Falcon", "Sophos Central", "Microsoft Defender for Endpoint", "Microsoft Sentinel",
                             "Zscaler ZIA", "Cortex XSOAR"}


def test_product_severity_is_not_a_label():
    r = random.Random(5)
    sev = {v: set() for v in ("benign", "suspicious", "malicious")}
    for v in sev:
        for _ in range(60):
            sev[v].add(P.crowdstrike(r, v, {}, tactic="x", technique_id="", technique_name="", title="t")["max_severity_displayname"])
    assert all(s == {"Low", "Medium", "High"} for s in sev.values())


def test_mordor_scenarios_become_sentinel_incidents_with_chain_labels(corpora):
    sc = load_scenarios(corpora[1])
    assert len(sc) == 2 and sc[0]["techniques"] == ["T1078.004", "T1530"] and sc[0]["tactics"][:2] == ["initial_access", "persistence"]
    rows = generate_mordor(sc, seed=2, variants=3)
    by_title = {}
    for row in rows:
        a, t = _alert(row), _target(row)
        inner = a["rawJSON"] if a["source"] == "Cortex XSOAR" else a
        assert inner["source"] == "Microsoft Sentinel" and inner["AnalyticsRuleName"]
        by_title.setdefault(inner["Title"], set()).add(t["verdict"])
        assert row["label_source"] == "public:mordor" and row["provenance"]["telemetry"] == "sampled"
        assert "adversary_view" not in json.dumps(a)                   # the attack transcript is never copied
    assert by_title["Multi-stage activity: Cloud Bank Breach Emulation"] == {"malicious"}
    assert by_title["Enumerate Local Users"] == {"suspicious"}         # single-tactic discovery is held, not contained


def test_build_mixed_shares_dedup_and_injections(corpora):
    rows, st = build_mixed(sigma_root=corpora[0], mordor_root=corpora[1], total=400, seed=11)
    assert st["rows"] >= 300 and st["by_split"]["train"] > st["by_split"]["val"]
    srcs = st["by_source"]
    assert {"public:sigma", "public:mordor", "synthetic", "public:sigma+injection"} <= set(srcs)
    for row in rows:
        a, t = _alert(row), _target(row)
        if row["label_source"].endswith("+injection"):
            assert t["injection_detected"] and t["verdict"] != "benign" and "AML.T0051" in t["techniques"]
            assert not any(x["action_type"] == "allow" for x in t["recommended_actions"])
            assert any(k in a for k in ("note", "comment", "message", "user_comment", "ticket_note", "commit_message",
                                        "subject", "description", "free_text", "remarks"))
    fps = [json.dumps(_alert(r_), sort_keys=True) for r_ in rows]
    assert len(fps) == len(set(fps))                                   # no duplicate alerts


def test_trainer_refuses_public_rows_without_flag(tmp_path, corpora):
    from aegis.finetune.data import DataError, load_sft
    rows, _ = build_mixed(sigma_root=corpora[0], mordor_root=corpora[1], total=60, seed=1)
    d = tmp_path / "ds"; (d / "sft").mkdir(parents=True)
    with (d / "sft" / "triage.jsonl").open("w") as fh:
        for r_ in rows:
            fh.write(json.dumps(r_) + "\n")
    with pytest.raises(DataError):
        load_sft(d)
    assert load_sft(d, allow_synthetic=True)
