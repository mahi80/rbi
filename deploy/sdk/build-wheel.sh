#!/bin/bash
# Build ACP SDK distributable wheel
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SDK_DIR="$(cd "$SCRIPT_DIR/../../acp-sdk" && pwd)"
DIST_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/dist"

echo "Building ACP SDK wheel..."
cd "$SDK_DIR"
pip install build -q
python -m build --wheel --outdir "$DIST_DIR"

echo ""
echo "Wheel built:"
ls -lh "$DIST_DIR"/*.whl
echo ""
echo "Install with: pip install $DIST_DIR/acp_sdk-*.whl"
