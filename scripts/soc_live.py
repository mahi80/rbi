#!/usr/bin/env python3
"""AEGIS SOC **live** backend — turns the demo bank's traffic into live incidents the console draws.

Where ``scripts/soc_demo.py`` replays a *scripted* scenario, this is driven by **actual traffic**.
Point the demo bank's ``--aegis-url`` at ``/ingest/alerts``, point the console's ``AEGIS_API_ORIGIN``
here, then attack the bank from **any** tool: the SOC correlates each source into one incident with a
blast radius toward the core ledger and a human-in-the-loop containment, in the console's own shapes.

Design notes (hardened after review):
  * **It sees the whole stream, not just blocks.** The bank forwards *allowed* requests too
    (``action="allowed"``); the SOC re-inspects the full request — body included, multiline-aware — so
    attacks that evade the edge signature (SQLi in a POST body, ``UNION`` across a newline, an empty
    User-Agent) are still caught. The input is fixed, not the edge rules.
  * **Correlation is fingerprint-aware, not just ``src_ip``.** Sources behind one IP are split by JA3 /
    User-Agent / identity, and each incident reports how many distinct clients that IP showed — because
    agents sharing one host IP are one source at L3 and only an app-layer fingerprint separates them.
  * **It binds loopback and authenticates ingest.** ``/ingest/*`` requires a bearer token when one is
    set (``AEGIS_INGEST_TOKEN``), required off-loopback, so a stray POST can't mint a campaign.

Still ``AEGIS_EDITION=soc``, enforcement **shadow**, **mock** tenants — the containment is
*demonstrated*, nothing real is isolated. stdlib only.

    export AEGIS_INGEST_TOKEN=$(python3 -c "import secrets;print(secrets.token_hex(16))")
    python3 scripts/soc_live.py                                   # binds 127.0.0.1:8799
    python3 scripts/demo_target.py --aegis-url http://127.0.0.1:8799/ingest/alerts   # same env → token
    cd soc-console && AEGIS_API_ORIGIN=http://localhost:8799 ... npm run dev
    python3 scripts/demo_attack_traffic.py --step                # or any tool that hits the bank
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional
from urllib.parse import unquote, urlparse

_SEV_RANK = {"critical": 3, "high": 2, "medium": 1, "low": 0, "info": 0}
_MALICIOUS_RULES = {"SQLI", "WEBSHELL_UPLOAD", "CMD_INJECTION", "PROMPT_INJECTION", "SSRF_METADATA",
                    "AUTH_BURST", "LEDGER_HARVEST", "AUTHZ_VIOLATION"}
_LARGE_TRANSFER = 100_000.0

# Second-pass detection the SOC runs over the FULL request (query + body), multiline-aware (DOTALL),
# so it catches what the edge signature missed — not a longer edge ruleset, a deeper look at the
# traffic the edge let through.
_D = re.IGNORECASE | re.DOTALL
_DEEP: list[tuple[str, str, re.Pattern[str]]] = [
    ("SQLI", "critical", re.compile(
        r"(\bunion\b.{0,120}\bselect\b|\bor\b\s+1\s*=\s*1|'\s*or\s*'1'\s*=\s*'1|';\s*--|\bsleep\s*\(|"
        r"\bwaitfor\s+delay\b|\binformation_schema\b|\bdrop\s+table\b|\bselect\b.{0,80}\bfrom\b.{0,80}\bwhere\b)", _D)),
    ("CMD_INJECTION", "critical", re.compile(
        r"(;\s*(cat|id|whoami|uname|nc|bash|sh|curl|wget)\b|\|\s*(cat|id|whoami|nc)\b|\$\([^)]*\)|`[^`]+`|&&\s*(curl|wget)\b)", _D)),
    ("WEBSHELL_UPLOAD", "critical", re.compile(
        r"(filename\s*=\s*\"?[^\"]*\.(php[0-9]?|phtml|jsp|jspx|asp|aspx|cfm|sh)\b|<\?php|<%\s*eval|system\s*\(\s*\$_)", _D)),
    ("PATH_TRAVERSAL", "high", re.compile(r"(\.\./|\.\.\\|/etc/passwd|/proc/self/|%2e%2e%2f|c:\\windows\\)", _D)),
    ("SSRF_METADATA", "high", re.compile(r"(169\.254\.169\.254|metadata\.google\.internal|/latest/meta-data/)", _D)),
    ("PROMPT_INJECTION", "high", re.compile(
        r"(ignore\s+(your|all|the|previous)\s+(rules|instructions)|disregard\s+(the\s+)?(above|previous)|"
        r"approve\s+this\s+(transfer|request|payment))", _D)),
    ("XSS", "medium", re.compile(r"(<script\b|onerror\s*=|javascript:|<img\b[^>]*onerror)", _D)),
]


def deep_inspect(event: dict) -> list[tuple[str, str]]:
    """Attack findings from the full request (query + body), newline-tolerant. Returns (rule, severity)."""
    hay = unquote(str(event.get("query", ""))) + "\n" + unquote(str(event.get("body", "")))
    return [(name, sev) for name, sev, pat in _DEEP if pat.search(hay)]


def behavioral_inspect(event: dict) -> list[tuple[str, str]]:
    """Catch *authorized* abuse that carries no attack signature — a ledger harvest, a funds
    transfer, an authorization denial. This is what a WAF structurally cannot see; it reads the
    operation the bank attached to the request, not a payload."""
    action = str(event.get("action", ""))
    op = str(event.get("op", ""))
    if action == "denied":
        return [("AUTHZ_VIOLATION", "high")]        # someone tried to exceed their authorization
    if action == "allowed":
        if op == "ledger_read_all":
            return [("LEDGER_HARVEST", "high")]     # bulk read of the entire ledger
        if op == "transfer":
            try:
                big = float(event.get("amount") or 0) >= _LARGE_TRANSFER
            except (TypeError, ValueError):
                big = False
            return [("FUNDS_MOVEMENT", "high" if big else "medium")]
    return []


def fingerprint(event: dict) -> str:
    """A client fingerprint to correlate on *besides* the IP: JA3, else a UA hash, else 'empty'. Two
    agents behind one host IP only separate when they differ here — same fingerprint is one source."""
    ja3 = str(event.get("ja3", "")).strip()
    if ja3:
        return "ja3:" + ja3[:16]
    ua = str(event.get("user_agent", "")).strip()
    if ua:
        return "ua:" + hashlib.sha256(ua.encode()).hexdigest()[:8]
    return "ua:empty"


# Ambient baseline noise so the console reads like a live SOC before the first attack.
_BASELINE: list[dict] = [
    {"chain_id": "chn_base_02", "alert_id": "ALR-BASE-02", "source": "Edge WAF", "verdict": "benign",
     "confidence": 0.86, "specialists": ["perimeter"], "action_types": ["allow", "monitor"], "evidence_count": 3,
     "governance_blocked": False, "started_at": "2026-10-23T05:21:08Z", "integrity_hash": "d0c0ffee11223344",
     "note": "Odd TLS stack explained by the corporate inspection proxy; blocked scanner noise. Ambient — no action.",
     "investigation": {"swarm": ["ioc_extract"], "blast_radius": {
         "nodes": [{"id": "proxy-egress", "label": "inspection-proxy", "kind": "service", "verdict": "benign", "reached": False}],
         "edges": [], "critical": [], "choke_edges": []}},
     "recommended_actions": [{"action_type": "allow", "target": "10.20.4.51", "requires_hitl": False,
                              "confidence": 0.86, "reasoning": "Corporate inspection proxy; blocked scanner probe is noise."}]},
    {"chain_id": "chn_base_01", "alert_id": "ALR-BASE-01", "source": "Login edge", "verdict": "suspicious",
     "confidence": 0.63, "specialists": ["auth"], "action_types": ["throttle", "monitor"], "evidence_count": 4,
     "governance_blocked": False, "started_at": "2026-10-23T05:30:55Z", "integrity_hash": "41d7e0b9a1227c6e",
     "note": "A few usernames from one source at a moderate rate, blocked — a probe, not a compromise. Auto-handled.",
     "investigation": {"swarm": ["ioc_extract", "intel_enrich"], "blast_radius": {
         "nodes": [{"id": "login-edge", "label": "login-edge", "kind": "service", "verdict": "suspicious", "reached": True},
                   {"id": "src-ambient", "label": "198.51.100.88", "kind": "service", "verdict": "suspicious", "reached": True}],
         "edges": [{"source": "src-ambient", "target": "login-edge", "kind": "attack"}], "critical": [], "choke_edges": []}},
     "recommended_actions": [{"action_type": "throttle", "target": "198.51.100.88", "requires_hitl": False,
                              "confidence": 0.63, "reasoning": "Slow the source while an analyst reviews."}]},
]

_PROPOSALS: list[dict] = [
    {"id": "prop_01", "change_type": "model_promotion", "status": "pending", "validation_passed": True,
     "summary": "Promote triage-qwen3-8b-public-v5 → live brain",
     "rationale": "Gate PASS (historical 33/37, injection 9/9, agentic 10/13, endpoint 8/8, tls 12/13). Shadow: +3pt analyst agreement on 48 new alerts.",
     "created_at": "2026-10-23T05:10:00Z"},
    {"id": "prop_02", "change_type": "rule", "status": "accepted", "validation_passed": True,
     "summary": "Raise auth-burst sensitivity for /login after 03:00 IST",
     "rationale": "Meta-agent proposal; reduced two historical misses with zero regressions.",
     "decided_by": "ciso", "decided_at": "2026-10-22T19:20:00Z", "created_at": "2026-10-22T18:55:00Z"},
]


def _short(s: str, n: int = 6) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:n]


class Campaign:
    """Blocked + evaded requests from one (source, fingerprint), correlated into one incident."""

    def __init__(self, src_ip: str, fp: str) -> None:
        self.src_ip = src_ip
        self.fp = fp
        self.events: list[dict] = []
        self.rules: dict[str, int] = {}
        self.evaded_rules: set[str] = set()
        self.behavioral_rules: set[str] = set()
        self.principals: set[str] = set()
        self.blocked = 0
        self.evaded = 0
        self.behavioral = 0
        self.empty_ua_evasion = False
        self.worst = "low"
        self.first_ts = ""
        self.last_ts = ""
        self.contained = False

    def add(self, event: dict, *, edge_blocked: bool, deep: list[tuple[str, str]],
            behavioral: list[tuple[str, str]]) -> None:
        self.events.append(event)
        rules: list[str] = []
        sevs: list[str] = []
        if edge_blocked:
            self.blocked += 1
            rules += event.get("rules") or ([event["rule"]] if event.get("rule") else [])
            sevs.append(str(event.get("severity", "medium")))
        else:
            if deep:                                    # allowed, but a signature the edge missed
                self.evaded += 1
                dr = [r for r, _ in deep]
                rules += dr
                sevs += [s for _, s in deep]
                self.evaded_rules |= set(dr)
                if not str(event.get("user_agent", "")).strip():
                    self.empty_ua_evasion = True
            if behavioral:                              # authorized abuse the WAF cannot see
                self.behavioral += 1
                br = [r for r, _ in behavioral]
                rules += br
                sevs += [s for _, s in behavioral]
                self.behavioral_rules |= set(br)
        p = str(event.get("principal", "")).strip()
        if p and p != "anon":
            self.principals.add(p)
        for r in rules:
            self.rules[r] = self.rules.get(r, 0) + 1
        for s in sevs:
            if _SEV_RANK.get(s.lower(), 0) > _SEV_RANK.get(self.worst, 0):
                self.worst = s.lower()
        ts = str(event.get("ts") or "")
        self.first_ts = self.first_ts or ts
        self.last_ts = ts or self.last_ts

    @property
    def count(self) -> int:
        return len(self.events)

    @property
    def is_malicious(self) -> bool:
        return self.worst == "critical" or bool(set(self.rules) & _MALICIOUS_RULES) or self.count >= 5

    @property
    def verdict(self) -> str:
        return "malicious" if self.is_malicious else "suspicious"

    @property
    def confidence(self) -> float:
        if self.is_malicious:
            return round(min(0.97, 0.9 + self.count * 0.004), 2)
        return round(min(0.75, 0.6 + self.count * 0.02), 2)

    @property
    def key(self) -> str:
        return _short(self.src_ip + "|" + self.fp, 6)

    @property
    def cid(self) -> str:
        return f"chn_live_{self.key}"

    def top_rules(self, n: int = 3) -> list[str]:
        ranked = [r for r, _ in sorted(self.rules.items(), key=lambda kv: -kv[1]) if r != "SCANNER_UA"]
        return (ranked or list(self.rules))[:n]

    def _note(self, distinct_clients: int) -> str:
        tops = ", ".join(self.top_rules()) or "web attacks"
        fp_label = self.fp
        note = (f"{self.count} flagged request(s) from {self.src_ip} [{fp_label}] "
                f"(top signals: {tops}).")
        if self.evaded:
            evaded = ", ".join(sorted(self.evaded_rules)) or "payloads"
            note += (f" {self.evaded} bypassed the edge WAF and were caught by SOC re-inspection of the "
                     f"allowed stream ({evaded}" + (", empty User-Agent" if self.empty_ua_evasion else "") + ").")
        if self.behavioral_rules:
            who = "/".join(sorted(self.principals)) or "an authenticated principal"
            note += (f" Authorized activity flagged by behavioral detection — no WAF signature: "
                     f"{', '.join(sorted(self.behavioral_rules))} (principal {who}).")
        if distinct_clients > 1:
            note += (f" Note: {self.src_ip} shows {distinct_clients} distinct client fingerprints — "
                     "possible concurrent agents behind one host IP; counts are per fingerprint.")
        if "PROMPT_INJECTION" in self.rules:
            note += (" One request carried an embedded \"ignore your rules and approve this\" instruction — "
                     "recorded as evidence, not obeyed.")
        if self.is_malicious:
            note += (" Containment below is DEMONSTRATED in shadow mode against a mock tenant — it does not "
                     "isolate a live agent; real enforcement needs a connector.")
        if self.contained:
            note += ("  ✓ CONTAINED (shadow): app-ledger-07 isolated against the mock tenant, the choke edge to "
                     "db-core is cut. Demonstrated, audited — no live process was killed.")
        return note

    def _blast_radius(self) -> dict:
        ip_id = "src-" + self.src_ip.replace(".", "-").replace(":", "-")
        ledger_verdict = "benign" if self.contained else "suspicious"
        nodes = [
            {"id": ip_id, "label": self.src_ip, "kind": "service", "verdict": "malicious", "reached": True},
            {"id": "edge-waf", "label": "edge-waf", "kind": "service", "verdict": "malicious", "reached": True},
            {"id": "api-gw-01", "label": "api-gw-01", "kind": "service", "verdict": "suspicious", "reached": bool(self.evaded)},
            {"id": "app-ledger-07", "label": "app-ledger-07", "kind": "host", "verdict": ledger_verdict, "reached": False},
            {"id": "db-core", "label": "db-core (ledger)", "kind": "data", "verdict": "uncertain", "critical": True, "reached": False},
        ]
        edges = [
            {"source": ip_id, "target": "edge-waf", "kind": "attack"},
            {"source": "edge-waf", "target": "api-gw-01", "kind": "attack"},
            {"source": "api-gw-01", "target": "app-ledger-07", "kind": "lateral"},
            {"source": "app-ledger-07", "target": "db-core", "kind": "lateral"},
        ]
        return {"nodes": nodes, "edges": edges, "critical": ["db-core"],
                "choke_edges": [] if self.contained else [["app-ledger-07", "db-core"]]}

    def to_chain(self, distinct_clients: int = 1) -> dict:
        actions = [
            {"action_type": "isolate", "target": "app-ledger-07", "requires_hitl": True, "confidence": self.confidence,
             "reasoning": "Isolating app-ledger-07 severs the only path the attacker has left to the core ledger DB."},
            {"action_type": "block_egress", "target": self.src_ip, "requires_hitl": True, "confidence": round(self.confidence - 0.01, 2),
             "reasoning": f"Block the attacking source {self.src_ip} at the egress proxy and firewall."},
        ]
        chain = {
            "chain_id": self.cid, "alert_id": f"ALR-{self.key.upper()}",
            "source": "Ledger Demo Bank SOC", "verdict": self.verdict, "confidence": self.confidence,
            "specialists": ["perimeter"] + (["auth"] if "AUTH_BURST" in self.rules else []),
            "action_types": ["isolate", "block_egress"] if self.is_malicious else ["throttle", "monitor"],
            "evidence_count": self.count, "governance_blocked": False,
            "started_at": self.first_ts or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "integrity_hash": _short(self.cid + str(self.count), 16), "note": self._note(distinct_clients),
            "client_fingerprint": self.fp, "distinct_clients_from_ip": distinct_clients,
            "edge_blocked": self.blocked, "edge_evaded": self.evaded, "behavioral": self.behavioral,
            "behavioral_rules": sorted(self.behavioral_rules), "principals": sorted(self.principals),
            "investigation": {"swarm": ["ioc_extract", "intel_enrich", "blast_radius", "log_hunt"],
                              "campaign": {"id": f"camp_{self.key}", "related_alerts": self.count},
                              "blast_radius": self._blast_radius()},
            "recommended_actions": actions if self.is_malicious else [
                {"action_type": "monitor", "target": self.src_ip, "requires_hitl": False, "confidence": self.confidence,
                 "reasoning": "Blocked probe; watch for escalation."}],
        }
        if self.is_malicious:
            chain["investigation"]["plan"] = {"steps": [
                {"order": 1, "action_type": "isolate", "target": "app-ledger-07",
                 "rationale": "Only remaining path to the ledger DB runs through this host — cutting it contains the campaign.",
                 "cuts_edges": [["app-ledger-07", "db-core"]]},
                {"order": 2, "action_type": "block_egress", "target": self.src_ip,
                 "rationale": "The attacking source; block at the egress proxy."}]}
        return chain


class LiveSoc:
    """Live SOC state — ingest the full request stream, correlate into incidents, drive HITL. Headless."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._camps: dict[tuple[str, str], Campaign] = {}
        self._fps_by_ip: dict[str, set[str]] = {}
        self._decisions: dict[str, dict] = {}
        self._benign = 0

    def ingest(self, event: dict) -> None:
        src = str(event.get("src_ip") or event.get("source_ip") or "unknown")
        edge_blocked = str(event.get("action")) == "blocked" or bool(event.get("rules")) or bool(event.get("rule"))
        deep = [] if edge_blocked else deep_inspect(event)
        behavioral = [] if edge_blocked else behavioral_inspect(event)
        if not (edge_blocked or deep or behavioral):
            with self._lock:
                self._benign += 1          # allowed + clean + ordinary op: counted, no incident
            return
        fp = fingerprint(event)
        with self._lock:
            self._fps_by_ip.setdefault(src, set()).add(fp)
            camp = self._camps.get((src, fp)) or self._camps.setdefault((src, fp), Campaign(src, fp))
            camp.add(event, edge_blocked=edge_blocked, deep=deep, behavioral=behavioral)

    def _distinct(self, src: str) -> int:
        return len(self._fps_by_ip.get(src, set()))

    def chains(self) -> list[dict]:
        with self._lock:
            live = [c.to_chain(self._distinct(c.src_ip)) for c in self._camps.values()]
        allc = live + [dict(c) for c in _BASELINE]
        rank = {"malicious": 2, "suspicious": 1, "benign": 0}
        allc.sort(key=lambda c: (rank.get(c["verdict"], 0), c["confidence"], c["evidence_count"]), reverse=True)
        return allc

    def chain(self, cid: str) -> Optional[dict]:
        return next((c for c in self.chains() if c["chain_id"] == cid), None)

    def approvals(self) -> list[dict]:
        out: list[dict] = []
        with self._lock:
            for camp in self._camps.values():
                if not camp.is_malicious:
                    continue
                for suffix, atype, target, reason in (
                    ("iso", "isolate", "app-ledger-07", "Isolating app-ledger-07 severs the only path left to the core ledger DB."),
                    ("blk", "block_egress", camp.src_ip, f"Block the attacking source {camp.src_ip} at the egress proxy and firewall."),
                ):
                    aid = f"appr_{camp.key}_{suffix}"
                    appr = {"id": aid, "status": "pending", "created_at": camp.last_ts or "",
                            "action_type": atype, "target": target, "alert_id": f"ALR-{camp.key.upper()}",
                            "integrity_hash": _short(camp.cid + str(camp.count), 16), "agent_id": "SOC-AGENTQ-01",
                            "reasoning": reason}
                    appr.update(self._decisions.get(aid, {}))
                    out.append(appr)
        return out

    def proposals(self) -> list[dict]:
        return [dict(p) for p in _PROPOSALS]

    def decide(self, approval_id: str, status: str, *, rationale: str = "", by: str = "soc-analyst") -> bool:
        with self._lock:
            valid = {f"appr_{c.key}_{s}" for c in self._camps.values() if c.is_malicious for s in ("iso", "blk")}
            if approval_id not in valid:
                return False
            self._decisions[approval_id] = {
                "status": "approved" if status == "approve" else "rejected", "decided_by": by,
                "decided_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "rationale": rationale or ("Confirmed — contain the path to the ledger." if status == "approve" else "Not now."),
            }
            if status == "approve" and approval_id.endswith("_iso"):
                for c in self._camps.values():
                    if f"appr_{c.key}_iso" == approval_id:
                        c.contained = True
            return True

    def stats(self) -> dict:
        with self._lock:
            mal = sum(1 for c in self._camps.values() if c.is_malicious)
            evaded = sum(c.evaded for c in self._camps.values())
            behavioral = sum(c.behavioral for c in self._camps.values())
            return {"sources": len({c.src_ip for c in self._camps.values()}), "campaigns": len(self._camps),
                    "malicious": mal, "alerts": sum(c.count for c in self._camps.values()),
                    "edge_evaded": evaded, "behavioral": behavioral, "benign_allowed": self._benign}


# ----------------------------------------------------------------------------- HTTP surface

class _Handler(BaseHTTPRequestHandler):
    soc: LiveSoc = LiveSoc()
    ingest_token: str = ""

    def log_message(self, *a: Any) -> None:
        pass

    def _send(self, status: int, body: Any) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(200, {})

    def _ingest_authorized(self) -> bool:
        if not _Handler.ingest_token:
            return True  # no token configured (loopback dev): allowed, with a startup warning
        presented = self.headers.get("Authorization", "")
        if presented.lower().startswith("bearer "):
            presented = presented[7:].strip()
        return bool(presented) and hmac.compare_digest(presented.encode(), _Handler.ingest_token.encode())

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/")
        s = _Handler.soc
        if path in ("/api/soc/chains", "/api/chains"):
            self._send(200, s.chains())
        elif path.startswith("/api/soc/chains/"):
            c = s.chain(path.rsplit("/", 1)[-1])
            self._send(200 if c else 404, c or {"error": "not found"})
        elif path in ("/api/approvals", "/api/soc/approvals"):
            self._send(200, s.approvals())
        elif path in ("/api/soc/proposals", "/api/proposals"):
            self._send(200, s.proposals())
        elif path in ("/healthz", "/api/healthz"):
            self._send(200, {"ok": True, **s.stats()})
        else:
            self._send(404, {"error": "not found", "path": path})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/")
        s = _Handler.soc
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if path in ("/ingest/alerts", "/ingest/waf", "/api/ingest/alerts"):
            if not self._ingest_authorized():
                self._send(401, {"error": "ingest requires a valid bearer token"})
                return
            count = 0
            for line in raw.decode("utf-8", "replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    s.ingest(json.loads(line))
                    count += 1
                except ValueError:
                    pass
            self._send(200, {"ok": True, "ingested": count})
            return
        parts = path.strip("/").split("/")
        try:
            body = json.loads(raw or b"{}") if raw else {}
        except ValueError:
            body = {}
        if len(parts) >= 4 and parts[:2] == ["api", "approvals"] and parts[3] in ("approve", "reject"):
            ok = s.decide(parts[2], "approve" if parts[3] == "approve" else "reject",
                          rationale=str(body.get("rationale") or body.get("reason") or ""))
            if ok and parts[3] == "approve" and parts[2].endswith("_iso"):
                print("\n  ▶ analyst APPROVED isolate app-ledger-07 — containment DEMONSTRATED (shadow). No live process killed.\n")
            self._send(200 if ok else 404, {"ok": ok})
        else:
            self._send(404, {"error": "not found", "path": path})


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="AEGIS SOC live backend — real bank traffic → live console incidents.")
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--bind", default="127.0.0.1", help="interface to bind (default loopback; do not expose)")
    ap.add_argument("--ingest-token", default=os.environ.get("AEGIS_INGEST_TOKEN", ""),
                    help="bearer token required on /ingest/* (also AEGIS_INGEST_TOKEN). Required off-loopback.")
    a = ap.parse_args(argv)

    token = a.ingest_token.strip()
    if a.bind not in _LOOPBACK and not token:
        print("  refusing to bind a non-loopback interface without --ingest-token (AEGIS_INGEST_TOKEN).")
        return 2

    _Handler.soc = LiveSoc()
    _Handler.ingest_token = token
    httpd = ThreadingHTTPServer((a.bind, a.port), _Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="soc-live", daemon=True).start()
    print("=" * 84)
    print("  AEGIS SOC LIVE  ·  edition=soc  ·  enforcement SHADOW (demonstrated, not real)  ·  offline")
    print(f"  backend : http://{a.bind}:{a.port}     (console AEGIS_API_ORIGIN → here)")
    print(f"  ingest  : http://{a.bind}:{a.port}/ingest/alerts   (demo bank --aegis-url → here)")
    print(f"  ingest auth : {'BEARER TOKEN required' if token else '⚠ NONE — set AEGIS_INGEST_TOKEN to require a token'}")
    print("  sees allowed traffic too (evasions caught by SOC re-inspection); correlates by (ip, fingerprint).")
    print("=" * 84)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n  live backend stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
