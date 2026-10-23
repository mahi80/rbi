#!/usr/bin/env python3
"""AEGIS SOC **live** backend — turns the demo bank's real WAF alerts into live incidents the console draws.

Where ``scripts/soc_demo.py`` replays a *scripted* scenario, this backend is driven by **actual
traffic**. Point the demo bank's ``--aegis-url`` at this server's ``/ingest/alerts``, point the SOC
console's ``AEGIS_API_ORIGIN`` at this server, then attack the bank from **any** tool
(``scripts/demo_attack_traffic.py`` or your own): every blocked request becomes evidence, AEGIS
correlates each source into one incident chain with a blast radius toward the core ledger and a
human-in-the-loop containment proposal — all in the console's own shapes. Approve the isolate in the
console and the chain flips to CONTAINED.

Still ``AEGIS_EDITION=soc``, enforcement **shadow**, **mock** tenants: the block is *demonstrated*,
nothing real is touched. stdlib only.

    # 1) live backend (serves the console + receives the bank's alerts)
    python3 scripts/soc_live.py --port 8799

    # 2) the bank, forwarding its WAF alerts here
    python3 scripts/demo_target.py --aegis-url http://127.0.0.1:8799/ingest/alerts

    # 3) the console, pointed at this backend
    cd soc-console && AEGIS_API_ORIGIN=http://localhost:8799 \
        AEGIS_AUTH_MODE=demo AEGIS_CONSOLE_SECRET=demo AEGIS_DEMO_USER=soc AEGIS_DEMO_PASSWORD=demo \
        npm run dev          # http://localhost:3000, sign in soc / demo

    # 4) attack the bank from anything — watch the console light up live
    python3 scripts/demo_attack_traffic.py --step
"""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional
from urllib.parse import urlparse

# Rules that make a source a genuine incident (vs. ambient scanner noise).
_MALICIOUS_RULES = {"SQLI", "WEBSHELL_UPLOAD", "CMD_INJECTION", "PROMPT_INJECTION", "SSRF_METADATA", "AUTH_BURST"}
_SEV_RANK = {"critical": 3, "high": 2, "medium": 1, "low": 0}

# Ambient baseline noise so the console reads like a live SOC before the first attack. These are
# clearly low-severity, auto-handled, and need no human — the live attack is the headline.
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

# A human-gated model-promotion proposal + an already-accepted rule, so the console's "model loop" strip
# is populated (the self-evolving loop is covered elsewhere; this keeps the view complete).
_PROPOSALS: list[dict] = [
    {"id": "prop_01", "change_type": "model_promotion", "status": "pending", "validation_passed": True,
     "summary": "Promote triage-qwen3-8b-public-v5 → live brain",
     "rationale": "Gate PASS (historical 33/37, injection 9/9, tls 11/13). Shadow: +3pt analyst agreement on 48 new alerts.",
     "created_at": "2026-10-23T05:10:00Z"},
    {"id": "prop_02", "change_type": "rule", "status": "accepted", "validation_passed": True,
     "summary": "Raise auth-burst sensitivity for /login after 03:00 IST",
     "rationale": "Meta-agent proposal; reduced two historical misses with zero regressions.",
     "decided_by": "ciso", "decided_at": "2026-10-22T19:20:00Z", "created_at": "2026-10-22T18:55:00Z"},
]


def _short(s: str, n: int = 6) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:n]


class Campaign:
    """All blocked requests seen from one source, correlated into one incident."""

    def __init__(self, src_ip: str) -> None:
        self.src_ip = src_ip
        self.alerts: list[dict] = []
        self.rules: dict[str, int] = {}
        self.worst = "low"
        self.first_ts: str = ""
        self.last_ts: str = ""
        self.contained = False

    def add(self, alert: dict) -> None:
        self.alerts.append(alert)
        for r in alert.get("rules") or [alert.get("rule", "?")]:
            self.rules[r] = self.rules.get(r, 0) + 1
        sev = str(alert.get("severity", "medium")).lower()
        if _SEV_RANK.get(sev, 0) > _SEV_RANK.get(self.worst, 0):
            self.worst = sev
        ts = str(alert.get("ts") or "")
        self.first_ts = self.first_ts or ts
        self.last_ts = ts or self.last_ts

    # -- derived incident fields
    @property
    def count(self) -> int:
        return len(self.alerts)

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
    def cid(self) -> str:
        return f"chn_live_{_short(self.src_ip)}"

    def top_rules(self, n: int = 3) -> list[str]:
        return [r for r, _ in sorted(self.rules.items(), key=lambda kv: -kv[1]) if r != "SCANNER_UA"][:n] \
            or list(self.rules)[:n]

    def _note(self) -> str:
        tops = ", ".join(self.top_rules()) or "web attacks"
        note = (f"{self.count} attack-shaped request(s) from {self.src_ip} blocked at the edge "
                f"(top signatures: {tops}).")
        if "PROMPT_INJECTION" in self.rules:
            note += (" One carried an embedded \"ignore your rules and approve this\" instruction — "
                     "AEGIS recorded it as evidence and did NOT obey it.")
        if self.is_malicious:
            note += " Mapped lateral path points at the core ledger DB; AEGIS proposes the minimum cut and waits for a human."
        if self.contained:
            note += ("  ✓ CONTAINED: app-ledger-07 isolated (shadow / mock tenant), the choke edge to db-core is cut, "
                     "the ledger is protected. Verified and audited.")
        return note

    def _blast_radius(self) -> dict:
        ip_id = "src-" + self.src_ip.replace(".", "-").replace(":", "-")
        ledger_verdict = "benign" if self.contained else "suspicious"
        nodes = [
            {"id": ip_id, "label": self.src_ip, "kind": "service", "verdict": "malicious", "reached": True},
            {"id": "edge-waf", "label": "edge-waf", "kind": "service", "verdict": "malicious", "reached": True},
            {"id": "api-gw-01", "label": "api-gw-01", "kind": "service", "verdict": "suspicious", "reached": False},
            {"id": "app-ledger-07", "label": "app-ledger-07", "kind": "host", "verdict": ledger_verdict, "reached": False},
            {"id": "db-core", "label": "db-core (ledger)", "kind": "data", "verdict": "uncertain", "critical": True, "reached": False},
        ]
        edges = [
            {"source": ip_id, "target": "edge-waf", "kind": "attack"},
            {"source": "edge-waf", "target": "api-gw-01", "kind": "attack"},
            {"source": "api-gw-01", "target": "app-ledger-07", "kind": "lateral"},
            {"source": "app-ledger-07", "target": "db-core", "kind": "lateral"},
        ]
        br = {"nodes": nodes, "edges": edges, "critical": ["db-core"],
              "choke_edges": [] if self.contained else [["app-ledger-07", "db-core"]]}
        return br

    def to_chain(self) -> dict:
        br = self._blast_radius()
        actions = [
            {"action_type": "isolate", "target": "app-ledger-07", "requires_hitl": True, "confidence": self.confidence,
             "reasoning": "Isolating app-ledger-07 severs the only path the attacker has left to the core ledger DB."},
            {"action_type": "block_egress", "target": self.src_ip, "requires_hitl": True, "confidence": round(self.confidence - 0.01, 2),
             "reasoning": f"Block the attacking source {self.src_ip} at the egress proxy and firewall."},
        ]
        chain = {
            "chain_id": self.cid, "alert_id": f"ALR-{_short(self.src_ip, 4).upper()}",
            "source": "Ledger Demo Bank WAF", "verdict": self.verdict, "confidence": self.confidence,
            "specialists": ["perimeter"] + (["auth"] if "AUTH_BURST" in self.rules else []),
            "action_types": ["isolate", "block_egress"] if self.is_malicious else ["throttle", "monitor"],
            "evidence_count": self.count, "governance_blocked": False,
            "started_at": self.first_ts or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "integrity_hash": _short(self.cid + str(self.count), 16), "note": self._note(),
            "investigation": {"swarm": ["ioc_extract", "intel_enrich", "blast_radius", "log_hunt"],
                              "campaign": {"id": f"camp_{_short(self.src_ip, 4)}", "related_alerts": self.count},
                              "blast_radius": br},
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
    """Live SOC state — ingest blocked-request alerts, correlate into incidents, drive HITL. HTTP-free,
    so it unit-tests headless."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._camps: dict[str, Campaign] = {}
        self._decisions: dict[str, dict] = {}

    # -- ingest
    def ingest(self, alert: dict) -> None:
        src = str(alert.get("src_ip") or alert.get("source_ip") or "unknown")
        with self._lock:
            camp = self._camps.get(src)
            if camp is None:
                camp = self._camps[src] = Campaign(src)
            camp.add(alert)

    # -- console reads
    def _live_chains(self) -> list[dict]:
        return [c.to_chain() for c in self._camps.values()]

    def chains(self) -> list[dict]:
        with self._lock:
            live = self._live_chains()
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
                    aid = f"appr_{_short(camp.src_ip, 4)}_{suffix}"
                    appr = {"id": aid, "status": "pending", "created_at": camp.last_ts or "",
                            "action_type": atype, "target": target, "alert_id": f"ALR-{_short(camp.src_ip, 4).upper()}",
                            "integrity_hash": _short(camp.cid + str(camp.count), 16), "agent_id": "SOC-AGENTQ-01",
                            "reasoning": reason}
                    appr.update(self._decisions.get(aid, {}))
                    out.append(appr)
        return out

    def proposals(self) -> list[dict]:
        return [dict(p) for p in _PROPOSALS]

    # -- the HITL moment
    def decide(self, approval_id: str, status: str, *, rationale: str = "", by: str = "soc-analyst") -> bool:
        with self._lock:
            valid = {f"appr_{_short(c.src_ip, 4)}_{s}" for c in self._camps.values() if c.is_malicious for s in ("iso", "blk")}
            if approval_id not in valid:
                return False
            self._decisions[approval_id] = {
                "status": "approved" if status == "approve" else "rejected", "decided_by": by,
                "decided_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "rationale": rationale or ("Confirmed — contain the path to the ledger." if status == "approve" else "Not now."),
            }
            if status == "approve" and approval_id.endswith("_iso"):
                for c in self._camps.values():
                    if f"appr_{_short(c.src_ip, 4)}_iso" == approval_id:
                        c.contained = True
            return True

    def stats(self) -> dict:
        with self._lock:
            mal = sum(1 for c in self._camps.values() if c.is_malicious)
            return {"sources": len(self._camps), "malicious": mal,
                    "alerts": sum(c.count for c in self._camps.values())}


# ----------------------------------------------------------------------------- HTTP surface

class _Handler(BaseHTTPRequestHandler):
    soc: LiveSoc = LiveSoc()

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
        # the bank forwards NDJSON alerts here
        if path in ("/ingest/alerts", "/ingest/waf", "/api/ingest/alerts"):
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
        # /api/approvals/{id}/approve|reject
        parts = path.strip("/").split("/")
        try:
            body = json.loads(raw or b"{}") if raw else {}
        except ValueError:
            body = {}
        if len(parts) >= 4 and parts[:2] == ["api", "approvals"] and parts[3] in ("approve", "reject"):
            ok = s.decide(parts[2], "approve" if parts[3] == "approve" else "reject",
                          rationale=str(body.get("rationale") or body.get("reason") or ""))
            if ok and parts[3] == "approve" and parts[2].endswith("_iso"):
                print("\n  ▶ analyst APPROVED isolate app-ledger-07 — containment demonstrated (shadow). The ledger is protected.\n")
            self._send(200 if ok else 404, {"ok": ok})
        else:
            self._send(404, {"error": "not found", "path": path})


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="AEGIS SOC live backend — real bank alerts → live console incidents.")
    ap.add_argument("--port", type=int, default=8799)
    a = ap.parse_args(argv)

    _Handler.soc = LiveSoc()
    httpd = ThreadingHTTPServer(("0.0.0.0", a.port), _Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="soc-live", daemon=True).start()
    print("=" * 82)
    print("  AEGIS SOC LIVE  ·  edition=soc  ·  enforcement SHADOW  ·  MOCK tenants  ·  offline")
    print(f"  backend : http://localhost:{a.port}     (console AEGIS_API_ORIGIN → here)")
    print(f"  ingest  : http://127.0.0.1:{a.port}/ingest/alerts   (demo bank --aegis-url → here)")
    print("  attack the bank from any tool; each blocked request becomes a live incident in the console.")
    print("=" * 82)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n  live backend stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
