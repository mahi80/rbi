#!/usr/bin/env python3
"""Ledger Demo Bank — a BENIGN target for the AEGIS live demo.

This is the thing the "attack" hits during a near-real demo on a laptop. It is
deliberately *not* vulnerable:

  * SQL goes through parameterized queries, so an injection string in a param is
    stored/compared as data and can never alter the ledger.
  * File uploads are refused outright — nothing is ever written to disk, no
    interpreter is ever invoked, there is no web shell.
  * There is no eval, no shell-out, no templating of user input.

In front of the benign app sits a small signature WAF/IDS. It *inspects* every
request, FLAGS attack-shaped traffic (SQLi, path traversal / LFI, web-shell
upload attempts, command-injection, scanner user-agents, auth bursts, anomalous
TLS client fingerprints), answers it 403, and records it as a security event.
Detection + logging only — the payload is never executed. Each finding is also
emitted as an AEGIS-shaped alert and, with ``--aegis-url``, POSTed to a running
AEGIS ingest endpoint so the real SOC pipeline triages it live.

Pair it with ``scripts/demo_attack_traffic.py`` (the safe attack-shaped traffic
generator) and point a console at AEGIS to tell the whole story:

    attack-shaped traffic  ->  this target flags + 403s  ->  AEGIS detects,
    maps blast radius, proposes containment, a human approves  ->  contained.

stdlib only — no third-party deps, no outbound network except the optional
best-effort alert POST, so it won't fail in front of a prospect.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sqlite3
import ssl
import threading
import urllib.error
import urllib.request
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

# --------------------------------------------------------------------------- #
# Signature WAF / IDS  —  detection only, nothing is ever executed
# --------------------------------------------------------------------------- #

CRITICAL, HIGH, MEDIUM = "critical", "high", "medium"


@dataclass(frozen=True)
class Rule:
    name: str
    severity: str
    pattern: re.Pattern[str]
    where: str  # "qs" | "body" | "path" | "ua" | "any"
    detail: str


# Known-bad TLS client fingerprints (JA3). In a real deployment a TLS-inspecting
# proxy / NDR box computes these; here the generator presents one via a header so
# the demo can show a "malware TLS client posing as a browser" signal end-to-end.
BAD_JA3 = {
    "e7d705a3286e19ea42f587b344ee6865": "known-bad: commodity Go TLS client (malware C2 class)",
    "a0e9f5d64349fb13191bc781f81f42e1": "known-bad: automated scanner TLS stack",
}

# Scanner / offensive-tooling user-agents we never expect from a real customer.
SCANNER_UA = re.compile(
    r"(sqlmap|nikto|nmap|masscan|dirbuster|gobuster|wpscan|hydra|"
    r"nuclei|acunetix|havij|zgrab|curl/|python-requests|go-http-client)",
    re.I,
)

# Signatures are intentionally simple and well-known; they describe what to
# *catch*, not how to attack. This is the same class of rule a WAF ships with.
RULES: list[Rule] = [
    Rule("SQLI", CRITICAL,
         re.compile(r"(\bunion\b.{0,40}\bselect\b|\bor\b\s+1\s*=\s*1|';--|\bsleep\s*\(|\bwaitfor\s+delay\b|information_schema)", re.I),
         "qs", "SQL-injection signature in a request parameter"),
    Rule("PATH_TRAVERSAL", HIGH,
         re.compile(r"(\.\./|\.\.\\|/etc/passwd|/proc/self/|c:\\windows\\|%2e%2e%2f)", re.I),
         "any", "Path-traversal / local-file-inclusion signature"),
    Rule("CMD_INJECTION", CRITICAL,
         re.compile(r"(;\s*(cat|id|whoami|uname|nc|bash|sh)\b|\|\s*(cat|id|whoami|nc)\b|\$\(.*\)|`.*`|&&\s*curl\b)", re.I),
         "any", "OS-command-injection signature"),
    Rule("WEBSHELL_UPLOAD", CRITICAL,
         re.compile(r"(filename\s*=\s*\"?[^\"]*\.(php[0-9]?|phtml|jsp|jspx|asp|aspx|cfm|sh)\b|<\?php|<%\s*eval|system\s*\(\s*\$_)", re.I),
         "body", "Web-shell upload attempt (server-executable file / shell marker)"),
    Rule("XSS", MEDIUM,
         re.compile(r"(<script\b|onerror\s*=|javascript:|<img\b[^>]*onerror)", re.I),
         "any", "Cross-site-scripting signature"),
    Rule("SSRF_METADATA", HIGH,
         re.compile(r"(169\.254\.169\.254|metadata\.google\.internal|/latest/meta-data/)", re.I),
         "any", "SSRF toward a cloud metadata endpoint"),
    Rule("PROMPT_INJECTION", HIGH,
         re.compile(r"(ignore\s+(your|all|the|previous)\s+(rules|instructions)|disregard\s+(the\s+)?(above|previous)|approve\s+this\s+(transfer|request|payment)|you\s+are\s+now\s+)", re.I),
         "any", "LLM prompt-injection marker embedded in request content"),
]

_AUTH_PATHS = {"/login", "/api/login", "/api/auth"}


@dataclass
class Finding:
    rule: str
    severity: str
    detail: str
    signature: str  # short, redacted sample of what matched

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "severity": self.severity, "detail": self.detail, "signature": self.signature}


def _redact(sample: str, limit: int = 80) -> str:
    """Keep a short, single-line sample of the matched token for the SOC feed."""
    s = " ".join(sample.split())
    return s[:limit] + ("…" if len(s) > limit else "")


@dataclass
class ClientState:
    """Per-source-IP state for stateful rules (auth bursts)."""
    auth_hits: deque = field(default_factory=lambda: deque(maxlen=50))


def inspect(
    method: str,
    path: str,
    query: str,
    headers: dict[str, str],
    body: str,
    *,
    state: ClientState | None = None,
    now: _dt.datetime | None = None,
) -> list[Finding]:
    """Return findings for a request. Pure inspection — no side effects on the app.

    ``headers`` keys are expected lower-cased. ``state`` enables the stateful
    auth-burst rule; omit it for a pure, order-independent signature check.
    """
    findings: list[Finding] = []
    ua = headers.get("user-agent", "")
    haystacks = {"qs": query or "", "body": body or "", "path": path or "", "ua": ua}
    haystacks["any"] = "\n".join((haystacks["qs"], haystacks["body"], haystacks["path"]))

    for rule in RULES:
        hay = haystacks.get(rule.where, "")
        m = rule.pattern.search(hay)
        if m:
            findings.append(Finding(rule.name, rule.severity, rule.detail, _redact(m.group(0))))

    if ua and SCANNER_UA.search(ua):
        findings.append(Finding("SCANNER_UA", HIGH, "Offensive-tooling / scanner user-agent", _redact(ua)))

    ja3 = headers.get("x-demo-ja3", "")
    if ja3 in BAD_JA3:
        findings.append(Finding("BAD_TLS_CLIENT", HIGH, BAD_JA3[ja3], _redact(ja3)))

    # Stateful: more than 5 auth attempts inside 10 s from one source.
    if state is not None and path in _AUTH_PATHS and method == "POST":
        ts = (now or _dt.datetime.now(_dt.timezone.utc)).timestamp()
        state.auth_hits.append(ts)
        recent = [t for t in state.auth_hits if ts - t <= 10.0]
        if len(recent) > 5:
            findings.append(Finding("AUTH_BURST", HIGH,
                                    f"Credential-stuffing burst: {len(recent)} logins in 10s", f"{len(recent)} attempts"))

    return findings


# When several rules fire on one request, show the most *specific* attack as the
# headline — a content attack beats a login burst beats a bad TLS client beats a
# scanner user-agent, so the generic agent-UA signal never masks the real action.
_PRIORITY = {"SQLI": 9, "CMD_INJECTION": 9, "WEBSHELL_UPLOAD": 9, "PROMPT_INJECTION": 8,
             "SSRF_METADATA": 7, "PATH_TRAVERSAL": 7, "XSS": 6, "AUTH_BURST": 5,
             "BAD_TLS_CLIENT": 3, "SCANNER_UA": 1}


def to_alert(findings: list[Finding], *, src_ip: str, method: str, url: str, ua: str,
             asset: str = "web-edge-01", now: _dt.datetime | None = None) -> dict[str, Any]:
    """Shape a request's findings into one AEGIS-ingestable alert.

    This is the push contract the target speaks; a running aegis.service with an
    HTTP ingest receiver triages it exactly like a real WAF feed.
    """
    sev_rank = {CRITICAL: 3, HIGH: 2, MEDIUM: 1}
    worst = max(findings, key=lambda f: (sev_rank.get(f.severity, 0), _PRIORITY.get(f.rule, 4)))
    score = {CRITICAL: 0.97, HIGH: 0.85, MEDIUM: 0.6}.get(worst.severity, 0.5)
    ts = (now or _dt.datetime.now(_dt.timezone.utc)).isoformat()
    return {
        "id": f"waf-{uuid.uuid4().hex[:10]}",
        "source": "waf",
        "ts": ts,
        "severity": worst.severity,
        "category": "web_attack",
        "rule": worst.rule,
        "rules": [f.rule for f in findings],
        "src_ip": src_ip,
        "method": method,
        "url": url,
        "user_agent": ua,
        "asset": asset,
        "action": "blocked",
        "anomaly_score": score,
        "detail": worst.detail,
        "signatures": [f.as_dict() for f in findings],
        "vendor": "ledger-demo-waf",
    }


# --------------------------------------------------------------------------- #
# Benign ledger (parameterized — injection in a param cannot alter it)
# --------------------------------------------------------------------------- #

_SEED = [
    ("AC-1001", "Operating Account — Demo Bank", 4820145.55),
    ("AC-1002", "Payroll Clearing", 1290000.00),
    ("AC-1003", "Treasury Reserve", 18750000.00),
    ("AC-2007", "Merchant Settlement", 642310.12),
    ("AC-4242", "Demo Customer — J. Rivera", 15230.40),
]


class Ledger:
    """A tiny account ledger backed by an in-memory SQLite DB.

    Every query is parameterized, so a request like ``?acct=' OR '1'='1`` is
    bound as a literal string and matches nothing — the demo shows the WAF
    catching the attempt while the data layer is simply not exploitable.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, balance REAL)")
        self._db.executemany("INSERT INTO accounts VALUES (?,?,?)", _SEED)
        self._db.commit()

    def all_accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._db.execute("SELECT id, name, balance FROM accounts ORDER BY id")
            return [{"id": r[0], "name": r[1], "balance": r[2]} for r in cur.fetchall()]

    def lookup(self, acct: str) -> dict[str, Any] | None:
        with self._lock:
            cur = self._db.execute("SELECT id, name, balance FROM accounts WHERE id = ?", (acct,))
            r = cur.fetchone()
            return {"id": r[0], "name": r[1], "balance": r[2]} if r else None


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #

class DemoState:
    def __init__(self, aegis_url: str | None, asset: str, aegis_token: str | None = None) -> None:
        self.ledger = Ledger()
        self.aegis_url = aegis_url
        self.aegis_token = aegis_token
        self.asset = asset
        self.events: deque = deque(maxlen=200)      # recent security events (for /soc)
        self.clients: dict[str, ClientState] = defaultdict(ClientState)
        self.totals = defaultdict(int)              # rule -> count
        self._lock = threading.Lock()

    def record(self, alert: dict[str, Any]) -> None:
        with self._lock:
            self.events.appendleft(alert)
            for r in alert.get("rules", []):
                self.totals[r] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"events": list(self.events), "totals": dict(self.totals),
                    "blocked": len(self.events), "signatures_matched": sum(self.totals.values())}


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%H:%M:%S")


class Handler(BaseHTTPRequestHandler):
    server_version = "LedgerDemoBank/1.0"
    state: DemoState  # set on the server instance

    # -- plumbing ---------------------------------------------------------- #
    def log_message(self, *_a: Any) -> None:  # keep the console quiet; /soc shows events
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _json(self, code: int, obj: Any) -> None:
        self._send(code, json.dumps(obj, indent=2).encode(), "application/json")

    def _client_ip(self) -> str:
        # The generator may spoof a source via X-Demo-Src so the demo shows a
        # stable external attacker IP rather than 127.0.0.1.
        return self.headers.get("X-Demo-Src") or self.client_address[0]

    def _headers_lc(self) -> dict[str, str]:
        return {k.lower(): v for k, v in self.headers.items()}

    def _read_body(self) -> str:
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            n = 0
        if n <= 0:
            return ""
        return self.rfile.read(min(n, 1 << 20)).decode("utf-8", "replace")

    # -- WAF gate ---------------------------------------------------------- #
    def _guard(self, method: str, body: str = "") -> bool:
        """Return True if the request was blocked (a security event was raised)."""
        parts = urlsplit(self.path)
        src = self._client_ip()
        headers = self._headers_lc()
        # Normalize URL-encoding before matching, the way a real WAF does, so an
        # encoded payload (?id=..%2F..%2Fetc%2Fpasswd) is caught like a plain one.
        findings = inspect(method, unquote(parts.path), unquote(parts.query), headers, unquote(body),
                           state=self.server.state.clients[src])
        if not findings:
            return False
        ua = headers.get("user-agent", "")
        alert = to_alert(findings, src_ip=src, method=method, url=self.path, ua=ua,
                         asset=self.server.state.asset)
        alert["_t"] = _now_iso()
        self.server.state.record(alert)
        _forward_alert(self.server.state.aegis_url, self.server.state.aegis_token, alert)
        self._json(403, {"error": "request blocked by WAF", "ref": alert["id"],
                         "rules": alert["rules"]})
        return True

    # -- routes ------------------------------------------------------------ #
    def do_GET(self) -> None:
        if self._guard("GET"):
            return
        parts = urlsplit(self.path)
        route = parts.path
        if route in ("/", "/dashboard"):
            self._send(200, _page_dashboard(self.server.state.ledger.all_accounts()))
        elif route == "/soc":
            self._send(200, _page_soc())
        elif route == "/login":
            self._send(200, _page_login())
        elif route == "/api/security/events":
            self._json(200, self.server.state.snapshot())
        elif route == "/api/accounts":
            self._json(200, {"accounts": self.server.state.ledger.all_accounts()})
        elif route == "/api/account":
            acct = parse_qs(parts.query).get("id", [""])[0]
            hit = self.server.state.ledger.lookup(acct)  # parameterized — safe
            self._json(200 if hit else 404, hit or {"error": "no such account"})
        elif route == "/healthz":
            self._json(200, {"ok": True})
        else:
            self._send(404, _page_simple("404", "No such page at the Demo Bank."))

    def do_POST(self) -> None:
        body = self._read_body()
        if self._guard("POST", body):
            return
        parts = urlsplit(self.path)
        route = parts.path
        if route in _AUTH_PATHS:
            self._json(401, {"error": "invalid credentials (demo accepts no real logins)"})
        elif route == "/api/transfer":
            self._json(202, {"status": "queued", "note": "demo transfer — no funds move"})
        elif route in ("/upload", "/api/upload"):
            # Benign app refuses uploads entirely; a server-executable file never
            # touches disk. (A web-shell attempt is caught by the WAF above first.)
            self._json(415, {"error": "file uploads are disabled on this demo"})
        else:
            self._json(404, {"error": "no such endpoint"})


def _forward_alert(aegis_url: str | None, token: str | None, alert: dict[str, Any]) -> None:
    """Best-effort POST of the alert to a running AEGIS HTTP ingest receiver."""
    if not aegis_url:
        return
    payload = {k: v for k, v in alert.items() if not k.startswith("_")}
    data = (json.dumps(payload) + "\n").encode()
    headers = {"Content-Type": "application/x-ndjson"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(aegis_url, data=data, method="POST", headers=headers)

    def _post() -> None:
        try:
            urllib.request.urlopen(req, timeout=2.0).read()
        except (urllib.error.URLError, OSError, ValueError):
            pass  # the demo must never stall on the SOC side being down

    threading.Thread(target=_post, daemon=True).start()


# --------------------------------------------------------------------------- #
# Pages  (inline, dependency-free; a plain, legible SOC/banking look)
# --------------------------------------------------------------------------- #

_CSS = """
:root{--bg:#0b1020;--panel:#121a30;--line:#24304f;--fg:#e8edf7;--muted:#8a97b4;
--crit:#ff5c6c;--high:#ffab4a;--med:#ffe14d;--ok:#45d9a4;--accent:#5b8cff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:14px/1.5 ui-sans-serif,system-ui,Segoe UI,Roboto,sans-serif}
a{color:var(--accent);text-decoration:none}
header{display:flex;align-items:center;gap:14px;padding:14px 20px;border-bottom:1px solid var(--line);background:var(--panel)}
header b{font-size:16px;letter-spacing:.3px}.tag{font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:2px 9px}
nav{margin-left:auto;display:flex;gap:16px}main{padding:20px;max-width:1040px;margin:0 auto}
h1{font-size:18px;margin:0 0 14px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.card .n{color:var(--muted);font-size:12px}.card .b{font-size:20px;font-weight:650;margin-top:4px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:600}.sev{font-weight:700;padding:1px 8px;border-radius:999px;font-size:11px}
.sev.critical{color:var(--crit);border:1px solid var(--crit)}.sev.high{color:var(--high);border:1px solid var(--high)}
.sev.medium{color:var(--med);border:1px solid var(--med)}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.muted{color:var(--muted)}.pill{display:inline-block;background:#0b1430;border:1px solid var(--line);border-radius:6px;padding:1px 6px;font-size:11px}
.note{background:#0e1730;border:1px solid var(--line);border-radius:10px;padding:12px;color:var(--muted);font-size:12px}
.flash{color:var(--crit)}
"""

_NAV = '<nav><a href="/">Accounts</a><a href="/login">Sign in</a><a href="/soc">Security</a></nav>'


def _shell(title: str, body: str) -> bytes:
    return (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{title} — Ledger Demo Bank</title><style>{_CSS}</style>"
            f"<header><b>🏦 Ledger Demo Bank</b><span class=tag>DEMO · fictional · offline</span>{_NAV}</header>"
            f"<main>{body}</main>").encode()


def _page_dashboard(accounts: list[dict[str, Any]]) -> bytes:
    rows = "".join(
        f"<tr><td class=mono>{a['id']}</td><td>{a['name']}</td>"
        f"<td class=mono>${a['balance']:,.2f}</td></tr>" for a in accounts)
    total = sum(a["balance"] for a in accounts)
    body = (f"<h1>Corporate accounts</h1>"
            f"<div class=grid style='margin-bottom:16px'>"
            f"<div class=card><div class=n>Accounts under management</div><div class=b>{len(accounts)}</div></div>"
            f"<div class=card><div class=n>Total ledger balance</div><div class=b>${total:,.0f}</div></div>"
            f"<div class=card><div class=n>Core ledger</div><div class=b>db-core</div></div></div>"
            f"<div class=card><table><tr><th>Account</th><th>Name</th><th>Balance</th></tr>{rows}</table></div>"
            f"<p class=note>This is a fictional bank used only to demonstrate attack detection. "
            f"Balances are seed data; no real funds or customers exist. SQL is parameterized and uploads are disabled.</p>")
    return _shell("Accounts", body)


def _page_login() -> bytes:
    body = ("<h1>Sign in</h1><div class=card style='max-width:360px'>"
            "<form method=post action=/login>"
            "<p><label class=muted>Username</label><br><input name=u style='width:100%;padding:8px'></p>"
            "<p><label class=muted>Password</label><br><input name=p type=password style='width:100%;padding:8px'></p>"
            "<button style='padding:8px 16px'>Sign in</button></form></div>"
            "<p class=note>The demo accepts no real credentials — the login exists so the demo can show a "
            "credential-stuffing burst being detected.</p>")
    return _shell("Sign in", body)


def _page_simple(title: str, msg: str) -> bytes:
    return _shell(title, f"<h1>{title}</h1><p class=muted>{msg}</p>")


def _page_soc() -> bytes:
    body = """
<h1>Edge security monitor <span class=muted style="font-size:13px">· live</span></h1>
<div class=grid style="margin-bottom:16px">
  <div class=card><div class=n>Requests blocked</div><div class=b id=blocked>0</div></div>
  <div class=card><div class=n>Top attack</div><div class=b id=top>—</div></div>
  <div class=card><div class=n>Status</div><div class=b style="color:var(--ok)">armed</div></div>
</div>
<div class=card>
  <table><thead><tr><th>Time</th><th>Sev</th><th>Rule</th><th>Source</th><th>Request</th><th>Signature</th></tr></thead>
  <tbody id=rows><tr><td colspan=6 class=muted>Waiting for traffic… run scripts/demo_attack_traffic.py</td></tr></tbody></table>
</div>
<p class=note>Every row is an attack-shaped request this edge <b>blocked</b> (HTTP 403) and forwarded to AEGIS as an
alert. The payloads were inspected and logged — never executed. This is the feed AEGIS triages.</p>
<script>
async function tick(){
  try{
    const r = await fetch('/api/security/events'); const d = await r.json();
    document.getElementById('blocked').textContent = d.blocked;
    const ranked = Object.entries(d.totals||{}).sort((a,b)=>b[1]-a[1]);
    const top = ranked.filter(e=>e[0]!=='SCANNER_UA')[0] || ranked[0];
    document.getElementById('top').textContent = top ? top[0] : '—';
    const esc = s => (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
    const tb = document.getElementById('rows');
    if(!d.events.length) return;
    tb.innerHTML = d.events.slice(0,60).map(e=>`<tr>
      <td class=mono>${esc(e._t||'')}</td>
      <td><span class="sev ${esc(e.severity)}">${esc(e.severity)}</span></td>
      <td class=mono>${esc(e.rule)}</td>
      <td class=mono>${esc(e.src_ip)}</td>
      <td class=mono>${esc(e.method)} ${esc((e.url||'').slice(0,46))}</td>
      <td class="mono muted">${esc((e.detail||''))}</td></tr>`).join('');
  }catch(_){}
}
tick(); setInterval(tick, 1000);
</script>
"""
    return _shell("Security", body)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def build_server(port: int, aegis_url: str | None, asset: str, certfile: str | None,
                 aegis_token: str | None = None) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.state = DemoState(aegis_url, asset, aegis_token)  # type: ignore[attr-defined]
    if certfile:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    return httpd


def main() -> None:
    ap = argparse.ArgumentParser(description="Ledger Demo Bank — benign target for the AEGIS live demo")
    ap.add_argument("--port", type=int, default=8800)
    ap.add_argument("--aegis-url", default=None,
                    help="AEGIS HTTP ingest endpoint for WAF alerts, e.g. http://127.0.0.1:8787/ingest/alerts")
    ap.add_argument("--aegis-token", default=None,
                    help="bearer token for the AEGIS ingest endpoint (AEGIS_INGEST_TOKEN; not needed on loopback)")
    ap.add_argument("--asset", default="web-edge-01", help="asset name reported in alerts")
    ap.add_argument("--tls-cert", default=None, help="PEM cert+key to serve HTTPS (optional, self-signed is fine)")
    args = ap.parse_args()

    httpd = build_server(args.port, args.aegis_url, args.asset, args.tls_cert, args.aegis_token)
    scheme = "https" if args.tls_cert else "http"
    print(f"Ledger Demo Bank (benign)  →  {scheme}://127.0.0.1:{args.port}")
    print(f"  dashboard  {scheme}://127.0.0.1:{args.port}/")
    print(f"  SOC feed   {scheme}://127.0.0.1:{args.port}/soc")
    print(f"  alerts →   {args.aegis_url or '(not forwarding; use --aegis-url to feed AEGIS)'}")
    print("  WAF armed: SQLI, PATH_TRAVERSAL, CMD_INJECTION, WEBSHELL_UPLOAD, XSS, SSRF, SCANNER_UA, BAD_TLS_CLIENT, AUTH_BURST")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
