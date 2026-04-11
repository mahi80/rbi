# Security & Anti-Tampering

How ACP protects against license bypass, code modification, and unauthorized use.

---

## Three Protection Layers

### Layer 1: Compiled Binary (Can't Read Source)

Critical license and governance files are compiled from Python to native binary using Cython:

```
Before: acp/licensing.py     (Python source — readable, editable)
After:  acp/licensing.so      (Compiled binary — unreadable)
```

Customer receives compiled `.so`/`.pyd` files, not Python source. To view the logic, they'd need to reverse-engineer native machine code — extremely difficult.

**Files compiled:**
- `guard.py` → `guard.so` (core governance + license check)
- `licensing.py` → `licensing.so` (license validation)
- `integrity.py` → `integrity.so` (tamper detection)
- `controls/swarm.py` → `swarm.so` (enterprise-only feature)

**Build command:**
```bash
pip install cython
python setup_cython.py build_ext --inplace
```

### Layer 2: Integrity Self-Check (Detects Tampering)

On startup, ACP verifies its own files haven't been modified:

1. **Required files exist** — checks that `guard.py/so`, `licensing.py/so`, `config.py` are present
2. **Modules importable** — verifies ACPGuard, LicenseClient have expected attributes
3. **License code present** — checks that license validation wasn't stripped from ACPGuard

If any check fails:
```
IntegrityError: ACP SDK integrity check failed. 2 file(s) modified or missing.
This installation may have been tampered with.
Contact support@acp-governance.dev
```

### Layer 3: Server-Side Enforcement (Unhackable)

**This is the real protection.** Even if a customer bypasses the SDK license check entirely, the ACP Gateway enforces license rules server-side:

```
Customer's Agent → ACP Gateway (OUR SERVER) → Tool Server
                       │
                       ├── License check (runs on our server)
                       ├── Agent count (tracked server-side)
                       ├── Cost tracking (server-side)
                       ├── Audit logging (server-side)
                       └── Feature gating (server-side)
```

**Why this is unhackable:**
- The gateway runs on our infrastructure, not theirs
- License validation happens on our server — customer can't modify our code
- If they route around the gateway, tools don't work (gateway is the required proxy)
- Every call is logged — we can detect unauthorized usage

## What Each Attack Looks Like

| Attack | Protection | Outcome |
|--------|-----------|---------|
| Remove `licensing.py` | Integrity check detects missing file | SDK refuses to start |
| Patch `is_valid()` to return True | Compiled binary — can't easily modify | Gateway still blocks server-side |
| Block license server calls | 7-day grace + gateway enforcement | After grace: SDK stops + gateway blocks |
| Fork the repo, remove license code | Integrity check fails | SDK refuses to start |
| Decompile the .so binary | Extremely difficult (native code) | Legal action via EULA |
| Route tools directly (bypass gateway) | Tools require gateway routing | Tools don't work without gateway |

## Encryption

License keys are protected by three cryptographic layers:

| Layer | Algorithm | Classification |
|-------|-----------|---------------|
| RSA-4096 | Asymmetric signing | Same as banking/government |
| AES-256-GCM | Payload encryption | TOP SECRET (NSA classification) |
| HMAC-SHA512 | Integrity check | Tamper-proof |

Customer has the public key (can only verify). Private key stays on our license server. Customer cannot generate, modify, or forge license keys.

## Legal Protection (EULA)

Technical protection is supplemented by legal agreements:

- **EULA**: Prohibits reverse engineering, decompilation, and license circumvention
- **Enterprise contract**: Includes audit rights — we can verify compliance
- **Audit trail**: Every license validation and heartbeat is logged server-side
- **Detection**: Anomalies (many agents, no heartbeat) trigger investigation
