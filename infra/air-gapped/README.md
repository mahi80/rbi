# Air-Gapped Deployment

Deploy ACP in environments with no internet access.

## Steps

### 1. Package (connected environment)
```bash
cd infra/air-gapped
chmod +x package.sh
./package.sh
# Creates: acp-airgap-bundle.tar.gz
```

### 2. Transfer
Copy `acp-airgap-bundle.tar.gz` to the air-gapped environment via secure media (USB, tape, SFTP).

### 3. Load (air-gapped environment)
```bash
chmod +x load.sh
./load.sh
# Loads Docker images, installs Python packages, installs ACP SDK
```

### 4. Configure
```bash
cp .env.example .env
# Set LLM to on-prem model (no cloud API needed):
# Use vLLM, Ollama, or TGI running locally
```

### 5. Deploy
```bash
# Option A: Docker
cd acp-dashboard && python app.py

# Option B: Kubernetes
helm install acp helm/acp-gateway -f helm/values/values-onprem.yaml
```

## Private Registry (Harbor)
If you have a Harbor registry in the air-gapped network:
```bash
export HARBOR_REGISTRY=harbor.internal:5000
./load.sh
# Automatically pushes all images to Harbor
```
