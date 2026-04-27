"""Q8: Data Security — BU-scoped access, zero credential injection, secret vault.

ABG Risk: Cross-BU data leakage is governance failure. Treasury commercial pricing
must never surface in Aditya Birla Chemicals context. Credential injection into
prompts is a critical vulnerability.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

from ..config import DataClassification, SecurityConfig

logger = logging.getLogger("acp.security")


@dataclass
class SecurityAuditEntry:
    """Audit log entry for security events."""

    event: str
    resource: str
    business_unit: str
    classification: str
    allowed: bool
    reason: str = ""
    timestamp: float = 0.0


class SecurityGuard:
    """Enforces data security controls.

    Usage:
        guard = SecurityGuard(config, business_unit="treasury")
        guard.validate_no_credentials(prompt_text)
        guard.check_data_access("customer_pricing", DataClassification.CONFIDENTIAL)
    """

    def __init__(self, config: SecurityConfig, business_unit: str = "default"):
        self.config = config
        self.business_unit = business_unit
        self._audit_log: list[SecurityAuditEntry] = []

    _CREDENTIAL_PATTERNS = [
        r"(?i)(api[_-]?key|apikey)\s*[=:]\s*\S+",
        r"(?i)(password|passwd|pwd)\s*[=:]\s*\S+",
        r"(?i)(secret|token)\s*[=:]\s*\S+",
        r"(?i)(bearer)\s+[a-zA-Z0-9\-_.]+",
        r"sk-[a-zA-Z0-9]{20,}",
        r"(?i)aws[_-]?(secret|access)[_-]?key\s*[=:]\s*\S+",
    ]

    def validate_no_credentials(self, text: str) -> list[str]:
        """Check text for credential patterns. Returns list of violations.

        Raises CredentialInjection if enforce and credentials found.
        """
        violations = []
        for pattern in self._CREDENTIAL_PATTERNS:
            matches = re.findall(pattern, text)
            if matches:
                violations.append(f"Credential pattern detected: {pattern}")

        if violations and self.config.zero_credential_injection:
            logger.error(
                f"[Q8] Credential injection detected: {len(violations)} patterns",
                extra={"event": "control_fired", "acp_control_q": "Q8",
                       "acp_violation_type": "credential_injection",
                       "acp_patterns_count": len(violations)},
            )
            raise CredentialInjection(
                f"Zero credential injection policy violated. "
                f"Found {len(violations)} credential patterns in text."
            )

        return violations

    def check_data_access(
        self,
        resource: str,
        classification: DataClassification,
        requesting_bu: str | None = None,
    ) -> bool:
        """Check if data access is allowed based on classification and BU scope."""
        bu = requesting_bu or self.business_unit

        if classification == DataClassification.RESTRICTED:
            allowed = bu == self.business_unit
            if not allowed:
                logger.warning(
                    f"[Q8] Cross-BU access DENIED: {bu} → {resource} "
                    f"(classification: RESTRICTED, owner: {self.business_unit})"
                )
        elif classification == DataClassification.CONFIDENTIAL:
            allowed = bu == self.business_unit
        else:
            allowed = True

        self._audit_log.append(SecurityAuditEntry(
            event="data_access",
            resource=resource,
            business_unit=bu,
            classification=classification.value,
            allowed=allowed,
        ))

        return allowed

    def get_secret(self, key: str) -> str | None:
        """Retrieve a secret from the configured vault provider.

        Supports: env (environment variables), azure_keyvault, aws_secrets.
        """
        provider = self.config.secret_vault_provider

        if provider == "env":
            return os.environ.get(key)
        elif provider == "azure_keyvault":
            return self._get_azure_secret(key)
        elif provider == "aws_secrets":
            return self._get_aws_secret(key)
        else:
            logger.warning(
                f"[Q8] Unknown vault provider: {provider}",
                extra={"event": "control_skipped", "acp_control_q": "Q8",
                       "acp_vault_provider": provider,
                       "acp_reason": "unknown_provider"},
            )
            return None

    def _get_azure_secret(self, key: str) -> str | None:
        try:
            from azure.identity import DefaultAzureCredential
            from azure.keyvault.secrets import SecretClient

            vault_url = os.environ.get("AZURE_KEY_VAULT_URL", "")
            client = SecretClient(vault_url=vault_url, credential=DefaultAzureCredential())
            return client.get_secret(key).value
        except Exception as e:
            logger.error(
                f"[Q8] Azure Key Vault error: {e}",
                extra={"event": "control_unavailable", "acp_control_q": "Q8",
                       "acp_vault_provider": "azure_keyvault",
                       "acp_error": str(e)[:200]},
            )
            return None

    def _get_aws_secret(self, key: str) -> str | None:
        try:
            import boto3

            client = boto3.client("secretsmanager")
            response = client.get_secret_value(SecretId=key)
            return response.get("SecretString")
        except Exception as e:
            logger.error(
                f"[Q8] AWS Secrets Manager error: {e}",
                extra={"event": "control_unavailable", "acp_control_q": "Q8",
                       "acp_vault_provider": "aws_secrets",
                       "acp_error": str(e)[:200]},
            )
            return None

    def get_audit_log(self) -> list[dict[str, Any]]:
        """Return security audit log."""
        return [
            {
                "event": e.event,
                "resource": e.resource,
                "business_unit": e.business_unit,
                "classification": e.classification,
                "allowed": e.allowed,
            }
            for e in self._audit_log
        ]


class CredentialInjection(Exception):
    """Raised when credentials are detected in text (zero injection policy)."""
