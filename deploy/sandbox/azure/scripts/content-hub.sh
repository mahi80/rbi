#!/usr/bin/env bash
# Install the Microsoft Sentinel content-hub solutions for the six assessment vendors.
#
#   ./content-hub.sh <subscription-id> <resource-group> <workspace-name> [list|install]
#
# `list` shows what the catalogue offers for each vendor (display name → content id),
# `install` (default) installs the first match per vendor. Installing the solution ships the
# data-connector definitions, parsers and workbooks; wiring each connector (API keys, CEF
# forwarding to the SOC VM on 514, the Sophos Azure Function) is still done in the portal —
# see README.md "Vendor feeds".
set -euo pipefail

SUB="${1:?subscription id}"; RG="${2:?resource group}"; WS="${3:?workspace name}"; MODE="${4:-install}"
API="2023-04-01-preview"
BASE="https://management.azure.com/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.OperationalInsights/workspaces/$WS/providers/Microsoft.SecurityInsights"

VENDORS=(
  "Sophos Endpoint Protection"
  "Zscaler Internet Access"
  "CrowdStrike Falcon Endpoint Protection"
  "Palo Alto Networks Cortex XDR"
  "Imperva Cloud WAF"
  "F5 BIG-IP"
  "Microsoft Defender for Cloud"
)

catalogue=$(az rest --method GET --url "$BASE/contentProductPackages?api-version=$API" --query "value[].{name:properties.displayName,id:properties.contentId,version:properties.version,kind:properties.contentKind}" -o json)

for v in "${VENDORS[@]}"; do
  match=$(jq -c --arg v "$v" '[.[] | select(.kind=="Solution") | select(.name | ascii_downcase | contains($v | ascii_downcase))] | .[0] // empty' <<<"$catalogue")
  if [ -z "$match" ]; then echo "✗ $v — no solution found in the catalogue (search the Content hub blade manually)"; continue; fi
  name=$(jq -r .name <<<"$match"); id=$(jq -r .id <<<"$match"); ver=$(jq -r .version <<<"$match")
  if [ "$MODE" = "list" ]; then echo "• $v → $name ($id @ $ver)"; continue; fi
  az rest --method PUT --url "$BASE/contentPackages/$id?api-version=$API" \
    --body "{\"properties\":{\"contentId\":\"$id\",\"contentKind\":\"Solution\",\"version\":\"$ver\",\"displayName\":\"$name\"}}" \
    -o none && echo "✓ $v → installed $name @ $ver"
done
