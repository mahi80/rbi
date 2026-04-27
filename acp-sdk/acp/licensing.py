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
        """Validate with server, fall back to cache, then grace period."""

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
                           f"{self._info.days_remaining} days remaining")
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
