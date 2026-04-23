"""In-process vuln_db.json refresher.

Replaces the GitHub Action that previously rebuilt vuln_db.json every 4
hours. That workflow consumed GitHub free-tier minutes; this module runs
the same job inside the acp-google container with zero GitHub cost.

Sources (in priority order — first wins on duplicate CVEs):

  1. ``curated_builtins.json`` — hand-curated advisories (MCP ecosystem
     disclosure 2026-04-15, typosquats, pattern rules). Always applied.
  2. **OSV.dev** — free, no quota, primary auto-source. Queries by the
     ACP-tracked package list.
  3. **GitHub Advisory Database** — via GraphQL with ``VULN_GH_TOKEN``
     env if present; skipped otherwise.
  4. **NVD** — skipped by default; set ``NVD_API_KEY`` to enable.

Writes atomically (temp file + rename). Optionally uploads to the
``aegis-vuln-db`` S3 bucket when AWS credentials are present in env so
the bucket stays canonical for any external consumers of the scanner.

Usage:

    from vuln_scanner.db_refresher import refresh_db
    stats = refresh_db(upload_s3=True)
    # {'total_packages': 74, 'total_entries': 1608, 'curated_added': 16,
    #  'osv_added': 1548, ...}
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import urllib.request
import urllib.error

log = logging.getLogger("vuln_scanner.db_refresher")

HERE = Path(__file__).parent
DB_PATH = HERE / "vuln_db.json"
CURATED_PATH = HERE / "curated_builtins.json"
S3_BUCKET = "aegis-vuln-db"
S3_KEY = "vuln_db.json"

# Packages ACP agents commonly depend on. OSV queries are keyed off this
# list so we don't blindly pull every package OSV knows about.
TRACKED_PACKAGES = [
    # Core agent frameworks
    "langchain", "langchain-core", "langchain-community", "langchain-experimental",
    "langchain-chatchat", "langgraph", "langsmith",
    "crewai", "llama-index", "haystack-ai", "autogen", "pyautogen",
    "semantic-kernel",
    # LLM clients
    "anthropic", "openai", "google-generativeai", "mistralai",
    "boto3", "azure-ai-inference",
    # MCP ecosystem (April 2026 disclosure)
    "mcp", "fastmcp", "mcp-inspector", "librechat", "flowise", "upsonic",
    "litellm", "agent-zero", "gpt-researcher", "jaaz", "weknora", "bisheng",
    "fay-digital-human-framework",
    # Orchestration / runtime
    "fastapi", "starlette", "uvicorn", "httpx", "requests",
    "sqlalchemy", "alembic", "psycopg2-binary", "redis",
    "pydantic", "pydantic-settings",
    # Scanner / security deps
    "python-jose", "pyjwt", "cryptography", "paramiko",
    # Data / ML
    "numpy", "pandas", "scikit-learn", "torch", "transformers",
]


def refresh_db(
    *,
    upload_s3: bool = False,
    include_nvd: bool | None = None,
    include_github: bool | None = None,
    merge_existing: bool = True,
) -> dict[str, Any]:
    """Rebuild vuln_db.json from curated + live sources. Returns stats dict.

    ``include_nvd`` / ``include_github`` default to auto-detecting the
    relevant API key in env (None → use env signal; True → force; False
    → skip even if key is present).

    ``merge_existing=True`` (default) preserves any entries already in
    vuln_db.json that aren't returned by the live sources — important
    so a transient OSV outage doesn't wipe the DB down to curated-only.
    Dedup key is (package_name, cve_or_vuln_id).
    """
    stats: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "curated_added": 0,
        "osv_added": 0,
        "github_added": 0,
        "nvd_added": 0,
        "preserved_from_existing": 0,
        "errors": [],
        "s3_uploaded": False,
    }

    packages: dict[str, list[dict[str, Any]]] = {}
    typosquats: dict[str, str] = {}
    mcp_risk_patterns: list[dict[str, Any]] = []

    # 0. Seed from the existing vuln_db.json so transient OSV/GHA outages
    # don't nuke historic entries. We dedupe later against new pulls.
    if merge_existing and DB_PATH.exists():
        try:
            existing = json.loads(DB_PATH.read_text(encoding="utf-8"))
            for pkg, entries in (existing.get("packages", {}) or {}).items():
                if isinstance(entries, list):
                    packages[pkg] = list(entries)
            typosquats.update(existing.get("typosquats", {}) or {})
            seeded = sum(len(v) for v in packages.values())
            log.info(f"[Refresh] Seeded {seeded} existing entries (preserved)")
            stats["preserved_from_existing"] = seeded
        except Exception as e:
            log.warning(f"[Refresh] Could not seed from existing DB: {e}")

    # 1. Curated builtins — dedupe against existing entries so re-running
    # the refresh doesn't duplicate rows.
    try:
        curated = _load_curated()
        for pkg, entries in (curated.get("packages", {}) or {}).items():
            added = _dedup_merge(packages, pkg, entries)
            stats["curated_added"] += added
        typosquats.update(curated.get("typosquats", {}) or {})
        mcp_risk_patterns = curated.get("mcp_risk_patterns", []) or []
        log.info(
            f"[Refresh] Loaded {stats['curated_added']} curated entries from "
            f"{CURATED_PATH.name}"
        )
    except Exception as e:
        stats["errors"].append(f"curated: {e}")
        log.warning(f"[Refresh] Curated load failed: {e}")

    # 2. OSV.dev — free, unlimited, primary live source.
    try:
        added = _fetch_osv(packages)
        stats["osv_added"] = added
        log.info(f"[Refresh] OSV added {added} entries")
    except Exception as e:
        stats["errors"].append(f"osv: {e}")
        log.warning(f"[Refresh] OSV fetch failed: {e}")

    # 3. GitHub Advisory — optional, with token.
    if include_github is None:
        include_github = bool(os.environ.get("VULN_GH_TOKEN") or os.environ.get("GH_TOKEN"))
    if include_github:
        try:
            stats["github_added"] = _fetch_github_advisory(packages)
        except Exception as e:
            stats["errors"].append(f"github: {e}")

    # 4. NVD — optional, with API key.
    if include_nvd is None:
        include_nvd = bool(os.environ.get("NVD_API_KEY"))
    if include_nvd:
        try:
            stats["nvd_added"] = _fetch_nvd(packages)
        except Exception as e:
            stats["errors"].append(f"nvd: {e}")

    # 5. Assemble + write atomically.
    total_entries = sum(len(v) for v in packages.values())
    sources = ["Curated Builtin", "OSV"]
    if stats["github_added"]:
        sources.append("GitHub Advisory")
    if stats["nvd_added"]:
        sources.append("NVD")

    new_db = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sources": sources,
            "total_packages": len(packages),
            "total_entries": total_entries,
            "schema_version": "2.1",
            "refreshed_by": "acp-dashboard.db_refresher",
        },
        "packages": packages,
        "typosquats": typosquats,
        "mcp_risk_patterns": mcp_risk_patterns,
    }

    _atomic_write_json(DB_PATH, new_db)
    stats.update({
        "total_packages": len(packages),
        "total_entries": total_entries,
        "sources": sources,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    })
    log.info(
        f"[Refresh] Wrote {DB_PATH.name}: "
        f"{len(packages)} packages, {total_entries} entries"
    )

    # 6. Optional S3 upload so any external consumer gets the update.
    if upload_s3:
        try:
            uploaded = _upload_to_s3(DB_PATH)
            stats["s3_uploaded"] = uploaded
        except Exception as e:
            stats["errors"].append(f"s3: {e}")
            log.warning(f"[Refresh] S3 upload failed: {e}")

    return stats


def _load_curated() -> dict[str, Any]:
    if not CURATED_PATH.exists():
        return {"packages": {}, "typosquats": {}, "mcp_risk_patterns": []}
    return json.loads(CURATED_PATH.read_text(encoding="utf-8"))


def _fetch_osv(packages: dict[str, list]) -> int:
    """Query OSV.dev for every tracked package. Free, no quota."""
    added = 0
    url = "https://api.osv.dev/v1/query"
    for pkg in TRACKED_PACKAGES:
        try:
            body = json.dumps({"package": {"name": pkg, "ecosystem": "PyPI"}}).encode()
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
            vulns = data.get("vulns", []) or []
            pkg_entries: list[dict[str, Any]] = []
            for v in vulns:
                entry = _osv_to_entry(v)
                if entry:
                    pkg_entries.append(entry)
            if pkg_entries:
                added += _dedup_merge(packages, pkg, pkg_entries)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue  # package unknown to OSV — fine
            log.debug(f"[OSV] {pkg}: HTTP {e.code}")
        except Exception as e:
            log.debug(f"[OSV] {pkg}: {e}")
    return added


def _dedup_merge(
    packages: dict[str, list[dict[str, Any]]],
    pkg: str,
    new_entries: list[dict[str, Any]],
) -> int:
    """Merge ``new_entries`` into ``packages[pkg]`` deduping by CVE / vuln_id.

    Returns the number of newly-added rows (existing matches are kept as-is
    rather than overwritten — we prefer the oldest entry's metadata for
    stability).
    """
    bucket = packages.setdefault(pkg, [])
    seen_keys = {_entry_key(e) for e in bucket}
    added = 0
    for e in new_entries:
        key = _entry_key(e)
        if key in seen_keys:
            continue
        bucket.append(e)
        seen_keys.add(key)
        added += 1
    return added


def _entry_key(e: dict[str, Any]) -> str:
    """Stable identity for dedup — prefer CVE, fall back to vuln_id, finally summary hash."""
    for k in ("cve", "vuln_id"):
        v = e.get(k, "")
        if v and v != "N/A":
            return f"{k}:{v}"
    # last-resort: hash of reason + first version so we don't lose info
    reason = (e.get("reason", "") or "")[:80]
    vs = ",".join(e.get("versions", []))
    return f"hash:{hash((reason, vs))}"


def _osv_to_entry(v: dict) -> dict | None:
    """Convert OSV record to our vuln_db entry shape.

    ``aliases`` comes back as a list of strings ("CVE-2023-36258"), NOT
    a list of dicts. Handle both shapes defensively so a future OSV
    schema change doesn't silently drop every entry.
    """
    def _alias_id(a) -> str:
        if isinstance(a, str):
            return a
        if isinstance(a, dict):
            return a.get("id", "")
        return ""
    aliases = v.get("aliases", []) or []
    cve_ids = [aid for aid in (_alias_id(a) for a in aliases) if aid.startswith("CVE-")]
    cve = cve_ids[0] if cve_ids else v.get("id", "")
    # Extract affected version ranges (best effort).
    versions: list[str] = []
    for aff in v.get("affected", []) or []:
        for r in aff.get("ranges", []) or []:
            for ev in r.get("events", []) or []:
                if "introduced" in ev:
                    versions.append(f">={ev['introduced']}")
                if "fixed" in ev:
                    versions.append(f"<{ev['fixed']}")
    if not versions:
        versions = ["*"]
    severity_map = {
        "CRITICAL": "CRITICAL", "HIGH": "HIGH", "MODERATE": "MEDIUM",
        "MEDIUM": "MEDIUM", "LOW": "LOW",
    }
    sev_raw = (v.get("database_specific", {}) or {}).get("severity", "")
    severity = severity_map.get(str(sev_raw).upper(), "MEDIUM")
    summary = v.get("summary") or ""
    details = (v.get("details") or "")[:400]
    refs = v.get("references", []) or []
    action = f"See: {refs[0].get('url', '')}" if refs else "Upgrade to a patched version."
    return {
        "versions": versions,
        "reason": f"{summary} — {details}" if summary else details,
        "severity": severity,
        "cve": cve,
        "action": action,
        "source": "OSV",
        "vuln_id": v.get("id", ""),
    }


def _fetch_github_advisory(packages: dict[str, list]) -> int:
    """Query GitHub Advisory DB via GraphQL. Requires VULN_GH_TOKEN."""
    token = os.environ.get("VULN_GH_TOKEN") or os.environ.get("GH_TOKEN", "")
    if not token:
        return 0
    added = 0
    # GitHub GraphQL: severity lives on SecurityAdvisory, not on CVSS
    # (CVSS only has score + vectorString). Earlier versions of this
    # query hit 'Field severity doesn't exist on type CVSS' and silently
    # returned zero nodes.
    query = """
    query($pkg: String!) {
      securityVulnerabilities(first: 100, package: $pkg, ecosystem: PIP) {
        nodes {
          advisory {
            ghsaId
            summary
            description
            severity
            cvss { score }
            references { url }
          }
          package { name }
          vulnerableVersionRange
          firstPatchedVersion { identifier }
        }
      }
    }
    """
    for pkg in TRACKED_PACKAGES:
        try:
            body = json.dumps({"query": query, "variables": {"pkg": pkg}}).encode()
            req = urllib.request.Request(
                "https://api.github.com/graphql",
                data=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
            nodes = (
                data.get("data", {})
                .get("securityVulnerabilities", {})
                .get("nodes", [])
                or []
            )
            pkg_entries: list[dict[str, Any]] = []
            for n in nodes:
                entry = _gha_to_entry(n)
                if entry:
                    pkg_entries.append(entry)
            if pkg_entries:
                added += _dedup_merge(packages, pkg, pkg_entries)
        except Exception as e:
            log.debug(f"[GHA] {pkg}: {e}")
    return added


def _gha_to_entry(n: dict) -> dict | None:
    adv = n.get("advisory") or {}
    # SecurityAdvisory.severity enum: CRITICAL / HIGH / MODERATE / LOW.
    sev = adv.get("severity") or ""
    severity_map = {"CRITICAL": "CRITICAL", "HIGH": "HIGH", "MODERATE": "MEDIUM", "LOW": "LOW"}
    severity = severity_map.get(str(sev).upper(), "MEDIUM")
    patched = (n.get("firstPatchedVersion") or {}).get("identifier", "")
    vrange = n.get("vulnerableVersionRange", "*") or "*"
    refs = adv.get("references", []) or []
    return {
        "versions": [vrange],
        "reason": adv.get("summary", "") + " — " + (adv.get("description") or "")[:300],
        "severity": severity,
        "cve": adv.get("ghsaId", ""),
        "action": f"Upgrade to {patched}. See: {refs[0].get('url','') if refs else ''}",
        "source": "GitHub Advisory",
        "vuln_id": adv.get("ghsaId", ""),
    }


def _fetch_nvd(packages: dict[str, list]) -> int:
    """NVD API is very slow without a key and heavily rate-limited. Skipped
    by default to avoid stalling refreshes. Implement if you really need it."""
    return 0


def _atomic_write_json(path: Path, obj: Any) -> None:
    """Write JSON to a temp file in the same dir + rename."""
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".tmp", dir=str(path.parent),
        delete=False, encoding="utf-8",
    )
    try:
        json.dump(obj, tmp, indent=2, default=str)
        tmp.flush()
        tmp_name = tmp.name
    finally:
        tmp.close()
    os.replace(tmp_name, str(path))


def _upload_to_s3(path: Path) -> bool:
    """Upload vuln_db.json to the aegis-vuln-db bucket. Requires boto3 +
    AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY. Returns True on success."""
    ak = os.environ.get("AWS_ACCESS_KEY_ID")
    sk = os.environ.get("AWS_SECRET_ACCESS_KEY")
    if not ak or not sk:
        log.info("[S3] AWS creds not in env — skipping upload")
        return False
    try:
        import boto3
    except ImportError:
        log.warning("[S3] boto3 not installed — skipping upload")
        return False
    try:
        client = boto3.client(
            "s3",
            aws_access_key_id=ak,
            aws_secret_access_key=sk,
            region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        )
        client.put_object(
            Bucket=S3_BUCKET,
            Key=S3_KEY,
            Body=path.read_bytes(),
            ContentType="application/json",
            ACL="public-read",
        )
        log.info(f"[S3] Uploaded {path.name} → s3://{S3_BUCKET}/{S3_KEY}")
        return True
    except Exception as e:
        log.warning(f"[S3] Upload failed: {e}")
        return False


# ── Standalone entry-point ───────────────────────────────


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload-s3", action="store_true", help="Upload to aegis-vuln-db bucket")
    args = ap.parse_args()
    stats = refresh_db(upload_s3=args.upload_s3)
    print(json.dumps(stats, indent=2, default=str))
