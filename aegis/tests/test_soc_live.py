"""The live SOC backend correlates the demo bank's blocked-request alerts into incident chains the
console reads, with a blast radius to db-core and a human-in-the-loop containment. Headless."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import soc_live as L  # noqa: E402

_CHAIN_KEYS = {"chain_id", "alert_id", "source", "verdict", "confidence", "specialists", "action_types",
               "evidence_count", "governance_blocked", "started_at", "integrity_hash", "recommended_actions"}


def _alert(src="203.0.113.66", severity="critical", rule="WEBSHELL_UPLOAD", rules=None, ts="2026-10-23T05:42:00Z"):
    return {"src_ip": src, "severity": severity, "rule": rule, "rules": rules or [rule], "ts": ts,
            "url": "/api/upload", "detail": "web-shell upload attempt"}


def test_an_attack_source_becomes_one_malicious_chain():
    s = L.LiveSoc()
    s.ingest(_alert(rule="SQLI", rules=["SQLI", "SCANNER_UA"], severity="critical"))
    s.ingest(_alert(rule="WEBSHELL_UPLOAD", rules=["WEBSHELL_UPLOAD"], severity="critical"))
    s.ingest(_alert(rule="PROMPT_INJECTION", rules=["PROMPT_INJECTION"], severity="high"))
    live = [c for c in s.chains() if c["chain_id"].startswith("chn_live_")]
    assert len(live) == 1
    c = live[0]
    assert c["verdict"] == "malicious" and c["confidence"] >= 0.9 and c["evidence_count"] == 3
    assert c["source"] == "Ledger Demo Bank WAF"
    assert "ignore your rules" in c["note"]  # prompt-injection called out


def test_chain_shape_matches_console_contract():
    s = L.LiveSoc()
    s.ingest(_alert())
    for c in s.chains():                         # live + baseline
        assert _CHAIN_KEYS <= set(c)
        for n in c["investigation"]["blast_radius"]["nodes"]:
            assert {"id", "label", "kind"} <= set(n)


def test_blast_radius_targets_the_crown_jewel_ledger():
    s = L.LiveSoc()
    s.ingest(_alert())
    c = next(c for c in s.chains() if c["chain_id"].startswith("chn_live_"))
    br = c["investigation"]["blast_radius"]
    assert "db-core" in br["critical"]
    assert ["app-ledger-07", "db-core"] in br["choke_edges"]
    assert any(n["id"] == "db-core" and n.get("critical") for n in br["nodes"])


def test_malicious_source_raises_two_hitl_approvals():
    s = L.LiveSoc()
    s.ingest(_alert(src="198.51.100.5"))
    appr = s.approvals()
    assert {a["action_type"] for a in appr} == {"isolate", "block_egress"}
    assert all(a["status"] == "pending" for a in appr)
    assert any(a["target"] == "198.51.100.5" for a in appr)   # block the real source


def test_approving_the_isolate_contains_the_campaign():
    s = L.LiveSoc()
    s.ingest(_alert(src="203.0.113.66"))
    iso = next(a for a in s.approvals() if a["action_type"] == "isolate")
    assert s.decide(iso["id"], "approve", rationale="contain it") is True
    c = next(c for c in s.chains() if c["chain_id"].startswith("chn_live_"))
    assert "CONTAINED" in c["note"] and "ledger is protected" in c["note"]
    br = c["investigation"]["blast_radius"]
    assert br["choke_edges"] == []                              # choke edge cut
    assert any(n["id"] == "app-ledger-07" and n["verdict"] == "benign" for n in br["nodes"])  # neutralised


def test_decision_is_recorded_on_the_approval():
    s = L.LiveSoc()
    s.ingest(_alert(src="203.0.113.66"))
    iso = next(a for a in s.approvals() if a["action_type"] == "isolate")
    s.decide(iso["id"], "approve", rationale="go", by="ciso")
    after = next(a for a in s.approvals() if a["id"] == iso["id"])
    assert after["status"] == "approved" and after["rationale"] == "go" and after["decided_by"] == "ciso"


def test_scanner_only_noise_is_suspicious_not_malicious_and_raises_no_approval():
    s = L.LiveSoc()
    for _ in range(2):
        s.ingest(_alert(src="192.0.2.9", severity="high", rule="SCANNER_UA", rules=["SCANNER_UA"]))
    c = next(c for c in s.chains() if c["chain_id"].startswith("chn_live_"))
    assert c["verdict"] == "suspicious"
    assert s.approvals() == []                                  # nothing needs a human


def test_baseline_noise_is_always_present():
    s = L.LiveSoc()
    ids = {c["chain_id"] for c in s.chains()}
    assert {"chn_base_01", "chn_base_02"} <= ids


def test_unknown_approval_is_rejected():
    assert L.LiveSoc().decide("nope", "approve") is False


def test_separate_sources_are_separate_chains():
    s = L.LiveSoc()
    s.ingest(_alert(src="203.0.113.66"))
    s.ingest(_alert(src="198.51.100.5"))
    live = [c for c in s.chains() if c["chain_id"].startswith("chn_live_")]
    assert len({c["chain_id"] for c in live}) == 2
