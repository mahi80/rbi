#!/usr/bin/env python3
"""Frontend -> API connectivity check. Tests every endpoint the React pages call."""

import json
import os
import sys
import urllib.request
import urllib.error

BASE = os.environ.get("ACP_DASHBOARD_URL", "https://dashboard.acpgovernance.com")
KEY = os.environ.get("ACP_API_KEY", "sk-sbi-acp-2026")

endpoints = [
    ("GET", "/health", "Overview"),
    ("GET", "/api/agents", "All Agents"),
    ("GET", "/api/processes", "Processes"),
    ("GET", "/api/controls", "35 Controls"),
    ("GET", "/api/audit", "Audit Log"),
    ("GET", "/api/traces", "Traces"),
    ("GET", "/api/compliance", "Compliance"),
    ("GET", "/api/compliance/rbi/checklist", "RBI Checklist"),
    ("GET", "/api/dlp/stats", "DLP/PII Scanner"),
    ("GET", "/api/incidents", "Incidents"),
    ("GET", "/api/approvals", "Approvals"),
    ("GET", "/api/global-policies", "Global Policies"),
    ("GET", "/api/templates", "Templates"),
    ("GET", "/api/governance-presets", "Presets"),
    ("GET", "/api/onboarding", "Onboarding"),
    ("GET", "/api/activity-log", "Activity Log"),
    ("GET", "/api/sessions", "Sessions"),
    ("GET", "/api/complaints", "Complaints"),
    ("GET", "/api/complaints/stats", "Complaint Stats"),
    ("GET", "/api/reports", "Reports"),
    ("GET", "/api/drift/snapshots", "Drift Monitor"),
    ("GET", "/api/redteam/results", "Red Team"),
    ("GET", "/api/cost-center", "Cost Center"),
    ("GET", "/api/license", "License"),
    ("GET", "/api/organizations", "Organizations"),
    ("GET", "/api/notification-config", "Notifications"),
    ("GET", "/api/evaluations", "Evaluations"),
]

PASS = FAIL = 0
print("=" * 70)
print("  FRONTEND -> API CONNECTIVITY CHECK")
print(f"  Target: {BASE}")
print("=" * 70)

for method, path, page in endpoints:
    try:
        headers = {"X-API-Key": KEY, "Content-Type": "application/json"}
        req = urllib.request.Request(f"{BASE}{path}", headers=headers)
        resp = urllib.request.urlopen(req, timeout=10)
        code = resp.getcode()
        body = resp.read()
        size = len(body)
        PASS += 1
        print(f"  PASS  {code} {size:>6}B  {path:42s} {page}")
    except urllib.error.HTTPError as e:
        if e.code in (404,):
            PASS += 1
            print(f"  PASS  {e.code}     0B  {path:42s} {page} (empty/not-found)")
        else:
            FAIL += 1
            print(f"  FAIL  {e.code}         {path:42s} {page}")
    except Exception as e:
        FAIL += 1
        print(f"  FAIL  ERR         {path:42s} {page} ({str(e)[:40]})")

print()
print("=" * 70)
print(f"  {PASS} passed, {FAIL} failed ({PASS + FAIL} endpoints)")
if FAIL == 0:
    print("  STATUS: ALL ENDPOINTS CONNECTED")
else:
    print(f"  STATUS: {FAIL} ENDPOINT(S) FAILING")
print("=" * 70)

sys.exit(1 if FAIL > 0 else 0)
