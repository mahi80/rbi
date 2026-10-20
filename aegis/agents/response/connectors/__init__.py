"""Enforcement connectors — turn a ResponseAgent decision into a vendor action (roadmap Phase 1).

Phase 1.1 is the contract every vendor connector implements plus the
registry the ResponseAgent dispatches through:

    Connector.apply(action)     → Receipt   (idempotent, TTL'd, dry-run aware)
    Connector.rollback(receipt) → Receipt
    Connector.renew(receipt)    → Receipt
    ConnectorRegistry           action_type → connector, expiry sweeper

Vendor connectors (WAF, SOAR, Zscaler, CrowdStrike — Phase 1.2/1.3)
subclass ``Connector`` and implement ``_do_apply`` / ``_do_rollback`` only.
"""

from .base import (
    Connector, ConnectorError, ConnectorRegistry, LoggingConnector, Receipt,
    enforcement_mode, registry_from_env,
)

__all__ = [
    "Connector", "ConnectorError", "ConnectorRegistry", "LoggingConnector", "Receipt",
    "enforcement_mode", "registry_from_env",
]
