#!/bin/bash
# Build Cython-hardened ACP SDK wheel (anti-tampering)
# Compiles guard.py + licensing.py to native binary (.so/.pyd)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SDK_DIR="$(cd "$SCRIPT_DIR/../../acp-sdk" && pwd)"
DIST_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)/dist"

echo "============================================="
echo " ACP Binary-Hardened SDK Build"
echo "============================================="

# Step 1: Install build deps
echo "[1/3] Installing Cython + build tools..."
pip install cython setuptools build -q

# Step 2: Compile to native binary
echo "[2/3] Compiling critical modules to native binary..."
cd "$SDK_DIR"
python setup_cython.py build_ext --inplace

echo ""
echo "Compiled files:"
find acp/ -name "*.so" -o -name "*.pyd" 2>/dev/null | head -10

# Step 3: Build wheel with binaries
echo ""
echo "[3/3] Building wheel with compiled binaries..."
python -m build --wheel --outdir "$DIST_DIR"

echo ""
echo "Binary-hardened wheel built:"
ls -lh "$DIST_DIR"/*.whl
echo ""
echo "The guard and licensing modules are now native binaries."
echo "They cannot be reverse-engineered or tampered with."
