"""Enforcement connectors — turn a ResponseAgent decision into a vendor action (roadmap Phase 1).

Phase 1.1 is the contract every vendor connector implements plus the
registry the ResponseAgent dispatches through:

    Connector.apply(action)     → Receipt   (idempotent, TTL'd, dry-run aware)
    Connector.rollback(receipt) → Receipt
    Connector.renew(receipt)    → Receipt
    ConnectorRegistry           action_type → connector, expiry sweeper

Vendor connectors subclass ``Connector`` and implement ``_do_apply`` /
``_do_rollback`` only. Phase 1.2 ships ``waf.py`` (Imperva Cloud WAF, F5
BIG-IP AWAF) and ``soar.py`` (Cortex XSOAR, Sentinel playbooks), each
talking through an injectable ``transport``; ``mock_vendor.py`` holds
stateful in-process fakes of those tenants (``AEGIS_*_VENDOR=mock``).
"""

from .base import (
    Connector, ConnectorError, ConnectorRegistry, LoggingConnector, Receipt,
    enforcement_mode, registry_from_env,
)
from .soar import SentinelPlaybookConnector, XsoarConnector, parse_playbook_map, soar_from_env
from .waf import F5WafConnector, ImpervaWafConnector, waf_from_env

__all__ = [
    "Connector", "ConnectorError", "ConnectorRegistry", "LoggingConnector", "Receipt",
    "enforcement_mode", "registry_from_env",
    "ImpervaWafConnector", "F5WafConnector", "waf_from_env",
    "XsoarConnector", "SentinelPlaybookConnector", "parse_playbook_map", "soar_from_env",
]
