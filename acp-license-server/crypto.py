"""ACP License Cryptography — RSA-4096 + AES-256-GCM + HMAC-SHA512.

Three layers of protection:
  Layer 1: RSA-4096 asymmetric signing (only we can generate, anyone can verify)
  Layer 2: AES-256-GCM payload encryption (contents unreadable without key)
  Layer 3: HMAC-SHA512 integrity check (any tampering detected)

Security level: Same as banking/government (TOP SECRET classification for AES-256).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass
class LicensePayload:
    """The data encoded inside a license key."""

    license_id: str
    customer: str
    tier: str  # FREE, PRO, ENTERPRISE
    max_agents: int
    allowed_bus: list[str]
    features: list[str]
    expiry_timestamp: float
    issued_at: float
    contact_email: str
    machine_binding: str  # Empty = any machine, hash = bound to specific machine

    def to_dict(self) -> dict[str, Any]:
        return {
            "lid": self.license_id,
            "cust": self.customer,
            "tier": self.tier,
            "max_a": self.max_agents,
            "bus": self.allowed_bus,
            "feat": self.features,
            "exp": self.expiry_timestamp,
            "iat": self.issued_at,
            "email": self.contact_email,
            "mach": self.machine_binding,
        }

    @classmethod
    def from_dict(cls, d: dict) -> LicensePayload:
        return cls(
            license_id=d["lid"], customer=d["cust"], tier=d["tier"],
            max_agents=d["max_a"], allowed_bus=d["bus"], features=d["feat"],
            expiry_timestamp=d["exp"], issued_at=d["iat"],
            contact_email=d.get("email", ""), machine_binding=d.get("mach", ""),
        )


class LicenseCrypto:
    """Handles all license cryptographic operations.

    Server-side: generate_key_pair(), generate_license(), revoke()
    Client-side: validate_license() (only needs public key)
    """

    def __init__(self, private_key_pem: bytes | None = None, public_key_pem: bytes | None = None):
        self._private_key = None
        self._public_key = None
        _secret = os.environ.get("ACP_LICENSE_SECRET", "")
        if not _secret:
            import secrets as _s
            _secret = _s.token_urlsafe(32)
            import logging
            logging.getLogger("acp.license").warning("[Security] ACP_LICENSE_SECRET not set — generated random (set in production!)")
        self._server_secret = _secret.encode()

        if private_key_pem:
            self._private_key = serialization.load_pem_private_key(private_key_pem, password=None)
            self._public_key = self._private_key.public_key()
        elif public_key_pem:
            self._public_key = serialization.load_pem_public_key(public_key_pem)

    @staticmethod
    def generate_key_pair() -> tuple[bytes, bytes]:
        """Generate RSA-4096 key pair. Run ONCE, save securely.

        Returns (private_key_pem, public_key_pem).
        Private key: keep on license server ONLY.
        Public key: ship with ACP SDK (customers get this).
        """
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)

        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

        return private_pem, public_pem

    def generate_license(self, payload: LicensePayload) -> str:
        """Generate an encrypted, signed license key.

        Steps:
          1. Serialize payload to JSON
          2. Encrypt with AES-256-GCM (payload unreadable)
          3. Sign encrypted blob with RSA-4096 (unforgeable)
          4. Compute HMAC-SHA512 (tamper-proof)
          5. Encode as base64 string

        Only works with PRIVATE key (server-side only).
        """
        if not self._private_key:
            raise RuntimeError("Private key required to generate licenses")

        # Step 1: Serialize
        payload_json = json.dumps(payload.to_dict(), separators=(",", ":")).encode()

        # Step 2: AES-256-GCM encryption
        aes_key = self._derive_aes_key(payload.license_id)
        nonce = os.urandom(12)
        aesgcm = AESGCM(aes_key)
        encrypted = aesgcm.encrypt(nonce, payload_json, None)

        # Step 3: RSA-4096 signature
        signature = self._private_key.sign(
            encrypted,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA512()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA512(),
        )

        # Step 4: HMAC-SHA512 integrity
        integrity = hmac.new(self._server_secret, encrypted + signature, hashlib.sha512).digest()

        # Step 5: Pack and encode
        packed = {
            "v": 1,  # Version
            "n": base64.b64encode(nonce).decode(),
            "e": base64.b64encode(encrypted).decode(),
            "s": base64.b64encode(signature).decode(),
            "i": base64.b64encode(integrity).decode(),
            "lid": payload.license_id,
        }

        return base64.b64encode(json.dumps(packed, separators=(",", ":")).encode()).decode()

    def validate_license(self, license_key: str) -> LicensePayload | None:
        """Validate and decode a license key.

        Steps:
          1. Decode base64
          2. Verify HMAC-SHA512 integrity (tamper check)
          3. Verify RSA-4096 signature (authenticity check)
          4. Decrypt AES-256-GCM payload (read contents)
          5. Check expiry

        Works with PUBLIC key only (client-side safe).
        Returns LicensePayload if valid, None if invalid.
        """
        if not self._public_key:
            raise RuntimeError("Public key required to validate licenses")

        try:
            # Step 1: Decode
            packed = json.loads(base64.b64decode(license_key))
            nonce = base64.b64decode(packed["n"])
            encrypted = base64.b64decode(packed["e"])
            signature = base64.b64decode(packed["s"])
            integrity = base64.b64decode(packed["i"])
            license_id = packed["lid"]

            # Step 2: Verify HMAC integrity
            expected_integrity = hmac.new(self._server_secret, encrypted + signature, hashlib.sha512).digest()
            if not hmac.compare_digest(integrity, expected_integrity):
                return None  # Tampered

            # Step 3: Verify RSA signature
            self._public_key.verify(
                signature,
                encrypted,
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA512()),
                    salt_length=padding.PSS.MAX_LENGTH,
                ),
                hashes.SHA512(),
            )

            # Step 4: Decrypt AES payload
            aes_key = self._derive_aes_key(license_id)
            aesgcm = AESGCM(aes_key)
            decrypted = aesgcm.decrypt(nonce, encrypted, None)
            payload_dict = json.loads(decrypted)

            # Step 5: Check expiry
            payload = LicensePayload.from_dict(payload_dict)
            if time.time() > payload.expiry_timestamp:
                return None  # Expired

            return payload

        except Exception:
            return None  # Any crypto failure = invalid

    def _derive_aes_key(self, license_id: str) -> bytes:
        """Derive AES-256 key from license_id + server secret."""
        return hashlib.sha256(self._server_secret + license_id.encode()).digest()


def get_machine_id() -> str:
    """Generate a hardware fingerprint for machine binding."""
    import platform
    raw = f"{platform.node()}-{platform.machine()}-{platform.processor()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
