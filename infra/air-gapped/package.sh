#!/bin/bash
# ACP Air-Gapped Package Script
# Run this in a connected environment to download all images and charts.
# Output: acp-airgap-bundle.tar.gz (transfer to air-gapped network)

set -euo pipefail

BUNDLE_DIR="acp-bundle"
rm -rf "$BUNDLE_DIR"
mkdir -p "$BUNDLE_DIR/images" "$BUNDLE_DIR/helm" "$BUNDLE_DIR/pip"

echo "=== ACP Air-Gapped Packager ==="

# 1. Pull and save container images
echo "[1/4] Pulling container images..."
while IFS= read -r image; do
    [[ "$image" =~ ^#.*$ || -z "$image" ]] && continue
    echo "  Pulling: $image"
    docker pull "$image"
    safe_name=$(echo "$image" | tr '/:' '_')
    docker save "$image" -o "$BUNDLE_DIR/images/${safe_name}.tar"
done < image-list.txt

# 2. Package Helm charts
echo "[2/4] Packaging Helm charts..."
cp -r ../helm "$BUNDLE_DIR/helm/"

# 3. Package Python wheels
echo "[3/4] Downloading Python packages..."
pip download -d "$BUNDLE_DIR/pip" \
    fastapi uvicorn jinja2 python-multipart authlib httpx itsdangerous \
    pydantic opentelemetry-api opentelemetry-sdk \
    --no-deps 2>/dev/null || true

# 4. Build ACP SDK wheel
echo "[4/5] Building ACP SDK wheel..."
cd ../../acp-sdk
pip install build -q 2>/dev/null || true
python -m build --wheel --outdir "../infra/air-gapped/$BUNDLE_DIR/pip/" 2>/dev/null || {
    echo "  Wheel build failed — falling back to source copy"
}
cd ../infra/air-gapped

# 5. Package ACP source (fallback + services)
echo "[5/5] Packaging ACP source..."
cp -r ../../acp-sdk "$BUNDLE_DIR/"
cp -r ../../acp-evolve "$BUNDLE_DIR/"
cp -r ../../acp-gateway "$BUNDLE_DIR/"
cp -r ../../acp-dashboard "$BUNDLE_DIR/"
cp -r ../../acp-license-server "$BUNDLE_DIR/"
cp ../../.env.example "$BUNDLE_DIR/" 2>/dev/null || true

# Create tarball
echo "Creating bundle..."
tar czf acp-airgap-bundle.tar.gz -C "$BUNDLE_DIR" .
echo ""
echo "=== Bundle created: acp-airgap-bundle.tar.gz ==="
echo "    Size: $(du -h acp-airgap-bundle.tar.gz | cut -f1)"
echo ""
echo "Transfer this file to your air-gapped environment,"
echo "then run load.sh to import everything."

# Cleanup
rm -rf "$BUNDLE_DIR"
