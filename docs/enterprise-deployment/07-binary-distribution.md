# Binary Distribution Guide

How to build, package, and deliver compiled ACP binaries to enterprise customers.

---

## Why Binary?

| Source (`.py`) | Compiled Binary (`.so`/`.pyd`) |
|:---|:---|
| Customer can read all code | Code is native machine code — unreadable |
| Customer can modify license checks | License checks embedded in binary — can't patch |
| Customer can strip governance | Integrity checks detect any tampering |
| Easy to copy and redistribute | Machine-bound license prevents redistribution |

---

## Step 1: Build the Binary

On YOUR build machine (not the customer's):

```bash
cd acp-platform/acp-sdk

# Install build tools
pip install cython setuptools wheel

# Compile critical files to native binary
python setup_cython.py build_ext --inplace

# Result:
#   acp/guard.cpython-312-x86_64-linux-gnu.so        (was guard.py)
#   acp/licensing.cpython-312-x86_64-linux-gnu.so     (was licensing.py)
#   acp/integrity.cpython-312-x86_64-linux-gnu.so     (was integrity.py)
#   acp/controls/swarm.cpython-312-x86_64-linux-gnu.so (was swarm.py)
```

### Build for Multiple Platforms

```bash
# Linux x86_64 (most common for servers)
docker run -v $(pwd):/app python:3.12 bash -c "
  cd /app && pip install cython setuptools &&
  python setup_cython.py build_ext --inplace"

# Windows
# Build on a Windows machine:
python setup_cython.py build_ext --inplace
# Produces: acp/guard.cpython-312-win_amd64.pyd

# macOS
# Build on macOS:
python setup_cython.py build_ext --inplace
# Produces: acp/guard.cpython-312-darwin.so
```

## Step 2: Package for Distribution

```bash
# Create the distribution package
cd acp-platform

# Remove source files for compiled modules (keep .so/.pyd only)
mkdir -p dist/acp-sdk-binary

# Copy everything
cp -r acp-sdk/acp dist/acp-sdk-binary/
cp acp-sdk/pyproject.toml dist/acp-sdk-binary/
cp acp-sdk/README.md dist/acp-sdk-binary/

# Remove source of compiled files (customer only gets binary)
rm dist/acp-sdk-binary/acp/guard.py
rm dist/acp-sdk-binary/acp/licensing.py
rm dist/acp-sdk-binary/acp/integrity.py
rm dist/acp-sdk-binary/acp/controls/swarm.py

# Verify: compiled binaries remain
ls dist/acp-sdk-binary/acp/*.so
# guard.cpython-312-x86_64-linux-gnu.so
# licensing.cpython-312-x86_64-linux-gnu.so
# integrity.cpython-312-x86_64-linux-gnu.so

# Package with license key embedded
# Include customer's license key in a config file
cat > dist/acp-sdk-binary/acp/license.conf << EOF
LICENSE_KEY=ACP-PRO-CUST-xxxxx
LICENSE_SERVER=https://license.acpgovernance.com
EOF

# Create tarball
cd dist
tar czf acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz acp-sdk-binary/
sha256sum acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz > acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz.sha256

echo "Package ready: acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz"
echo "SHA-256: $(cat acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz.sha256)"
```

## Step 3: Deliver to Customer

### Option A: S3 Pre-Signed URL (Recommended)

Upload to S3 with encryption, generate a time-limited download URL.

```bash
# Upload to S3 (encrypted at rest)
aws s3 cp dist/acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz \
  s3://acp-releases/customers/CUSTOMER_NAME/ \
  --sse AES256

# Generate pre-signed URL (expires in 24 hours)
DOWNLOAD_URL=$(aws s3 presign \
  s3://acp-releases/customers/CUSTOMER_NAME/acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz \
  --expires-in 86400)

echo "Send this link to the customer (valid for 24 hours):"
echo "$DOWNLOAD_URL"
```

**Send to customer via email:**
```
Subject: ACP SDK Binary — Download Link

Hi [Customer Name],

Your ACP SDK is ready for download:

Download: [pre-signed URL]
SHA-256: [checksum]
License Key: ACP-PRO-CUST-xxxxx

This link expires in 24 hours. After downloading:
  tar xzf acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz
  cd acp-sdk-binary
  pip install -e .

See the enclosed installation guide for next steps.
```

**Security features:**
- S3 server-side encryption (AES-256)
- Pre-signed URL expires after 24 hours
- URL is unique per customer — can't be shared
- Customer-specific license key embedded
- SHA-256 checksum for integrity verification

### Option B: SFTP

```bash
# Upload to your SFTP server
sftp customer@sftp.acp-governance.dev << EOF
put dist/acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz
put dist/acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz.sha256
EOF

# Or push to customer's SFTP
sftp -i customer_key.pem deploy@customer-sftp.example.com << EOF
cd /incoming
put acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz
put acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz.sha256
EOF
```

### Option C: Azure Blob Storage (Pre-Signed SAS URL)

```bash
# Upload to Azure Blob
az storage blob upload \
  --account-name acpreleases \
  --container-name customers \
  --file dist/acp-sdk-v1.0.0-linux-x86_64-CUSTOMER_NAME.tar.gz \
  --name CUSTOMER_NAME/acp-sdk-v1.0.0.tar.gz

# Generate SAS token (expires in 24 hours)
END=$(date -u -d "24 hours" '+%Y-%m-%dT%H:%MZ')
SAS=$(az storage blob generate-sas \
  --account-name acpreleases \
  --container-name customers \
  --name CUSTOMER_NAME/acp-sdk-v1.0.0.tar.gz \
  --permissions r \
  --expiry $END \
  --output tsv)

echo "Download URL: https://acpreleases.blob.core.windows.net/customers/CUSTOMER_NAME/acp-sdk-v1.0.0.tar.gz?$SAS"
```

### Option D: Docker Image (Container Registry)

```bash
# Build Docker image with compiled SDK
docker build -t acp-sdk:v1.0.0 -f Dockerfile.binary .

# Push to your private registry
docker tag acp-sdk:v1.0.0 acpregistry.azurecr.io/acp-sdk:v1.0.0
docker push acpregistry.azurecr.io/acp-sdk:v1.0.0

# Share with customer via ACR token
az acr token create --name customer-token --registry acpregistry \
  --scope-map _repositories_pull --output tsv --query credentials.passwords[0].value
```

### Option E: Air-Gapped (USB/Physical Media)

```bash
# Package everything for offline transfer
cd infra/air-gapped
./package.sh    # Creates acp-airgap-bundle.tar.gz

# Copy to USB drive
cp acp-airgap-bundle.tar.gz /mnt/usb/

# Customer loads on their air-gapped network
./load.sh       # Installs from USB
```

---

## Step 4: Customer Installs

What the customer does after receiving the binary:

```bash
# 1. Download (from S3 pre-signed URL)
wget "https://s3.amazonaws.com/acp-releases/customers/..." -O acp-sdk.tar.gz

# 2. Verify checksum
sha256sum -c acp-sdk.tar.gz.sha256

# 3. Extract
tar xzf acp-sdk.tar.gz
cd acp-sdk-binary

# 4. Install
pip install -e .

# 5. Set license key (from license.conf or manually)
export ACP_LICENSE_KEY="ACP-PRO-CUST-xxxxx"

# 6. Test
python -c "
from acp import ACPConfig, ACPGuard
guard = ACPGuard(ACPConfig(agent_name='test'))
guard.pre_tool_call('test_tool', args={})
guard.post_tool_call('test_tool', success=True)
print('ACP installed and working')
print(f'Integrity: {guard.state.status}')
"
```

---

## Step 5: Verify Customer's Installation

From the admin dashboard (https://admin.acpgovernance.com):

1. Customer's agent sends heartbeat to license server
2. You see them appear in the customer list
3. Agent count, cost, and last heartbeat visible
4. If they tamper: integrity check fails, heartbeat stops, you see "degraded"

---

## Delivery Checklist

For each customer delivery:

- [ ] Binary compiled for customer's platform (Linux/Windows/macOS)
- [ ] Source files removed (only `.so`/`.pyd` remain for critical files)
- [ ] Customer-specific license key generated
- [ ] License key embedded in `license.conf`
- [ ] SHA-256 checksum generated
- [ ] Upload to S3/Azure Blob with encryption
- [ ] Pre-signed URL generated (24hr expiry)
- [ ] Download link sent to customer via secure email
- [ ] Installation guide included
- [ ] Customer confirmed installation via heartbeat

---

## S3 Bucket Setup (One-Time)

```bash
# Create S3 bucket for releases
aws s3 mb s3://acp-releases --region us-east-1

# Enable encryption
aws s3api put-bucket-encryption --bucket acp-releases \
  --server-side-encryption-configuration '{
    "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
  }'

# Block public access
aws s3api put-public-access-block --bucket acp-releases \
  --public-access-block-configuration '{
    "BlockPublicAcls": true,
    "IgnorePublicAcls": true,
    "BlockPublicPolicy": true,
    "RestrictPublicBuckets": true
  }'

# Enable versioning (track all uploads)
aws s3api put-bucket-versioning --bucket acp-releases \
  --versioning-configuration Status=Enabled
```

---

## Security Summary

| Layer | Protection |
|-------|-----------|
| Binary compilation | Customer can't read source code |
| Integrity check | Detects any file modification |
| License in binary | Can't strip license check from compiled code |
| S3 encryption | Package encrypted at rest (AES-256) |
| Pre-signed URL | Download link expires in 24 hours |
| SHA-256 checksum | Customer verifies package wasn't tampered in transit |
| Machine binding | License bound to specific hardware (optional) |
| Server-side enforcement | Gateway validates license even if SDK bypassed |
