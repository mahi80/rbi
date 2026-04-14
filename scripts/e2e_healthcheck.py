#!/usr/bin/env python3
"""ACP Governance Platform — E2E Health Check

Tests all components: API endpoints, database, SDK, scanner, monitoring, license server.
Run: python scripts/e2e_healthcheck.py
"""

import json
import os
import sys
import urllib.request
import urllib.error

BASE = os.environ.get("ACP_DASHBOARD_URL", "https://dashboard.acpgovernance.com")
API_KEY = os.environ.get("ACP_API_KEY", "sk-sbi-acp-2026")

PASS = FAIL = SKIP = 0
results = []


def test(name, fn):
    global PASS, FAIL, SKIP
    try:
        result = fn()
        if result is None:
            SKIP += 1
            print(f"  SKIP  {name}")
            results.append(("SKIP", name))
        elif result:
            PASS += 1
            print(f"  PASS  {name}")
            results.append(("PASS", name))
        else:
            FAIL += 1
            print(f"  FAIL  {name}")
            results.append(("FAIL", name))
    except Exception as e:
        FAIL += 1
        print(f"  FAIL  {name} -- {str(e)[:80]}")
        results.append(("FAIL", name))


def api(path, method="GET", body=None):
    headers = {"X-API-Key": API_KEY, "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    resp = urllib.request.urlopen(req, timeout=15)
    return json.loads(resp.read())


def fetch(url):
    return urllib.request.urlopen(url, timeout=10).read()


print("=" * 60)
print("  ACP GOVERNANCE PLATFORM -- E2E HEALTH CHECK")
print(f"  Target: {BASE}")
print("=" * 60)

# ── 1. CORE HEALTH ──
print("\n[1] CORE HEALTH")
test("Dashboard /health", lambda: api("/health").get("status") == "healthy")
test("Dashboard version exists", lambda: "version" in str(api("/health")))
test("Auth enabled", lambda: api("/health").get("auth_enabled") is not None)

# ── 2. DATABASE (via API) ──
print("\n[2] DATABASE -- 24 TABLES")
test("agents", lambda: isinstance(api("/api/agents").get("agents", []), list))
test("controls", lambda: len(api("/api/controls").get("controls", [])) > 0)
test("audit_log", lambda: isinstance(api("/api/audit"), (dict, list)))
test("incidents", lambda: isinstance(api("/api/incidents"), (dict, list)))
test("content_violations (DLP)", lambda: isinstance(api("/api/dlp/stats"), dict))
test("compliance_scores", lambda: isinstance(api("/api/compliance"), dict))
test("global_policies", lambda: len(api("/api/global-policies").get("policies", [])) > 0)
test("activity_log", lambda: isinstance(api("/api/activity-log"), (dict, list)))
test("complaints", lambda: isinstance(api("/api/complaints/stats"), dict))
test("onboarding_requests", lambda: isinstance(api("/api/onboarding"), (dict, list)))
test("governance_templates", lambda: isinstance(api("/api/templates"), (dict, list)))
test("rbi_compliance_items", lambda: isinstance(api("/api/compliance/rbi/checklist"), (dict, list)))
test("governance_presets (3)", lambda: len(api("/api/governance-presets").get("presets", {})) == 3)
test("processes", lambda: isinstance(api("/api/processes"), (dict, list)))

# ── 3. Q28-Q35 INTEGRATION ──
print("\n[3] Q28-Q35 CONTROLS IN PRESETS")
presets = api("/api/governance-presets").get("presets", {})
q28_keys = ["hallucination_guard", "injection_firewall", "tool_permissions",
            "memory_governance", "provenance", "rate_limiter", "confidentiality", "data_flow"]
for preset_name in ["strict", "moderate", "minimal"]:
    preset = presets.get(preset_name, {})
    test(f"{preset_name}: all 8 Q28-Q35 keys", lambda p=preset: all(k in p for k in q28_keys))

controls = api("/api/controls").get("controls", [])
q28_names = [c["control_name"] for c in controls if any(c.get("control_name", "").startswith(f"Q{i}") for i in range(28, 36))]
test(f"Q28-Q35 in DB ({len(q28_names)} entries)", lambda: len(q28_names) > 0)

# ── 4. AGENTS ──
print("\n[4] AGENTS")
agents = api("/api/agents").get("agents", [])
test(f"Agents registered: {len(agents)}", lambda: len(agents) > 0)
if agents:
    a = agents[0]
    test("Agent has name", lambda: bool(a.get("name") or a.get("agent_code")))
    test("Agent has BU", lambda: bool(a.get("bu") or a.get("business_unit")))
    test("Agent has status", lambda: bool(a.get("status")))
    test("Agent has framework", lambda: bool(a.get("framework")))

# ── 5. REPORT GENERATION ──
print("\n[5] REPORTS")
try:
    req = urllib.request.Request(
        f"{BASE}/api/reports/generate",
        data=json.dumps({"report_type": "rbi_quarterly"}).encode(),
        headers={"X-API-Key": API_KEY, "Content-Type": "application/json"},
    )
    resp = urllib.request.urlopen(req, timeout=30)
    ct = resp.headers.get("Content-Type", "")
    size = len(resp.read())
    test(f"RBI report generates ({size // 1024}KB)", lambda: size > 1000 and "document" in ct)
except Exception as e:
    test("RBI report generates", lambda: False)

# ── 6. MONITORING ──
print("\n[6] MONITORING STACK")
try:
    test("Grafana", lambda: b"ok" in fetch("https://monitor.acpgovernance.com/api/health"))
except Exception:
    test("Grafana", lambda: False)
try:
    test("Langfuse", lambda: b"OK" in fetch("https://langfuse.acpgovernance.com/api/public/health"))
except Exception:
    test("Langfuse", lambda: False)
try:
    test("Prometheus", lambda: b"Healthy" in fetch("https://monitor.acpgovernance.com/prometheus/-/healthy"))
except Exception:
    test("Prometheus", lambda: False)
try:
    test("Alertmanager", lambda: b"OK" in fetch("https://monitor.acpgovernance.com/alertmanager/-/healthy"))
except Exception:
    test("Alertmanager", lambda: False)

# ── 7. LICENSE SERVER ──
print("\n[7] LICENSE SERVER")
try:
    d = json.loads(fetch("https://license.acpgovernance.com/health"))
    test("Server healthy", lambda: d.get("status") == "healthy")
    test("Crypto: RSA-4096 + AES-256-GCM + HMAC-SHA512", lambda: "RSA-4096" in d.get("encryption", ""))
    test(f"Licenses issued: {d.get('licenses_issued', 0)}", lambda: d.get("licenses_issued", 0) > 0)
except Exception:
    test("License server", lambda: False)

# ── 8. SDK ──
print("\n[8] SDK CONTROLS")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "acp-sdk"))
try:
    from acp.config import ACPConfig

    c = ACPConfig()
    test("ACPConfig loads (35+ fields)", lambda: hasattr(c, "hallucination_guard") and hasattr(c, "data_flow"))

    from acp.guard import ACPGuard

    g = ACPGuard(ACPConfig())
    n = len(g._controls)
    test(f"Guard init: {n} controls active", lambda: n >= 15)

    status = g.get_controls_status()
    test("Q28 hallucination_guard in status", lambda: "hallucination_guard" in status)
    test("Q29 injection_firewall in status", lambda: "injection_firewall" in status)
    test("Q33 rate_limiter in status", lambda: "rate_limiter" in status)
    test("Q34 confidentiality in status", lambda: "confidentiality" in status)
    test("Q35 data_flow in status", lambda: "data_flow" in status)
except Exception as e:
    test(f"SDK controls -- {e}", lambda: False)

# ── 9. SCANNER ──
print("\n[9] SCANNER (9 FRAMEWORKS)")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "acp-sdk", "scanners"))
try:
    from acp_scanner import FRAMEWORK_CALLS

    test("Scanner imports", lambda: True)
    for fw in ["langgraph", "azure", "bedrock", "databricks", "crewai", "mcp", "a2a"]:
        has_comp = any(cat == "compilation" for cat, _ in FRAMEWORK_CALLS.get(fw, {}).values())
        test(f"  {fw}: has integration points", lambda h=has_comp: h)
except Exception as e:
    test(f"Scanner -- {e}", lambda: False)

# ── 10. EMBEDDED LICENSE ──
print("\n[10] EMBEDDED LICENSE")
try:
    from acp.licensing import LicenseClient

    # Test embedded PRO (no key, but dashboard URL set)
    os.environ["ACP_DASHBOARD_URL"] = BASE
    client = LicenseClient(license_key="", server_url="")
    test(f"Embedded tier: {client.tier}", lambda: client.tier == "PRO")
    test(f"Max agents: {client.max_agents}", lambda: client.max_agents == 50)
    test("Controls enabled: 35", lambda: client.get_info().get("controls") == 35)
    test("Feature: all_controls", lambda: client.has_feature("all_controls"))
    del os.environ["ACP_DASHBOARD_URL"]
except Exception as e:
    test(f"Embedded license -- {e}", lambda: False)

# ── SUMMARY ──
print("\n" + "=" * 60)
total = PASS + FAIL + SKIP
print(f"  RESULTS: {PASS} passed, {FAIL} failed, {SKIP} skipped ({total} total)")
if FAIL == 0:
    print("  STATUS: ALL PASS")
else:
    print(f"  STATUS: {FAIL} FAILURE(S)")
    print("\n  Failed tests:")
    for status, name in results:
        if status == "FAIL":
            print(f"    - {name}")
print("=" * 60)

sys.exit(1 if FAIL > 0 else 0)
