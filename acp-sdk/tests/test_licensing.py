"""Tests for ACP License Client — embedded tiers, server validation, features, BU checks."""

import os
import pytest
from unittest.mock import patch, MagicMock
from acp.licensing import LicenseClient, LicenseInfo


# ── Embedded PRO (no key, dashboard URL set) ──

class TestEmbeddedPRO:
    """When no license key but ACP_DASHBOARD_URL is set, should be PRO."""

    def setup_method(self):
        os.environ["ACP_DASHBOARD_URL"] = "http://localhost:3000"
        os.environ.pop("ACP_LICENSE_KEY", None)

    def teardown_method(self):
        os.environ.pop("ACP_DASHBOARD_URL", None)

    def test_tier_is_pro(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.tier == "PRO"

    def test_max_agents_50(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.max_agents == 50

    def test_controls_36(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.get_info().get("controls") == 36

    def test_is_valid(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.is_valid() is True

    def test_can_add_agent_under_limit(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.can_add_agent(10) is True

    def test_cannot_add_agent_over_limit(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.can_add_agent(50) is False

    def test_has_all_controls(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.has_feature("all_controls") is True

    def test_has_red_team(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.has_feature("red_team") is True

    def test_days_remaining(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.get_info().get("days_remaining") == 9999


# ── FREE tier (no key, no dashboard) ──

class TestFREETier:
    """When no license key and no dashboard URL, should be FREE."""

    def setup_method(self):
        os.environ.pop("ACP_DASHBOARD_URL", None)
        os.environ.pop("ACP_LICENSE_KEY", None)

    def test_tier_is_free(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.tier == "FREE"

    def test_max_agents_5(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.max_agents == 5

    def test_controls_10(self):
        client = LicenseClient(license_key="", server_url="")
        info = client.get_info()
        assert info.get("controls") == 10

    def test_is_valid(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.is_valid() is True

    def test_cannot_add_agent_over_5(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.can_add_agent(5) is False

    def test_can_add_agent_under_5(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.can_add_agent(3) is True

    def test_basic_controls_only(self):
        client = LicenseClient(license_key="", server_url="")
        assert client.has_feature("basic_controls") is True
        assert client.has_feature("all_controls") is False
        assert client.has_feature("red_team") is False


# ── Dashboard Managed (key + dashboard URL) ──

class TestDashboardManaged:
    """When license key AND dashboard URL set, trust dashboard."""

    def setup_method(self):
        os.environ["ACP_DASHBOARD_URL"] = "http://localhost:3000"

    def teardown_method(self):
        os.environ.pop("ACP_DASHBOARD_URL", None)

    def test_tier_is_dashboard_managed(self):
        client = LicenseClient(license_key="fake-key-123", server_url="")
        assert client.tier == "DASHBOARD_MANAGED"

    def test_max_agents_unlimited(self):
        client = LicenseClient(license_key="fake-key-123", server_url="")
        assert client.max_agents == 999999

    def test_controls_35(self):
        client = LicenseClient(license_key="fake-key-123", server_url="")
        assert client.get_info().get("controls") == 35

    def test_all_features(self):
        client = LicenseClient(license_key="fake-key-123", server_url="")
        assert client.has_feature("all_controls") is True
        assert client.has_feature("red_team") is True


# ── License Info Dataclass ──

class TestLicenseInfo:
    """Test the LicenseInfo dataclass defaults."""

    def test_defaults(self):
        info = LicenseInfo()
        assert info.valid is False
        assert info.tier == "FREE"
        assert info.max_agents == 5
        assert info.controls_enabled == 10

    def test_custom(self):
        info = LicenseInfo(
            valid=True, tier="ENTERPRISE", max_agents=999999,
            controls_enabled=35, features=["all_controls", "swarm"],
        )
        assert info.valid is True
        assert info.tier == "ENTERPRISE"
        assert info.max_agents == 999999
        assert info.controls_enabled == 35
        assert "swarm" in info.features


# ── Server Validation (mocked) ──

class TestServerValidation:
    """Test license validation against server (mocked HTTP)."""

    def setup_method(self):
        os.environ.pop("ACP_DASHBOARD_URL", None)

    @patch("acp.licensing.LicenseClient._validate")
    def test_valid_license_from_server(self, mock_validate):
        mock_validate.return_value = None
        client = LicenseClient(license_key="real-key", server_url="https://license.test.com")
        # Manually set info as if server returned it
        client._info = LicenseInfo(
            valid=True, tier="ENTERPRISE", max_agents=999999,
            controls_enabled=35, features=["all_controls"],
            days_remaining=30,
        )
        assert client.is_valid() is True
        assert client.tier == "ENTERPRISE"
        assert client.max_agents == 999999

    @patch("acp.licensing.LicenseClient._validate")
    def test_invalid_license(self, mock_validate):
        mock_validate.return_value = None
        client = LicenseClient(license_key="bad-key", server_url="https://license.test.com")
        client._info = LicenseInfo(valid=False)
        assert client.is_valid() is False

    @patch("acp.licensing.LicenseClient._validate")
    def test_bu_check_allowed(self, mock_validate):
        mock_validate.return_value = None
        client = LicenseClient(license_key="key", server_url="https://license.test.com")
        client._info = LicenseInfo(
            valid=True, tier="PRO",
            allowed_bus=["lending", "wealth"],
        )
        assert client.check_bu("lending") is True

    @patch("acp.licensing.LicenseClient._validate")
    def test_bu_check_denied(self, mock_validate):
        mock_validate.return_value = None
        client = LicenseClient(license_key="key", server_url="https://license.test.com")
        client._info = LicenseInfo(
            valid=True, tier="PRO",
            allowed_bus=["lending"],
        )
        assert client.check_bu("unknown-bu") is False

    @patch("acp.licensing.LicenseClient._validate")
    def test_get_info_returns_dict(self, mock_validate):
        mock_validate.return_value = None
        client = LicenseClient(license_key="key", server_url="https://license.test.com")
        client._info = LicenseInfo(valid=True, tier="PRO", max_agents=50, controls_enabled=35)
        info = client.get_info()
        assert isinstance(info, dict)
        assert info["tier"] == "PRO"
        assert info["max_agents"] == 50
        assert info["controls"] == 35
