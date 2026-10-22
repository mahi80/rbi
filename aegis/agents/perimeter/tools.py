"""Tools available to the Perimeter specialist agent.

Walking-skeleton implementations are mocks with deterministic data.
Production swaps each one for a real backend (IP rep service, SIEM
historical query, etc.) keeping the same signature.
"""
from __future__ import annotations

import base64
import re
import urllib.parse
from dataclasses import dataclass
from typing import Optional


@dataclass
class ToolResult:
    name: str
    data: dict
    weight: str  # "low" | "medium" | "high"


# ---- Tool: decode an obfuscated payload --------------------------------

_SQLI_PRIMITIVES = (
    "union select", "' or 1=1", "' or '1'='1", " or 1=1", " or '1'='1",
    "/*!50000", "sleep(", "benchmark(", "load_file(", "@@version",
    "information_schema", " or true--", "'--", "\";--",
)
_XSS_PRIMITIVES = ("<script", "javascript:", "onerror=", "onload=", "<svg")
_RCE_PRIMITIVES = ("$(", "`whoami`", "; cat ", "&& cat ", "|nc ", "wget ", "curl ", "; id;",
                   "<?php", "$_get[", "$_post[", "system($", "eval(",
                   "shell_exec(", "passthru(")
_TRAVERSAL_PRIMITIVES = ("..%2f", "../", "..%5c", "..\\", "/etc/passwd", "boot.ini")


def decode_payload(raw: str) -> ToolResult:
    """Decode URL-encoding and base64, then scan for known exploit primitives.

    Layers tested:
      1. raw input
      2. URL-decoded
      3. base64-decoded substrings
      4. SQL-comment-stripped variant of (1) and (2) — catches /**/ evasion
      5. whitespace-collapsed variant — catches `' OR  1 = 1` and similar
    """
    layers = [raw]
    try:
        decoded_url = urllib.parse.unquote_plus(raw)
        if decoded_url != raw:
            layers.append(decoded_url)
    except Exception:  # noqa: BLE001, S110 — decode probing: failure is the common case, not an error
        pass
    # Try base64 on substrings that look like base64
    for token in re.findall(r"[A-Za-z0-9+/=]{16,}", raw):
        try:
            decoded_b64 = base64.b64decode(token, validate=True).decode("utf-8", errors="ignore")
            if decoded_b64 and decoded_b64 != token:
                layers.append(decoded_b64)
        except Exception:  # noqa: BLE001, S112 — not base64; try the next token
            continue
    # Comment-stripping evasion (UNI/**/ON SELECT -> UNION SELECT)
    extra_layers = []
    for layer in list(layers):
        no_comments = re.sub(r"/\*.*?\*/", "", layer, flags=re.DOTALL)
        if no_comments != layer:
            extra_layers.append(no_comments)
        # Whitespace-collapsing evasion (' OR  1 = 1 -> ' OR 1=1)
        collapsed = re.sub(r"\s*=\s*", "=", re.sub(r"\s+", " ", layer))
        if collapsed != layer:
            extra_layers.append(collapsed)
    layers.extend(extra_layers)

    flat = " ".join(layers).lower()
    primitives_found = {
        "sqli": [p for p in _SQLI_PRIMITIVES if p in flat],
        "xss": [p for p in _XSS_PRIMITIVES if p in flat],
        "rce": [p for p in _RCE_PRIMITIVES if p in flat],
        "traversal": [p for p in _TRAVERSAL_PRIMITIVES if p in flat],
    }
    total = sum(len(v) for v in primitives_found.values())
    weight = "high" if total >= 2 else "medium" if total == 1 else "low"
    return ToolResult(
        name="decode_payload",
        data={"layers": layers, "primitives": primitives_found, "primitive_count": total},
        weight=weight,
    )


# ---- Tool: IP reputation aggregator ------------------------------------

# Stand-in dataset. Production: query AbuseIPDB / GreyNoise / internal feed.
_KNOWN_BAD = {
    "185.220.101.45": {"abuse_score": 96, "categories": ["scanner", "bruteforce"], "tor_exit": True},
    "45.155.205.233": {"abuse_score": 88, "categories": ["sqli_attempts"], "tor_exit": False},
    "203.0.113.66":   {"abuse_score": 78, "categories": ["credential_stuffing"], "tor_exit": False},
}
_KNOWN_GOOD = {"10.20.30.40", "192.168.1.5", "172.16.0.10"}


def ip_reputation(ip: str) -> ToolResult:
    if ip in _KNOWN_BAD:
        rep = _KNOWN_BAD[ip]
        return ToolResult(
            name="ip_reputation",
            data={"ip": ip, "verdict": "known_malicious", **rep},
            weight="high",
        )
    if ip in _KNOWN_GOOD:
        return ToolResult(
            name="ip_reputation",
            data={"ip": ip, "verdict": "internal_known_good", "abuse_score": 0},
            weight="low",
        )
    return ToolResult(
        name="ip_reputation",
        data={"ip": ip, "verdict": "unknown", "abuse_score": None},
        weight="low",
    )


# ---- Tool: similar past requests --------------------------------------

# Stand-in: a tiny in-memory corpus of "labeled" past requests.
_PAST_INCIDENTS = [
    {"id": "INC-2026-0411", "snippet": "UNION SELECT 1,2,version()", "label": "malicious",
     "summary": "Confirmed SQLi exfil attempt; IP blocked, no impact."},
    {"id": "INC-2026-0388", "snippet": "<script>fetch('//evil", "label": "malicious",
     "summary": "Stored XSS in support form; remediated, customer notified."},
    {"id": "INC-2026-0299", "snippet": "scanner User-Agent nikto", "label": "benign",
     "summary": "Authorized internal pentest run; whitelisted for window."},
]


def similar_past_requests(snippet: str) -> ToolResult:
    s = snippet.lower()
    hits = [inc for inc in _PAST_INCIDENTS if inc["snippet"].lower()[:12] in s or s[:20] in inc["snippet"].lower()]
    if hits:
        labels = {h["label"] for h in hits}
        weight = "high" if "malicious" in labels and "benign" not in labels else "medium"
        return ToolResult(
            name="similar_past_requests",
            data={"hits": hits, "n": len(hits)},
            weight=weight,
        )
    return ToolResult(name="similar_past_requests", data={"hits": [], "n": 0}, weight="low")


# ---- Tool: user behavior baseline -------------------------------------

# Stand-in: hand-built baselines per user_id.
_USER_BASELINES = {
    "u_42891": {"typical_geos": ["IN-MH", "IN-KA"], "typical_endpoints": ["/api/account", "/api/balance"],
                "typical_hours_utc": [3, 4, 5, 12, 13], "session_count_24h": 8},
    "u_77104": {"typical_geos": ["US-CA"], "typical_endpoints": ["/api/transfer", "/api/account"],
                "typical_hours_utc": [16, 17, 18, 19], "session_count_24h": 4},
}


def user_baseline(user_id: Optional[str]) -> ToolResult:
    if not user_id or user_id not in _USER_BASELINES:
        return ToolResult(name="user_baseline", data={"user_id": user_id, "baseline": None}, weight="low")
    return ToolResult(
        name="user_baseline",
        data={"user_id": user_id, "baseline": _USER_BASELINES[user_id]},
        weight="medium",
    )


# ---- Helpers -----------------------------------------------------------

def run_all_tools(raw_payload: str, source_ip: str, user_id: Optional[str]) -> list[ToolResult]:
    return [
        decode_payload(raw_payload),
        ip_reputation(source_ip),
        similar_past_requests(raw_payload),
        user_baseline(user_id),
    ]
