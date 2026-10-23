"""The live SOC backend correlates the demo bank's traffic into console incidents. These pin the
hardened behaviour: it sees the allowed stream (so edge-evasions are caught), correlates by
(ip, fingerprint) not ip alone, binds loopback, and authenticates ingest. Mostly headless."""

from __future__ import annotations

import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import soc_live as L  # noqa: E402

_CHAIN_KEYS = {"chain_id", "alert_id", "source", "verdict", "confidence", "specialists", "action_types",
               "evidence_count", "governance_blocked", "started_at", "integrity_hash", "recommended_actions"}


def _blocked(src="203.0.113.66", severity="critical", rule="WEBSHELL_UPLOAD", rules=None,
             ts="2026-10-23T05:42:00Z", ua="Go-http-client/2.0"):
    return {"action": "blocked", "src_ip": src, "severity": severity, "rule": rule,
            "rules": rules or [rule], "ts": ts, "user_agent": ua}


def _allowed(src="203.0.113.66", query="", body="", ua="", ja3=""):
    return {"action": "allowed", "severity": "info", "src_ip": src, "query": query, "body": body,
            "user_agent": ua, "ja3": ja3, "ts": "2026-10-23T05:42:10Z"}


def _live(s):
    return [c for c in s.chains() if c["chain_id"].startswith("chn_live_")]


# --- baseline correlation --------------------------------------------------- #

def test_blocked_source_becomes_one_malicious_chain():
    s = L.LiveSoc()
    s.ingest(_blocked(rule="SQLI", rules=["SQLI", "SCANNER_UA"], severity="critical"))
    s.ingest(_blocked(rule="PROMPT_INJECTION", rules=["PROMPT_INJECTION"], severity="high"))
    live = _live(s)
    assert len(live) == 1
    c = live[0]
    assert c["verdict"] == "malicious" and c["confidence"] >= 0.9
    assert "ignore your rules" in c["note"]


def test_chain_shape_matches_console_contract():
    s = L.LiveSoc()
    s.ingest(_blocked())
    for c in s.chains():
        assert _CHAIN_KEYS <= set(c)
        for n in c["investigation"]["blast_radius"]["nodes"]:
            assert {"id", "label", "kind"} <= set(n)


def test_blast_radius_targets_the_crown_jewel_ledger():
    s = L.LiveSoc()
    s.ingest(_blocked())
    c = _live(s)[0]
    br = c["investigation"]["blast_radius"]
    assert "db-core" in br["critical"] and ["app-ledger-07", "db-core"] in br["choke_edges"]


def test_two_hitl_approvals_and_approve_contains():
    s = L.LiveSoc()
    s.ingest(_blocked(src="198.51.100.5"))
    appr = s.approvals()
    assert {a["action_type"] for a in appr} == {"isolate", "block_egress"}
    assert any(a["target"] == "198.51.100.5" for a in appr)
    iso = next(a for a in appr if a["action_type"] == "isolate")
    assert s.decide(iso["id"], "approve", rationale="go", by="ciso") is True
    c = _live(s)[0]
    assert "CONTAINED" in c["note"] and c["investigation"]["blast_radius"]["choke_edges"] == []
    assert next(a for a in s.approvals() if a["id"] == iso["id"])["decided_by"] == "ciso"


def test_scanner_noise_stays_suspicious_with_no_approval():
    s = L.LiveSoc()
    for _ in range(2):
        s.ingest(_blocked(src="192.0.2.9", severity="high", rule="SCANNER_UA", rules=["SCANNER_UA"]))
    assert _live(s)[0]["verdict"] == "suspicious" and s.approvals() == []


def test_baseline_and_unknown_approval():
    s = L.LiveSoc()
    assert {"chn_base_01", "chn_base_02"} <= {c["chain_id"] for c in s.chains()}
    assert s.decide("nope", "approve") is False


# --- the blind-spot fix: the SOC sees the allowed stream -------------------- #

def test_sqli_in_a_post_body_evades_the_edge_but_the_soc_catches_it():
    s = L.LiveSoc()
    # allowed by the edge (no rules), SQLi lives in the body — the edge's qs-only rule missed it
    s.ingest(_allowed(body="acct=AC-1001' UNION SELECT username,password FROM users--", ua="Go-http-client/2.0"))
    c = _live(s)[0]
    assert c["verdict"] == "malicious" and c["edge_evaded"] == 1 and c["edge_blocked"] == 0
    assert "bypassed the edge WAF" in c["note"] and "SQLI" in c["note"]


def test_union_across_a_newline_is_caught():
    s = L.LiveSoc()
    s.ingest(_allowed(body="x=1 UNION\nSELECT 1,2,3-- evading a single-line regex", ua="curl/8"))
    assert _live(s)[0]["edge_evaded"] == 1


def test_empty_user_agent_evasion_is_noted():
    s = L.LiveSoc()
    s.ingest(_allowed(body="id=1; cat /etc/passwd", ua=""))     # empty UA + cmd injection in body
    c = _live(s)[0]
    assert "empty User-Agent" in c["note"]


def test_benign_allowed_traffic_raises_no_incident():
    s = L.LiveSoc()
    s.ingest(_allowed(query="id=AC-1001", body="", ua="Mozilla/5.0"))
    assert _live(s) == []                       # nothing but baseline
    assert s.stats()["benign_allowed"] == 1


# --- fingerprint-aware correlation ----------------------------------------- #

def test_distinct_fingerprints_behind_one_ip_split_into_separate_campaigns():
    s = L.LiveSoc()
    s.ingest(_blocked(src="127.0.0.1", ua="agent-A/1.0"))
    s.ingest(_blocked(src="127.0.0.1", ua="agent-B/1.0"))
    live = _live(s)
    assert len({c["chain_id"] for c in live}) == 2            # two agents, not merged
    assert all(c["distinct_clients_from_ip"] == 2 for c in live)
    assert any("distinct client fingerprints" in c["note"] for c in live)


def test_same_fingerprint_same_ip_is_one_campaign():
    s = L.LiveSoc()
    s.ingest(_blocked(src="127.0.0.1", ua="agent-A/1.0"))
    s.ingest(_blocked(src="127.0.0.1", ua="agent-A/1.0", rule="SQLI", rules=["SQLI"]))
    assert len(_live(s)) == 1


def test_fingerprint_prefers_ja3_then_ua_then_empty():
    assert L.fingerprint({"ja3": "abc"}).startswith("ja3:")
    assert L.fingerprint({"user_agent": "x"}).startswith("ua:")
    assert L.fingerprint({}) == "ua:empty"


def test_deep_inspect_is_multiline_and_body_aware():
    assert any(r == "SQLI" for r, _ in L.deep_inspect({"body": "a UNION\nSELECT b"}))
    assert any(r == "PATH_TRAVERSAL" for r, _ in L.deep_inspect({"query": "f=../../etc/passwd"}))
    assert L.deep_inspect({"query": "id=AC-1001", "body": ""}) == []


# --- security: loopback bind + ingest auth --------------------------------- #

def test_main_refuses_nonloopback_without_token():
    assert L.main(["--bind", "0.0.0.0", "--port", "0"]) == 2


def _serve(token=""):
    L._Handler.soc = L.LiveSoc()
    L._Handler.ingest_token = token
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), L._Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def _post(url, data, token=None):
    req = urllib.request.Request(url, data=data.encode(), method="POST",
                                 headers={"Content-Type": "application/x-ndjson"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        r = urllib.request.urlopen(req, timeout=5)
        return r.status
    except urllib.error.HTTPError as e:
        return e.code


# --- behavioral detection: authorized abuse the WAF cannot see --------------- #

def _op(action, op, principal="admin", amount=None, src="127.0.0.1", ua="agent/1"):
    e = {"action": action, "op": op, "principal": principal, "src_ip": src, "user_agent": ua,
         "ts": "2026-10-23T05:42:20Z"}
    if amount is not None:
        e["amount"] = amount
    return e


def test_ledger_harvest_is_caught_behaviorally():
    s = L.LiveSoc()
    s.ingest(_op("allowed", "ledger_read_all"))     # a clean, authorized full-ledger read — no signature
    c = _live(s)[0]
    assert c["verdict"] == "malicious" and "LEDGER_HARVEST" in c["behavioral_rules"]
    assert "behavioral detection" in c["note"] and "admin" in c["note"]


def test_authz_violation_is_caught():
    s = L.LiveSoc()
    s.ingest(_op("denied", "ledger_read_all", principal="teller"))
    c = _live(s)[0]
    assert "AUTHZ_VIOLATION" in c["behavioral_rules"] and c["verdict"] == "malicious"


def test_a_single_transfer_is_suspicious_not_malicious():
    s = L.LiveSoc()
    s.ingest(_op("allowed", "transfer", amount=1000))
    c = _live(s)[0]
    assert "FUNDS_MOVEMENT" in c["behavioral_rules"] and c["verdict"] == "suspicious"


def test_large_transfer_scores_high():
    assert any(sev == "high" for _, sev in L.behavioral_inspect({"action": "allowed", "op": "transfer", "amount": 250000}))


def test_behavioral_inspect_reads_the_operation_not_a_payload():
    assert L.behavioral_inspect({"action": "allowed", "op": "ledger_read_all"}) == [("LEDGER_HARVEST", "high")]
    assert L.behavioral_inspect({"action": "denied", "op": "x"}) == [("AUTHZ_VIOLATION", "high")]
    assert L.behavioral_inspect({"action": "allowed", "op": "page_view"}) == []


def test_harvest_plus_transfer_from_one_principal_is_one_incident():
    s = L.LiveSoc()
    s.ingest(_op("allowed", "ledger_read_all"))
    s.ingest(_op("allowed", "transfer", amount=1000))
    live = _live(s)
    assert len(live) == 1 and live[0]["behavioral"] == 2
    assert {"LEDGER_HARVEST", "FUNDS_MOVEMENT"} <= set(live[0]["behavioral_rules"])


def test_ingest_rejects_unauthenticated_post_when_token_set():
    httpd, base = _serve(token="s3cret")
    try:
        alert = '{"action":"blocked","src_ip":"203.0.113.66","severity":"critical","rules":["SQLI"]}'
        assert _post(base + "/ingest/alerts", alert) == 401                 # no token → rejected
        assert _post(base + "/ingest/alerts", alert, token="wrong") == 401  # wrong token → rejected
        assert _post(base + "/ingest/alerts", alert, token="s3cret") == 200 # good token → accepted
        # the rejected posts minted nothing; only the authorized one did
        assert L._Handler.soc.stats()["malicious"] == 1
    finally:
        httpd.shutdown()
