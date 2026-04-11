# MUST DO — Before Client Delivery

## 1. BUILD BINARY-HARDENED SDK WHEEL

**Status: NOT DONE**
**Priority: CRITICAL**
**Why: Client must NOT receive source code for guard, licensing, integrity, swarm**

```bash
# Build the binary-hardened wheel (compiles to .so/.pyd)
bash deploy/sdk/build-binary.sh

# Output: dist/acp_sdk-0.1.0-py3-none-any.whl (with compiled binaries)
```

**What gets compiled to native binary (unreadable):**
- `acp/guard.py` → `.so` (24 control pipeline — cannot be bypassed)
- `acp/licensing.py` → `.so` (license validation — cannot be patched)
- `acp/integrity.py` → `.so` (tamper detection)
- `acp/controls/swarm.py` → `.so` (multi-agent budget controls)

**After build:** Remove `.py` source files from the wheel. Client gets only `.so` binaries.

**Test:** Install the binary wheel in a fresh venv, run `govern()`, confirm all 24 controls work.

---

## 2. REMOVE SOURCE CODE FROM CLIENT REPO

Before sharing `mahi80/rbi` with client, create a client-specific repo WITHOUT:
- [ ] `acp-license-server/` (license generation — stays internal)
- [ ] `.py` source for guard, licensing, integrity, swarm (replaced by binary `.so/.pyd`)
- [ ] Any internal credentials, API keys, or deployment secrets
- [ ] `CLAUDE.md` (internal context)
- [ ] This file (`MUST_DO_BEFORE_CLIENT_DELIVERY.md`)

---

## 3. TEST BINARY WHEEL END-TO-END

- [ ] Install binary wheel: `pip install dist/acp_sdk-*.whl`
- [ ] Run `govern()` — all 24 controls active
- [ ] Run scanner: `acp-scan` detects framework
- [ ] Run apply: `acp-apply` inserts governance
- [ ] License validation works with binary licensing module
- [ ] SQL injection blocked
- [ ] Content scanner works
- [ ] 85 tests pass with binary wheel

---

## 4. PYTHON VERSION + VIRTUAL ENVIRONMENT

**Status: DOCUMENT FOR CLIENT**
**Priority: HIGH**

**Supported Python versions:**
- Python 3.10 (minimum)
- Python 3.11 (recommended for production)
- Python 3.12 (recommended — used in Docker images)
- Python 3.13+ (compatible but not tested in production)

**Virtual environment setup (include in client onboarding):**
```bash
# Create venv
python3.12 -m venv .venv
source .venv/bin/activate    # Linux/Mac
.venv\Scripts\activate       # Windows

# Install SDK
pip install acp_sdk-0.1.0-py3-none-any.whl

# Verify
python -c "from acp import govern; print('ACP SDK ready')"
```

**Docker base image:** `python:3.12-slim` (all Dockerfiles use this)

**Client checklist:**
- [ ] Confirm client's Python version is 3.10+
- [ ] Confirm client uses venv or conda (not system Python)
- [ ] Binary wheel (.so) is built for client's Python version (e.g., cpython-312)
- [ ] If client uses Python 3.10 or 3.11, rebuild binary wheel targeting that version

---

## 5. VERIFY LICENSE ANTI-TAMPERING

- [ ] Binary licensing module rejects expired keys
- [ ] Binary licensing module rejects wrong org fingerprint
- [ ] Cannot monkey-patch `is_valid()` to return True
- [ ] Daily phone-home works from binary module
