"""WAF consumer — Imperva (Cloud WAF / SecureSphere) and F5 ASM / Advanced WAF.

Both products export attack events as syslog lines; this consumer reads
those lines from a file, a socket-fed spool, or any iterable and yields
AEGIS perimeter alerts. Three wire formats are understood:

    CEF          "CEF:0|Vendor|Product|Version|SignatureId|Name|Severity|k=v k=v ..."
                 Imperva Cloud WAF ("Incapsula|SIEMintegration"), Imperva
                 SecureSphere, F5 ASM in CEF mode.
    F5 ASM kv    F5's default remote-logging profile: 'attack_type="...",
                 ip_client="1.2.3.4",request="GET /x HTTP/1.1",uri="/x",...'
    JSON lines   one event object per line (Imperva API exports, F5 JSON
                 logging profile).

Field mapping is table-driven per vendor so new keys are one line each;
the untouched event is kept under ``raw`` for the specialist's evidence.
No network code here on purpose — the WAF *enforcement* connector (roadmap
Phase 1) is where the vendor APIs live; ingestion stays a passive reader.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from .base import AlertCheckpoint, BaseConsumer, normalize_severity, severity_to_score

_log = logging.getLogger("aegis.ingest.waf")

_CEF_PREFIX = re.compile(r"^.*?CEF:(\d+)\|")  # tolerate any syslog prefix, incl. "ASM:CEF:0|"
_CEF_KEY_AT = re.compile(r"(?:^|\s)(\w+)=")  # a key starts a token only after whitespace
_F5_KV = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')

_F5_MAP = {
    "ip_client": "source_ip", "uri": "url", "request": "payload", "attack_type": "attack_type",
    "sig_names": "signature", "sig_ids": "signature_ids", "violations": "violations",
    "severity": "severity", "method": "http_method", "geo_location": "geo", "username": "user_id",
    "policy_name": "policy", "response_code": "response_code", "ip_client_port": "src_port",
    "dest_ip": "dest_ip", "web_application_name": "app", "support_id": "support_id",
    "request_status": "action", "date_time": "timestamp", "violation_rating": "violation_rating",
    "unit_hostname": "waf_host", "management_ip_address": "waf_mgmt_ip",
}
_IMPERVA_MAP = {
    "src": "source_ip", "request": "url", "requestMethod": "http_method", "act": "action",
    "cs1": "signature", "cs3": "rule_id", "cs4": "visitor_id", "cs5": "threat_type",
    "cs6": "client_app", "cs8": "attack_id", "cs9": "site", "suid": "user_id",
    "deviceExternalId": "event_id", "sourceServiceName": "site", "siteid": "site_id",
    "ccode": "geo", "xff": "x_forwarded_for", "start": "timestamp", "ref": "referrer",
    "requestClientApplication": "user_agent", "postbody": "post_body", "qstr": "query_string",
    "filePermission": "signature_file", "cn1": "response_code", "sPort": "src_port",
    "dproc": "dest_port", "fileid": "file_id",
}
_JSON_MAP = {
    "client_ip": "source_ip", "src_ip": "source_ip", "ip": "source_ip", "srcIp": "source_ip",
    "request_uri": "url", "uri": "url", "path": "url", "requestUrl": "url",
    "attack_type": "attack_type", "attackType": "attack_type", "signature": "signature",
    "sig_names": "signature", "ruleName": "signature", "severity": "severity", "method": "http_method",
    "http_method": "http_method", "user": "user_id", "username": "user_id", "geo": "geo",
    "country": "geo", "timestamp": "timestamp", "time": "timestamp", "@timestamp": "timestamp",
    "request": "payload", "raw_request": "payload", "action": "action", "host": "host",
}

_ATTACK_SEVERITY_HINT = {
    "sql injection": "high", "sqli": "high", "command execution": "critical", "remote code execution": "critical",
    "path traversal": "high", "xss": "medium", "cross site scripting": "medium",
    "illegal resource access": "medium", "bot": "medium", "ddos": "high", "credential stuffing": "high",
    "brute force": "high", "information leakage": "low", "scanner": "medium",
}


def parse_cef(line: str) -> Optional[dict]:
    """CEF line → {'vendor','product','version','signature_id','name','severity','ext':{...}}."""
    m = _CEF_PREFIX.match(line)
    if not m:
        return None
    body = line[m.end():]
    # header is 6 more pipe-separated fields; '\|' inside a field is an escaped pipe
    parts: list[str] = []
    cur = []
    i = 0
    while i < len(body) and len(parts) < 6:
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            cur.append(body[i + 1]); i += 2; continue
        if ch == "|":
            parts.append("".join(cur)); cur = []; i += 1; continue
        cur.append(ch); i += 1
    if len(parts) < 6:
        return None
    ext_raw = body[i:]
    ext: dict[str, str] = {}
    # Values may contain spaces and (in sloppy exports) unescaped '='; a new
    # key only begins after whitespace, so slice between key positions.
    keys = list(_CEF_KEY_AT.finditer(ext_raw))
    for n, m in enumerate(keys):
        start = m.end()
        end = keys[n + 1].start() if n + 1 < len(keys) else len(ext_raw)
        ext[m.group(1)] = ext_raw[start:end].replace("\\=", "=").replace("\\\\", "\\").strip()
    # CEF 'csNLabel=Name' pairs: expose 'Name' → value too
    for k, v in list(ext.items()):
        if k.endswith("Label") and k[:-5] in ext:
            ext[v.strip()] = ext[k[:-5]]
    return {
        "vendor": parts[0], "product": parts[1], "version": parts[2],
        "signature_id": parts[3], "name": parts[4], "severity": parts[5], "ext": ext,
    }


def parse_f5_kv(line: str) -> Optional[dict]:
    """F5 ASM 'key="value",key="value"' remote-logging line → dict (or None)."""
    pairs = _F5_KV.findall(line)
    if len(pairs) < 3:
        return None
    return {k: v.replace('\\"', '"') for k, v in pairs}


class WafConsumer(BaseConsumer):
    name = "waf"

    def __init__(self, *, vendor: str = "auto", checkpoint: Optional[AlertCheckpoint] = None):
        super().__init__(checkpoint)
        self.vendor = vendor

    # ------------------------------------------------------------- fetch --

    def fetch(self, *, lines: Optional[Iterable[str]] = None, path: Optional[str | Path] = None) -> Iterator[str]:
        if lines is not None:
            for ln in lines:
                if ln and ln.strip():
                    yield ln.rstrip("\n")
            return
        if path is None:
            raise ValueError("WafConsumer.fetch needs lines= or path=")
        with Path(path).open("r", encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                if ln.strip():
                    yield ln.rstrip("\n")

    # --------------------------------------------------------- normalize --

    def normalize(self, line: str) -> Optional[dict]:
        line = line.strip()
        if line.startswith("{"):
            return self._from_json(json.loads(line))
        cef = parse_cef(line)
        if cef is not None:
            return self._from_cef(cef)
        kv = parse_f5_kv(line)
        if kv is not None:
            return self._from_f5(kv)
        return None

    def _from_cef(self, cef: dict) -> dict:
        vendor = cef["vendor"].lower()
        ext = cef["ext"]
        if "f5" in vendor:
            alert = self._map(ext, _F5_MAP, source="F5 ASM")
        elif "imperva" in vendor or "incapsula" in vendor:
            alert = self._map(ext, _IMPERVA_MAP, source="Imperva WAF")
        else:
            alert = self._map(ext, {**_IMPERVA_MAP, **_F5_MAP}, source=f"{cef['vendor']} {cef['product']}".strip())
        alert.setdefault("attack_type", cef["name"])
        alert["signature_id"] = cef.get("signature_id", "")
        alert["severity"] = normalize_severity(alert.get("severity") or cef.get("severity"))
        if "id" not in alert:
            alert["id"] = self._make_id(alert, ext.get("deviceExternalId") or ext.get("support_id")
                                        or ext.get("fileid") or ext.get("rt") or ext.get("start"))
        alert["raw"] = {"cef": {k: v for k, v in cef.items() if k != "ext"}, **ext}
        return self._finish(alert)

    def _from_f5(self, kv: dict) -> dict:
        alert = self._map(kv, _F5_MAP, source="F5 ASM")
        alert["severity"] = normalize_severity(kv.get("severity") or _ATTACK_SEVERITY_HINT.get(
            str(alert.get("attack_type", "")).lower(), "medium"))
        if "id" not in alert:
            alert["id"] = self._make_id(alert, kv.get("support_id"))
        alert["raw"] = dict(kv)
        return self._finish(alert)

    def _from_json(self, obj: dict) -> Optional[dict]:
        if not isinstance(obj, dict):
            return None
        src = str(obj.get("vendor") or obj.get("product") or obj.get("source") or "").lower()
        source = "F5 ASM" if "f5" in src else "Imperva WAF" if ("imperva" in src or "incapsula" in src) else (obj.get("source") or "WAF")
        alert = self._map(obj, _JSON_MAP, source=str(source))
        alert["severity"] = normalize_severity(obj.get("severity") or _ATTACK_SEVERITY_HINT.get(
            str(alert.get("attack_type", "")).lower(), "medium"))
        if "id" not in alert:
            alert["id"] = self._make_id(alert, obj.get("id") or obj.get("event_id") or obj.get("support_id"))
        alert["raw"] = obj
        return self._finish(alert)

    @staticmethod
    def _map(src: dict, mapping: dict, *, source: str) -> dict:
        alert: dict[str, Any] = {"source": source}
        for k, v in src.items():
            tgt = mapping.get(k)
            if tgt and v not in (None, ""):
                alert.setdefault(tgt, v)
        return alert

    @staticmethod
    def _make_id(alert: dict, vendor_id: Any) -> str:
        if vendor_id:
            return f"WAF-{str(vendor_id)[:48]}"
        import hashlib
        seed = "|".join(str(alert.get(k, "")) for k in ("source", "source_ip", "url", "timestamp", "signature", "payload"))
        return "WAF-" + hashlib.sha256(seed.encode()).hexdigest()[:16]

    @staticmethod
    def _finish(alert: dict) -> dict:
        alert["anomaly_score"] = severity_to_score(alert.get("severity"))
        if "payload" not in alert:
            method = alert.get("http_method", "GET")
            url = alert.get("url", "")
            qs = alert.get("query_string")
            alert["payload"] = f"{method} {url}{('?' + qs) if qs and '?' not in str(url) else ''} HTTP/1.1".strip()
        for k in ("payload", "url"):
            if k in alert:
                alert[k] = str(alert[k])[:4000]
        if "user_id" not in alert:
            alert["user_id"] = "anonymous"
        atk = alert.get("attack_type") or alert.get("signature") or "WAF event"
        alert["note"] = f"{atk} from {alert.get('source_ip', '?')} on {alert.get('url', '?')} ({alert['source']})"
        return alert
