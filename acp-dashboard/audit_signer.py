"""Dedicated RSA-PSS signer for audit_log checkpoint signatures.

Mirrors ``report_signer.py`` but with a separate key path. Decoupling
audit-signing from license-key signing means rotating the license key
(which happens when commercial tier changes) does NOT break the audit
chain's continuity, AND a compromised license-signing key does not let
an attacker forge audit checkpoints (and vice versa).

Key load order:
1. ``ACP_AUDIT_PRIVATE_KEY_PATH`` env var (operator-supplied path)
2. ``/app/acp-license-server/keys/audit_private.pem`` (canonical default
   for prod deploys)
3. **Fallback**: ``/app/acp-license-server/keys/private.pem`` (the
   license-server key — used when the operator hasn't yet generated a
   dedicated audit key. Audit chain still works; the dedicated-key
   migration is a separate operational step that doesn't block initial
   rollout.)

To generate a dedicated audit key:
    openssl genrsa -out /app/acp-license-server/keys/audit_private.pem 4096
    openssl rsa -in audit_private.pem -pubout -out audit_public.pem

After the file exists the next dashboard restart picks it up
automatically. No code change required. Until then, falls back to the
license key with an INFO log so operators can see the chosen mode.

This module exists alongside ``report_signer.py`` rather than replacing
it: report-signing is a different threat model (PDF integrity for one
report) than audit-chain signing (continuity for the entire chain),
and tying their key lifecycles together has caused production incidents
in other shops.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os

logger = logging.getLogger("acp.audit_signer")


_DEDICATED_PATH = os.environ.get(
    "ACP_AUDIT_PRIVATE_KEY_PATH",
    "/app/acp-license-server/keys/audit_private.pem",
)
_FALLBACK_PATH = "/app/acp-license-server/keys/private.pem"

_private_key = None
_public_key = None
_sig_available = False
_using_fallback = False

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    if os.path.exists(_DEDICATED_PATH):
        with open(_DEDICATED_PATH, "rb") as f:
            _private_key = serialization.load_pem_private_key(f.read(), password=None)
            _public_key = _private_key.public_key()
        _sig_available = True
        logger.info("[audit_signer] using dedicated audit key from %s", _DEDICATED_PATH)
    elif os.path.exists(_FALLBACK_PATH):
        with open(_FALLBACK_PATH, "rb") as f:
            _private_key = serialization.load_pem_private_key(f.read(), password=None)
            _public_key = _private_key.public_key()
        _sig_available = True
        _using_fallback = True
        logger.info(
            "[audit_signer] no dedicated audit key — falling back to "
            "license key %s. Generate %s to decouple key lifecycles.",
            _FALLBACK_PATH, _DEDICATED_PATH,
        )
    else:
        logger.warning(
            "[audit_signer] no RSA key found — audit checkpoints will be "
            "anchored without signature. Chain integrity (hash chain) "
            "still works; only cryptographic attribution is degraded."
        )
except Exception as e:  # noqa: BLE001
    logger.warning("[audit_signer] init failed: %s; signing disabled", e)


def sign_bytes(data: bytes) -> dict:
    """Sign ``data`` with RSA-PSS-SHA512. Same shape as ``report_signer.sign_bytes``.

    Returns:
        {"sha256": hex, "signature_b64": str|"", "key_fingerprint": str|"",
         "algorithm": "RSA-PSS-SHA512", "signed": bool, "key_source":
         "dedicated"|"license-fallback"|"unsigned"}
    """
    sha = hashlib.sha256(data).hexdigest()
    if not _sig_available or _private_key is None:
        return {
            "sha256": sha, "signature_b64": "", "key_fingerprint": "",
            "algorithm": "RSA-PSS-SHA512", "signed": False,
            "key_source": "unsigned",
        }
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        signature = _private_key.sign(
            data,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA512()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA512(),
        )
        return {
            "sha256": sha,
            "signature_b64": base64.b64encode(signature).decode("ascii"),
            "key_fingerprint": _public_key_fingerprint(),
            "algorithm": "RSA-PSS-SHA512",
            "signed": True,
            "key_source": "license-fallback" if _using_fallback else "dedicated",
        }
    except Exception as e:  # noqa: BLE001
        logger.warning("[audit_signer] sign_bytes failed: %s", e)
        return {
            "sha256": sha, "signature_b64": "", "key_fingerprint": "",
            "algorithm": "RSA-PSS-SHA512", "signed": False,
            "key_source": "error",
        }


def verify_signature(data: bytes, signature_b64: str) -> bool:
    """Verify a signature with the loaded public key."""
    if not _public_key or not signature_b64:
        return False
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        sig = base64.b64decode(signature_b64)
        _public_key.verify(
            sig, data,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA512()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA512(),
        )
        return True
    except Exception as e:  # noqa: BLE001
        logger.debug("[audit_signer] verify failed: %s", e)
        return False


def _public_key_fingerprint() -> str:
    if _public_key is None:
        return ""
    try:
        from cryptography.hazmat.primitives import serialization
        pem = _public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return hashlib.sha256(pem).hexdigest()[:16]
    except Exception:
        return ""


def is_signing_available() -> bool:
    return _sig_available


def is_using_fallback() -> bool:
    """True when audit-signing is using the license key (no dedicated key
    yet generated). Operators monitor this to know when to do the
    dedicated-key migration."""
    return _using_fallback
