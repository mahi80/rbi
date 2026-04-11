#!/bin/bash
# ACP Air-Gapped Load Script
# Run this in the air-gapped environment after transferring the bundle.
# Loads images into local Docker/registry and installs packages.

set -euo pipefail

BUNDLE="acp-airgap-bundle.tar.gz"
EXTRACT_DIR="acp-bundle"

if [ ! -f "$BUNDLE" ]; then
    echo "ERROR: $BUNDLE not found. Transfer it from the connected environment first."
    exit 1
fi

echo "=== ACP Air-Gapped Loader ==="

# Extract
echo "[1/5] Extracting bundle..."
mkdir -p "$EXTRACT_DIR"
tar xzf "$BUNDLE" -C "$EXTRACT_DIR"

# Load Docker images
echo "[2/5] Loading container images..."
for image_tar in "$EXTRACT_DIR/images/"*.tar; do
    [ -f "$image_tar" ] || continue
    echo "  Loading: $(basename "$image_tar")"
    docker load -i "$image_tar"
done

# If Harbor registry is available, push images
REGISTRY="${HARBOR_REGISTRY:-}"
if [ -n "$REGISTRY" ]; then
    echo "[3/5] Pushing to private registry: $REGISTRY"
    while IFS= read -r image; do
        [[ "$image" =~ ^#.*$ || -z "$image" ]] && continue
        new_tag="$REGISTRY/$image"
        docker tag "$image" "$new_tag"
        docker push "$new_tag"
        echo "  Pushed: $new_tag"
    done < "$EXTRACT_DIR/../image-list.txt"
else
    echo "[3/5] No HARBOR_REGISTRY set — images available locally only"
fi

# Install Python packages
echo "[4/5] Installing Python packages (offline)..."
if [ -d "$EXTRACT_DIR/pip" ]; then
    pip install --no-index --find-links="$EXTRACT_DIR/pip" \
        fastapi uvicorn jinja2 pydantic 2>/dev/null || true
fi

# Install ACP SDK (prefer wheel, fallback to source)
echo "[5/5] Installing ACP SDK..."
ACP_WHEEL=$(find "$EXTRACT_DIR/pip" -name "acp_sdk-*.whl" 2>/dev/null | head -1)
if [ -n "$ACP_WHEEL" ]; then
    echo "  Installing from wheel: $(basename "$ACP_WHEEL")"
    pip install "$ACP_WHEEL" 2>/dev/null || pip install --no-index --find-links="$EXTRACT_DIR/pip" "$ACP_WHEEL"
elif [ -d "$EXTRACT_DIR/acp-sdk" ]; then
    echo "  Installing from source (no wheel found)"
    cd "$EXTRACT_DIR/acp-sdk" && pip install . && cd -
fi

echo ""
echo "=== ACP loaded successfully ==="
echo ""
echo "Next steps:"
echo "  1. Copy .env.example to .env and configure"
echo "  2. For Docker: cd acp-dashboard && python app.py"
echo "  3. For K8s: helm install acp helm/acp-gateway -f helm/values/values-onprem.yaml"
echo ""
echo "Note: For LLM, use on-prem model (vLLM, Ollama, TGI) — no cloud API needed"

# Cleanup
rm -rf "$EXTRACT_DIR"
