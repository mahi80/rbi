# License-server public key

This directory bundles the license-server's RSA-4096 public key for
SDK-side verification of `/api/v1/licenses/validate` responses
(B6/B7 hardening). When a key file `license_pubkey.pem` is present here,
the SDK verifies every license response signature; this prevents an
attacker who's MITM'd the customer's network — or who's pointed
`ACP_LICENSE_SERVER` at a hostile URL — from forging an ENTERPRISE-tier
response.

## How operators install the key

Three options, evaluated in order at import time:

1. **`ACP_LICENSE_PUBKEY` env var** — base64-encoded PEM. Convenient for
   container deploys where you can't easily mount a file.
   ```bash
   export ACP_LICENSE_PUBKEY=$(base64 -w0 < license_pubkey.pem)
   ```

2. **`ACP_LICENSE_PUBKEY_PATH` env var** — absolute path to a PEM file.
   ```bash
   export ACP_LICENSE_PUBKEY_PATH=/etc/acp/license_pubkey.pem
   ```

3. **`acp/keys/license_pubkey.pem`** — drop the file here BEFORE building
   the wheel; bundled into the package via
   `[tool.hatch.build.targets.wheel.force-include]` in `pyproject.toml`.

## Strict mode

Set `ACP_LICENSE_REQUIRE_SIGNATURE=1` to refuse any unsigned or
unverifiable license response. Default is lenient (`0`) so the SDK keeps
working against legacy license servers that don't sign yet.

## Where to fetch the prod key

```bash
curl https://license.acpgovernance.com/api/v1/public-key \
  | jq -r .public_key > license_pubkey.pem
```

Verify the fingerprint matches what the license server logs at startup.
