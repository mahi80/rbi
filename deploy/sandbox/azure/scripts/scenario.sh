#!/usr/bin/env bash
# Sandbox scenario runner (runs on the RUNNER VM, against the Front Door hostname only).
#
#   ./scenario.sh <frontdoor-hostname> [scan|baseline|rate|all]
#
# This does NOT hand-roll exploit payloads. It drives two industry-standard, off-the-shelf
# web scanners that are already pulled on the runner VM, pointed at a deliberately-vulnerable
# sandbox app you own (OWASP Juice Shop) behind the WAF. The WAF classifies and logs their
# traffic, which flows Front Door WAF → AzureDiagnostics → Sentinel rule → SecurityAlert →
# AEGIS perimeter specialist. See docs/plans/aegis-sandbox-proof-plan.md (S1).
#
# Only ever target the Front Door hostname of your own sandbox; the WAF sits only in front of
# that. This is authorized testing of your own resources — keep it that way.
set -euo pipefail

HOST="${1:?front door hostname (terraform output frontdoor_hostname)}"
WHAT="${2:-all}"
BASE="https://$HOST"

say() { printf '\n\033[1;33m-- %s\033[0m\n' "$*"; }

# nuclei: community DAST ruleset. The http/ templates generate the recon + injection-probe
# traffic the WAF is meant to catch; we let the tool own the payloads rather than writing any.
scan() {
  say "nuclei DAST sweep → $BASE (community http templates)"
  docker run --rm projectdiscovery/nuclei:latest \
    -u "$BASE" -tags sqli,xss,lfi,rce,exposure -rl 20 -timeout 10 -silent -stats || true
}

# OWASP ZAP baseline: passive crawl + its standard active-scan probes. Same idea — a named,
# auditable tool does the probing.
baseline() {
  say "OWASP ZAP baseline scan → $BASE"
  docker run --rm ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t "$BASE" -I -m 2 || true
}

# Rate test: plain GETs to the home page, fast enough to trip the WAF RateLimitPerClient rule.
# No payloads — this exercises the "throttle" action AEGIS flips live first.
rate() {
  say "rate burst → $BASE/ (600 plain GETs, 20 parallel) — trips RateLimitPerClient"
  seq 600 | xargs -P 20 -I_ curl -s -o /dev/null -w '%{http_code}\n' "$BASE/" | sort | uniq -c
}

case "$WHAT" in
  scan)     scan ;;
  baseline) baseline ;;
  rate)     rate ;;
  all)      scan; baseline; rate ;;
  *) echo "unknown scenario '$WHAT' (scan|baseline|rate|all)"; exit 2 ;;
esac

say "done — watch alerts land: Sentinel Logs → SecurityAlert | where TimeGenerated > ago(15m)"
say "and the SOC service pick them up: journalctl -u aegis -f  (on the SOC VM)"
