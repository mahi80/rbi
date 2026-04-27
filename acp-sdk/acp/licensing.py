"""ACP License Client — Validates license with SaaS server.

Called on ACPGuard initialization. Caches validation for 24 hours.
3-day offline grace period if server unreachable.
Daily phone-home revalidation with org fingerprint binding.

Usage:
    from acp.licensing import LicenseClient

    client = LicenseClient(
        license_key="ACP-PRO-HIND-...",
        server_url="https://license.acpgovernance.com",
    )

    if client.is_valid():
        print(f"Tier: {client.tier}, Agents: {client.max_agents}")
        if client.can_add_agent(current_count=42):
            # OK to register
        if client.has_feature("evolution"):
            # Evolution enabled
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import platform
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from pathlib import Path
from typing import Any

logger = logging.getLogger("acp.licensing")

CACHE_FILE = os.path.join(os.path.expanduser("~"), ".acp", "license_cache.json")
CACHE_TTL = 86400  # 24 hours
GRACE_PERIOD = 3 * 86400  # 3 days (reduced from 7 for tighter security)
DAILY_CHECK_INTERVAL = 86400  # 24 hours


@dataclass
class LicenseInfo:
    """Cached license information."""

    valid: bool = False
    license_id: str = ""
    customer: str = ""
    tier: str = "FREE"
    max_agents: int = 5
    allowed_bus: list[str] = field(default_factory=lambda: ["default"])
    features: list[str] = field(default_factory=list)
    controls_enabled: int = 10
    expiry: str = ""
    days_remaining: int = 0
    cached_at: float = 0.0
    error: str = ""


class LicenseClient:
    """Validates ACP license with SaaS server.

    Features:
    - Org fingerprint binding: license locked to first org that validates
    - Daily phone-home: revalidates every 24h in background thread
    - 3-day offline grace: cache allows short outages
    """

    def __init__(
        self,
        license_key: str = "",
        server_url: str = "",
    ):
        self.license_key = license_key or os.environ.get("ACP_LICENSE_KEY", "")
        self.server_url = (server_url or os.environ.get("ACP_LICENSE_SERVER", "https://license.acpgovernance.com")).rstrip("/")
        # B7 fix (2026-04-27): refuse non-https license-server URLs unless they
        # point at localhost. Without this, ACP_LICENSE_SERVER=http://evil.example.com
        # lets a network-positioned attacker spoof an ENTERPRISE license response,
        # bypassing the entire commercial cap. Localhost http is permitted for
        # the docker-entrypoint default (the in-container license server).
        # TODO(security): the license-server response itself is not yet
        #   signature-verified. RSA-4096 keypair already exists for license
        #   generation; need to (1) sign each /api/v1/licenses/validate response
        #   on the server, (2) ship the public key in the wheel, (3) verify
        #   in _validate() before trusting tier/max_agents/features.
        if self.server_url and not self.server_url.startswith("https://"):
            from urllib.parse import urlparse
            host = urlparse(self.server_url).hostname or ""
            if host not in ("localhost", "127.0.0.1", "::1"):
                raise ValueError(
                    f"ACP_LICENSE_SERVER must use https:// (got {self.server_url!r}). "
                    f"A non-https license server lets a network attacker spoof "
                    f"license responses and grant ENTERPRISE features. To use a "
                    f"local server for testing, point at http://localhost:<port>."
                )
        self._info: LicenseInfo | None = None
        self._machine_id = self._get_machine_id()
        self._org_fingerprint = self._get_org_fingerprint()
        self._daily_check_running = False
        self._daily_check_stop = threading.Event()

        # If dashboard URL is set, the dashboard handles license validation centrally.
        # SDK skips direct license server calls — dashboard does daily check.
        self._dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")

        if self.license_key:
            if self._dashboard_url:
                # Dashboard mode: trust dashboard for license enforcement
                self._info = LicenseInfo(valid=True, tier="DASHBOARD_MANAGED", max_agents=999999,
                                         controls_enabled=35, features=["all_controls", "red_team",
                                         "evolution", "mcp_gateway", "dashboard_full"])
                logger.info("[License] Dashboard mode — license validated centrally by %s", self._dashboard_url)
            else:
                # Standalone mode: validate directly with license server
                self._validate()
                if self._info and self._info.valid:
                    self._start_daily_check()
        elif self._dashboard_url:
            # Embedded PRO: no license key but dashboard is running → PRO tier (50 agents, 32 active controls)
            self._info = LicenseInfo(valid=True, tier="PRO", max_agents=50, controls_enabled=35,
                                     features=["all_controls", "red_team", "evolution",
                                               "mcp_gateway", "dashboard_full"],
                                     days_remaining=9999)
            logger.info("[License] Embedded PRO — 50 agents, 32 active controls, no license server required")
        else:
            # No license, no dashboard = FREE tier
            self._info = LicenseInfo(valid=True, tier="FREE", max_agents=5, controls_enabled=10,
                                     features=["basic_controls"])
            logger.info("[License] No license key — running as FREE tier (5 agents, 10 controls)")

    def _validate(self) -> None:
        """Validate with server, fall back to cache, then grace period.

        B6/B7 full fix (2026-04-27): when the server response carries a
        ``signature``, verify it against the pinned public key. If the
        SDK has a public key loaded (see ``_load_license_pubkey()``) and
        verification fails OR the signature is missing while
        ``ACP_LICENSE_REQUIRE_SIGNATURE=1``, we refuse to trust the
        response — closes the ``ACP_LICENSE_SERVER=http://evil`` attack
        where a hostile server would otherwise return ENTERPRISE-tier
        with no integrity check.
        """

        # Try server
        try:
            import httpx
            resp = httpx.post(
                f"{self.server_url}/api/v1/licenses/validate",
                json={
                    "license_key": self.license_key,
                    "machine_id": self._machine_id,
                    "org_fingerprint": self._org_fingerprint,
                },
                timeout=10,
            )
            data = resp.json()

            # Verify the response signature before trusting any field.
            sig_check = _verify_validate_response(data)
            if not sig_check["accepted"]:
                self._info = LicenseInfo(
                    valid=False,
                    error=f"License-server response rejected: {sig_check['reason']}",
                )
                logger.error(
                    "[License] response signature check failed (%s) — refusing to trust "
                    "tier/max_agents/features. If you intentionally point at a server "
                    "that doesn't sign responses (legacy server, dev), set "
                    "ACP_LICENSE_REQUIRE_SIGNATURE=0 to accept unsigned responses.",
                    sig_check["reason"],
                )
                return

            if data.get("valid"):
                self._info = LicenseInfo(
                    valid=True,
                    license_id=data.get("license_id", ""),
                    customer=data.get("customer", ""),
                    tier=data.get("tier", "FREE"),
                    max_agents=data.get("max_agents", 5),
                    allowed_bus=data.get("allowed_bus", ["default"]),
                    features=data.get("features", []),
                    controls_enabled=data.get("controls_enabled", 10),
                    expiry=data.get("expiry", ""),
                    days_remaining=data.get("days_remaining", 0),
                    cached_at=time.time(),
                )
                self._save_cache()
                logger.info(f"[License] Valid: {self._info.tier} | {self._info.max_agents} agents | "
                           f"{self._info.days_remaining} days remaining "
                           f"(signature: {sig_check['mode']})")
                return
            else:
                self._info = LicenseInfo(valid=False, error=data.get("error", "Invalid"))
                logger.warning(f"[License] Invalid: {self._info.error}")
                return

        except Exception as e:
            logger.warning(f"[License] Server unreachable: {e}")

        # Fall back to cache
        cached = self._load_cache()
        if cached and cached.valid:
            age = time.time() - cached.cached_at
            if age < GRACE_PERIOD:
                self._info = cached
                logger.info(f"[License] Using cached license (offline grace: {int((GRACE_PERIOD - age) / 86400)} days left)")
                return

        # No cache or expired grace
        self._info = LicenseInfo(valid=False, error="License server unreachable and no valid cache")
        logger.error("[License] No valid license — server unreachable, cache expired")

    def is_valid(self) -> bool:
        return self._info.valid if self._info else False

    @property
    def tier(self) -> str:
        return self._info.tier if self._info else "FREE"

    @property
    def max_agents(self) -> int:
        return self._info.max_agents if self._info else 5

    @property
    def features(self) -> list[str]:
        return self._info.features if self._info else []

    @property
    def controls_enabled(self) -> int:
        return self._info.controls_enabled if self._info else 10

    @property
    def allowed_bus(self) -> list[str]:
        return self._info.allowed_bus if self._info else ["default"]

    def can_add_agent(self, current_count: int) -> bool:
        if not self.is_valid():
            return False
        return current_count < self.max_agents

    def has_feature(self, feature: str) -> bool:
        return feature in self.features or "all_controls" in self.features

    def check_bu(self, bu: str) -> bool:
        if not self.is_valid():
            return False
        if self.max_agents >= 999999:  # Enterprise = unlimited
            return True
        return bu in self.allowed_bus

    def get_info(self) -> dict[str, Any]:
        if not self._info:
            return {"valid": False}
        return {
            "valid": self._info.valid,
            "tier": self._info.tier,
            "max_agents": self._info.max_agents,
            "features": self._info.features,
            "controls": self._info.controls_enabled,
            "expiry": self._info.expiry,
            "days_remaining": self._info.days_remaining,
        }

    def send_heartbeat(self, agent_count: int, total_cost: float = 0.0) -> dict:
        """Send daily usage heartbeat to license server."""
        try:
            import httpx
            resp = httpx.post(
                f"{self.server_url}/api/v1/licenses/heartbeat",
                json={
                    "license_key": self.license_key,
                    "agent_count": agent_count,
                    "total_cost_usd": total_cost,
                    "machine_id": self._machine_id,
                    "org_fingerprint": self._org_fingerprint,
                },
                timeout=10,
            )
            return resp.json()
        except Exception as e:
            return {"error": str(e)}

    def _save_cache(self) -> None:
        try:
            os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
            with open(CACHE_FILE, "w") as f:
                json.dump({
                    "valid": self._info.valid,
                    "license_id": self._info.license_id,
                    "customer": self._info.customer,
                    "tier": self._info.tier,
                    "max_agents": self._info.max_agents,
                    "allowed_bus": self._info.allowed_bus,
                    "features": self._info.features,
                    "controls_enabled": self._info.controls_enabled,
                    "expiry": self._info.expiry,
                    "days_remaining": self._info.days_remaining,
                    "cached_at": self._info.cached_at,
                }, f)
        except Exception as e:
            logger.warning(f"[ACP-502] Failed to save license cache: {e}")

    def _load_cache(self) -> LicenseInfo | None:
        try:
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE) as f:
                    data = json.load(f)
                return LicenseInfo(**data)
        except Exception as e:
            logger.warning(f"[ACP-502] Failed to load license cache: {e}")
        return None

    # ── Daily Phone-Home ──────────────────────────────────

    def _start_daily_check(self) -> None:
        """Background thread: revalidate license every 24h."""
        if self._daily_check_running:
            return
        self._daily_check_running = True

        def _check_loop():
            while not self._daily_check_stop.wait(DAILY_CHECK_INTERVAL):
                logger.info("[License] Daily revalidation check...")
                self._validate()
                if not self._info or not self._info.valid:
                    logger.warning(
                        "[License] Daily check FAILED — degrading to FREE tier "
                        "(5 agents, 10 controls). Reason: %s",
                        self._info.error if self._info else "no info",
                    )

        t = threading.Thread(target=_check_loop, daemon=True, name="acp-license-daily")
        t.start()
        logger.info("[License] Daily revalidation thread started (every 24h)")

    def stop(self) -> None:
        """Stop the daily check thread."""
        self._daily_check_stop.set()

    # ── Fingerprinting ─────────────────────────────────────

    @staticmethod
    def _get_machine_id() -> str:
        raw = f"{platform.node()}-{platform.machine()}-{platform.processor()}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    @staticmethod
    def _get_org_fingerprint() -> str:
        """Generate unique org fingerprint from multiple environment signals.

        Combines hostname, architecture, OS, primary MAC address, and IP prefix
        to create a fingerprint that is:
        - Unique per deployment environment (different VMs = different fingerprint)
        - Stable across restarts (same machine = same fingerprint)
        - Not trivially spoofable (requires matching all signals)
        """
        mac = _get_primary_mac()
        ip_prefix = _get_ip_prefix()
        signals = [
            platform.node(),       # hostname
            platform.machine(),    # architecture (x86_64, aarch64, etc.)
            platform.system(),     # OS (Linux, Windows, Darwin)
            mac,                   # primary network interface MAC
            ip_prefix,             # first 3 octets of IP (e.g., "10.0.1")
        ]
        raw = "|".join(signals)
        return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _get_primary_mac() -> str:
    """Get primary network interface MAC address."""
    try:
        mac_int = uuid.getnode()
        # uuid.getnode() returns a random if no MAC found — check bit 0
        if mac_int & 0x010000000000:
            return "no-mac"
        return ":".join(f"{(mac_int >> (8 * i)) & 0xff:02x}" for i in reversed(range(6)))
    except Exception:
        return "no-mac"


def _get_ip_prefix() -> str:
    """Get first 3 octets of primary IP address (e.g., '10.0.1')."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 53))
        ip = s.getsockname()[0]
        s.close()
        parts = ip.split(".")
        return ".".join(parts[:3]) if len(parts) == 4 else "0.0.0"
    except Exception:
        return "0.0.0"


# ── B6/B7 full fix: license-server response signature verification ────


def _load_license_pubkey():
    """Try three sources for the license-server public key.

    Order:
        1. ``ACP_LICENSE_PUBKEY`` env var — base64-encoded PEM
        2. ``ACP_LICENSE_PUBKEY_PATH`` env var — path to PEM file
        3. ``acp/keys/license_pubkey.pem`` bundled with the wheel

    Returns the cryptography PublicKey object on success, ``None`` on
    failure (signature verification then degrades to "no key" mode).
    Customers who haven't yet plumbed a public key still get a working
    SDK as long as ``ACP_LICENSE_REQUIRE_SIGNATURE=0`` (the default).
    """
    try:
        from cryptography.hazmat.primitives import serialization
    except ImportError:
        return None

    pem_b64 = os.environ.get("ACP_LICENSE_PUBKEY", "")
    if pem_b64:
        try:
            pem = base64.b64decode(pem_b64)
            return serialization.load_pem_public_key(pem)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[License] ACP_LICENSE_PUBKEY decode failed: {e}")

    pem_path = os.environ.get("ACP_LICENSE_PUBKEY_PATH", "")
    if pem_path and os.path.exists(pem_path):
        try:
            with open(pem_path, "rb") as f:
                return serialization.load_pem_public_key(f.read())
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[License] {pem_path} load failed: {e}")

    bundled = Path(__file__).parent / "keys" / "license_pubkey.pem"
    if bundled.exists():
        try:
            with open(bundled, "rb") as f:
                return serialization.load_pem_public_key(f.read())
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[License] bundled pubkey load failed: {e}")

    return None


_LICENSE_PUBKEY = _load_license_pubkey()
_REQUIRE_SIGNATURE = os.environ.get("ACP_LICENSE_REQUIRE_SIGNATURE", "0").strip() in {
    "1", "true", "yes", "on",
}
if _LICENSE_PUBKEY is None:
    if _REQUIRE_SIGNATURE:
        logger.error(
            "[License] ACP_LICENSE_REQUIRE_SIGNATURE=1 but no public key loaded. "
            "Provide via ACP_LICENSE_PUBKEY (base64 PEM) / ACP_LICENSE_PUBKEY_PATH "
            "(path to PEM) / bundled acp/keys/license_pubkey.pem. License "
            "validation will refuse all responses."
        )
    else:
        logger.info(
            "[License] No public key configured — license-server response "
            "signature verification is DISABLED. To enable strict mode, "
            "set ACP_LICENSE_REQUIRE_SIGNATURE=1 and provide a public key."
        )


def _verify_validate_response(data: dict) -> dict:
    """Verify the signature on a /api/v1/licenses/validate response.

    Returns a dict ``{accepted: bool, mode: str, reason: str}``:
        accepted=True  → trust the response
        accepted=False → caller must reject
        mode is one of:
            "verified"        — signature present and matches pinned key
            "unverified-grace" — signature missing, REQUIRE_SIGNATURE off
            "unverified-fail"  — signature missing, REQUIRE_SIGNATURE on
            "verify-failed"    — signature present but verify failed
            "no-pubkey"        — verify can't be performed (degrade gracefully
                                  unless REQUIRE_SIGNATURE)
    """
    sig_b64 = (data.get("signature") or "").strip()

    if not sig_b64:
        if _REQUIRE_SIGNATURE:
            return {"accepted": False, "mode": "unverified-fail",
                    "reason": "no signature on response"}
        return {"accepted": True, "mode": "unverified-grace", "reason": "ok (lenient)"}

    if _LICENSE_PUBKEY is None:
        if _REQUIRE_SIGNATURE:
            return {"accepted": False, "mode": "no-pubkey",
                    "reason": "no public key loaded for verify"}
        return {"accepted": True, "mode": "no-pubkey",
                "reason": "ok (no pubkey, lenient)"}

    # Reconstruct the canonical payload the server signed: same dict
    # MINUS the signature triplet, with sort_keys=True separators=(,, :).
    to_verify = {k: v for k, v in data.items()
                 if k not in ("signature", "signature_alg", "signature_key_fp")}
    canonical = json.dumps(to_verify, sort_keys=True, separators=(",", ":"), default=str)
    payload = canonical.encode("utf-8")

    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        sig = base64.b64decode(sig_b64)
        _LICENSE_PUBKEY.verify(
            sig, payload,
            padding.PSS(mgf=padding.MGF1(hashes.SHA512()),
                        salt_length=padding.PSS.MAX_LENGTH),
            hashes.SHA512(),
        )
        return {"accepted": True, "mode": "verified", "reason": "signature valid"}
    except Exception as e:  # noqa: BLE001
        return {"accepted": False, "mode": "verify-failed",
                "reason": f"signature verify failed: {e}"}
