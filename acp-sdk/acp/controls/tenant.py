"""Q18: Multi-Tenancy — BU isolation, data access control, resource quotas."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.tenant")


@dataclass
class TenantContext:
    """Runtime context for tenant isolation."""

    tenant_id: str
    business_unit: str
    allowed_resources: list[str] = field(default_factory=list)
    token_quota: int | None = None
    tokens_used: int = 0


class TenantIsolator:
    """Enforces data isolation between business units.

    Usage:
        isolator = TenantIsolator()
        isolator.register("treasury", allowed_resources=["sap_treasury", "mes_treasury"])
        isolator.register("manufacturing", allowed_resources=["sap_manufacturing"])

        isolator.check_access("treasury", "sap_treasury")  # OK
        isolator.check_access("treasury", "sap_manufacturing")  # Raises TenantViolation
    """

    def __init__(self):
        self._tenants: dict[str, TenantContext] = {}
        self._access_log: list[dict[str, Any]] = []

    def register(
        self,
        business_unit: str,
        tenant_id: str | None = None,
        allowed_resources: list[str] | None = None,
        token_quota: int | None = None,
    ) -> TenantContext:
        ctx = TenantContext(
            tenant_id=tenant_id or business_unit,
            business_unit=business_unit,
            allowed_resources=allowed_resources or [],
            token_quota=token_quota,
        )
        self._tenants[business_unit] = ctx
        return ctx

    def check_access(self, business_unit: str, resource: str) -> bool:
        """Check if a BU can access a resource."""
        ctx = self._tenants.get(business_unit)
        if not ctx:
            logger.warning(
                f"[Q18] Unknown tenant: {business_unit}",
                extra={"event": "control_fired", "acp_control_q": "Q18",
                       "acp_bu": business_unit, "acp_reason": "unknown_tenant"},
            )
            return False

        if ctx.allowed_resources and resource not in ctx.allowed_resources:
            self._access_log.append({
                "bu": business_unit, "resource": resource, "allowed": False,
            })
            raise TenantViolation(
                f"BU '{business_unit}' cannot access resource '{resource}'. "
                f"Cross-BU data access denied."
            )

        self._access_log.append({
            "bu": business_unit, "resource": resource, "allowed": True,
        })
        return True

    def record_tokens(self, business_unit: str, tokens: int) -> None:
        """Track token usage against quota."""
        ctx = self._tenants.get(business_unit)
        if ctx:
            ctx.tokens_used += tokens
            if ctx.token_quota and ctx.tokens_used > ctx.token_quota:
                raise TenantQuotaExceeded(
                    f"BU '{business_unit}' token quota exceeded: "
                    f"{ctx.tokens_used} > {ctx.token_quota}"
                )

    def get_access_log(self) -> list[dict[str, Any]]:
        return list(self._access_log)


class TenantViolation(Exception):
    """Raised on cross-BU data access attempt."""


class TenantQuotaExceeded(Exception):
    """Raised when a tenant exceeds their resource quota."""
