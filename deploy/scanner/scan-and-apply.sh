#!/bin/bash
# ACP Scanner + Auto-Apply — one-shot script
# Usage: bash scan-and-apply.sh <client-code-dir> [--bu <bu>] [--budget <$>] [--dashboard-url <url>]
set -euo pipefail

CODE_DIR="${1:?Usage: $0 <client-code-dir> [--bu <bu>] [--budget <budget>] [--dashboard-url <url>] [--api-key <key>]}"
shift

BU="default"
BUDGET="5.0"
DASHBOARD_URL=""
API_KEY=""

while [[ $# -gt 0 ]]; do
  case $1 in
    --bu) BU="$2"; shift 2 ;;
    --budget) BUDGET="$2"; shift 2 ;;
    --dashboard-url) DASHBOARD_URL="$2"; shift 2 ;;
    --api-key) API_KEY="$2"; shift 2 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

REPORT_FILE="/tmp/acp-scan-$(date +%s).json"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SDK_DIR="$(cd "$SCRIPT_DIR/../../acp-sdk" && pwd)"

echo "============================================="
echo " ACP Scanner + Auto-Apply"
echo "============================================="
echo " Target:    $CODE_DIR"
echo " BU:        $BU"
echo " Budget:    \$$BUDGET"
echo " Dashboard: ${DASHBOARD_URL:-not set}"
echo "============================================="

# Step 1: Ensure SDK is installed
echo ""
echo "[1/3] Installing ACP SDK..."
pip install -e "$SDK_DIR" -q 2>/dev/null || pip install "$SDK_DIR" -q

# Step 2: Scan
echo "[2/3] Scanning codebase..."
python "$SDK_DIR/scanners/acp_scanner.py" "$CODE_DIR" --output "$REPORT_FILE"

if [ ! -f "$REPORT_FILE" ]; then
  echo "Scanner did not produce a report file. Check output above."
  exit 1
fi

echo ""
echo "Report saved: $REPORT_FILE"

# Step 3: Auto-apply (dry-run first)
echo ""
echo "[3/3] Auto-applying governance..."

APPLY_ARGS="$REPORT_FILE --bu $BU --budget $BUDGET"
[ -n "$DASHBOARD_URL" ] && APPLY_ARGS="$APPLY_ARGS --dashboard-url $DASHBOARD_URL"
[ -n "$API_KEY" ] && APPLY_ARGS="$APPLY_ARGS --api-key $API_KEY"

echo "--- DRY RUN ---"
python "$SDK_DIR/scanners/acp_apply.py" $APPLY_ARGS --dry-run 2>&1 || true

echo ""
read -p "Apply changes for real? (y/N) " confirm
if [[ "$confirm" =~ ^[yY] ]]; then
  python "$SDK_DIR/scanners/acp_apply.py" $APPLY_ARGS
  echo ""
  echo "Governance applied. Next steps:"
  echo "  1. Set ACP_LICENSE_KEY in your .env"
  echo "  2. Set ACP_DASHBOARD_URL in your .env"
  echo "  3. Rebuild and restart your app"
else
  echo "Skipped. Run without --dry-run when ready."
fi
