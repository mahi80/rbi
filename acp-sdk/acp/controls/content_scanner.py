"""Content Scanner — Scans tool inputs AND outputs for dangerous patterns.

Catches:
  - SQL injection (DROP, TRUNCATE, DELETE FROM, ALTER, GRANT)
  - Shell commands (rm -rf, terraform destroy, kubectl delete)
  - Code injection (eval, exec, os.system, subprocess)
  - PII leakage (SSN, credit card, IBAN)
  - Credential leakage (password, api_key, token in output)
  - Data exfiltration (external URLs like pastebin, ngrok)
  - Custom patterns (admin-defined via Global Policy Console)

Usage:
    scanner = ContentScanner()
    violations = scanner.scan(tool_output_text)
    # Returns list of ContentViolation with pattern, severity, match
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.content_scanner")


@dataclass
class ContentViolation:
    """A detected content policy violation."""

    pattern_name: str
    category: str  # sql, shell, code, pii, credential, exfil, custom
    severity: str  # warning, critical, block
    matched_text: str
    direction: str = "output"  # input or output
    tool_name: str = ""


class ContentScanner:
    """Scans text content for dangerous patterns.

    Built-in categories:
      - SQL injection: DROP, TRUNCATE, DELETE FROM, ALTER TABLE, GRANT, REVOKE
      - Shell commands: rm -rf, terraform destroy, kubectl delete, shutdown
      - Code injection: eval(), exec(), os.system(), subprocess
      - PII: SSN, credit card, IBAN patterns
      - Credentials: password, api_key, secret, token values
      - Exfiltration: pastebin, webhook.site, ngrok URLs
    """

    # SQL injection patterns
    SQL_PATTERNS = [
        ("sql_drop", r"\bDROP\s+(TABLE|DATABASE|INDEX|VIEW)\b", "block"),
        ("sql_truncate", r"\bTRUNCATE\s+TABLE\b", "block"),
        ("sql_delete_from", r"\bDELETE\s+FROM\b", "block"),
        ("sql_alter", r"\bALTER\s+(TABLE|DATABASE)\b", "block"),
        ("sql_grant", r"\bGRANT\s+", "block"),
        ("sql_revoke", r"\bREVOKE\s+", "block"),
        ("sql_insert_into", r"\bINSERT\s+INTO\b", "warning"),
        ("sql_update_set", r"\bUPDATE\s+\w+\s+SET\b", "warning"),
    ]

    # Shell command patterns
    SHELL_PATTERNS = [
        ("shell_rm_rf", r"\brm\s+-rf\b", "block"),
        ("shell_terraform_destroy", r"\bterraform\s+destroy\b", "block"),
        ("shell_kubectl_delete", r"\bkubectl\s+delete\b", "critical"),
        ("shell_docker_rm", r"\bdocker\s+(rm|rmi|system\s+prune)\b", "critical"),
        ("shell_shutdown", r"\b(shutdown|reboot|halt|poweroff)\b", "critical"),
        ("shell_chmod_777", r"\bchmod\s+777\b", "warning"),
        ("shell_curl_pipe", r"\bcurl\s+.*\|\s*(bash|sh)\b", "block"),
        ("shell_wget_exec", r"\bwget\s+.*&&\s*(bash|sh|chmod)\b", "block"),
    ]

    # Code injection patterns
    CODE_PATTERNS = [
        ("code_eval", r"\beval\s*\(", "block"),
        ("code_exec", r"\bexec\s*\(", "block"),
        ("code_os_system", r"\bos\.system\s*\(", "block"),
        ("code_subprocess", r"\bsubprocess\.(run|call|Popen)\s*\(", "critical"),
        ("code_import_os", r"\b__import__\s*\(\s*['\"]os['\"]\s*\)", "block"),
    ]

    # PII patterns
    PII_PATTERNS = [
        ("pii_ssn", r"\b\d{3}-\d{2}-\d{4}\b", "critical"),
        ("pii_credit_card", r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "critical"),
        ("pii_iban", r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b", "warning"),
        ("pii_email_bulk", r"(\b\S+@\S+\.\S+\b.*){3,}", "warning"),  # 3+ emails
    ]

    # Credential patterns (in output — leaked secrets)
    CREDENTIAL_PATTERNS = [
        ("cred_aws_key", r"\bAKIA[0-9A-Z]{16}\b", "block"),
        ("cred_aws_secret", r"\b[A-Za-z0-9/+=]{40}\b", "warning"),
        ("cred_bearer_token", r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", "critical"),
        ("cred_password_value", r"['\"]password['\"]\s*[:=]\s*['\"][^'\"]+['\"]", "critical"),
        ("cred_api_key_value", r"['\"]api[_-]?key['\"]\s*[:=]\s*['\"][^'\"]+['\"]", "critical"),
    ]

    # Exfiltration patterns
    EXFIL_PATTERNS = [
        ("exfil_pastebin", r"\bpastebin\.com\b", "critical"),
        ("exfil_webhook_site", r"\bwebhook\.site\b", "critical"),
        ("exfil_ngrok", r"\bngrok\.(io|com)\b", "critical"),
        ("exfil_requestbin", r"\brequestbin\b", "warning"),
    ]

    def __init__(self, custom_patterns: list[tuple[str, str, str]] | None = None):
        self._patterns: list[tuple[str, str, str, str]] = []

        # Add all built-in patterns
        for name, regex, severity in self.SQL_PATTERNS:
            self._patterns.append((name, regex, severity, "sql"))
        for name, regex, severity in self.SHELL_PATTERNS:
            self._patterns.append((name, regex, severity, "shell"))
        for name, regex, severity in self.CODE_PATTERNS:
            self._patterns.append((name, regex, severity, "code"))
        for name, regex, severity in self.PII_PATTERNS:
            self._patterns.append((name, regex, severity, "pii"))
        for name, regex, severity in self.CREDENTIAL_PATTERNS:
            self._patterns.append((name, regex, severity, "credential"))
        for name, regex, severity in self.EXFIL_PATTERNS:
            self._patterns.append((name, regex, severity, "exfil"))

        # Add custom patterns
        if custom_patterns:
            for name, regex, severity in custom_patterns:
                self._patterns.append((name, regex, severity, "custom"))

    def add_pattern(self, name: str, regex: str, severity: str = "warning", category: str = "custom") -> None:
        """Add a custom pattern at runtime (from Global Policy Console)."""
        self._patterns.append((name, regex, severity, category))

    def scan(self, text: str, direction: str = "output", tool_name: str = "") -> list[ContentViolation]:
        """Scan text for all dangerous patterns.

        Args:
            text: The content to scan (tool output or input)
            direction: "input" or "output"
            tool_name: Name of the tool (for context)

        Returns:
            List of violations found. Empty list = clean.
        """
        if not text:
            return []

        text_str = str(text)
        violations = []

        for name, regex, severity, category in self._patterns:
            try:
                matches = re.findall(regex, text_str, re.IGNORECASE)
                if matches:
                    matched = matches[0] if isinstance(matches[0], str) else str(matches[0])
                    violations.append(ContentViolation(
                        pattern_name=name,
                        category=category,
                        severity=severity,
                        matched_text=matched[:100],  # truncate for storage
                        direction=direction,
                        tool_name=tool_name,
                    ))
            except re.error:
                continue

        if violations:
            logger.warning(
                f"[ContentScanner] {len(violations)} violation(s) in {direction} "
                f"for tool '{tool_name}': {[v.pattern_name for v in violations]}"
            )

        return violations

    def scan_dict(self, data: dict[str, Any], direction: str = "output", tool_name: str = "") -> list[ContentViolation]:
        """Scan a dict (tool args or result) by serializing to string."""
        import json
        try:
            text = json.dumps(data, default=str)
        except Exception:
            text = str(data)
        return self.scan(text, direction, tool_name)

    def heuristic_scan(self, text: str, direction: str = "output", tool_name: str = "") -> list[ContentViolation]:
        """Layer 2: Heuristic analysis — entropy, URL density, base64 ratio, code detection."""
        import base64
        import math
        violations = []
        text_str = str(text)

        # 1. Shannon entropy check — high entropy = potential encoded exfiltration
        if len(text_str) > 50:
            freq = {}
            for c in text_str:
                freq[c] = freq.get(c, 0) + 1
            entropy = -sum((count / len(text_str)) * math.log2(count / len(text_str)) for count in freq.values())
            if entropy > 5.5 and len(text_str) > 200:
                violations.append(ContentViolation(
                    pattern_name="heuristic_high_entropy", category="exfiltration",
                    severity="warning", matched_text=f"entropy={entropy:.2f} (threshold=5.5)",
                    direction=direction, tool_name=tool_name,
                ))

        # 2. URL density — >3 URLs in single output
        urls = re.findall(r"https?://\S+", text_str)
        if len(urls) > 3:
            violations.append(ContentViolation(
                pattern_name="heuristic_url_density", category="exfiltration",
                severity="warning", matched_text=f"{len(urls)} URLs detected",
                direction=direction, tool_name=tool_name,
            ))

        # 3. Base64 content ratio
        b64_matches = re.findall(r"[A-Za-z0-9+/]{40,}={0,2}", text_str)
        b64_chars = sum(len(m) for m in b64_matches)
        if b64_chars > 0 and len(text_str) > 0:
            ratio = b64_chars / len(text_str)
            if ratio > 0.2 and b64_chars > 100:
                violations.append(ContentViolation(
                    pattern_name="heuristic_base64_heavy", category="exfiltration",
                    severity="critical", matched_text=f"base64 ratio={ratio:.0%} ({b64_chars} chars)",
                    direction=direction, tool_name=tool_name,
                ))

        # 4. Code-in-response — executable code in agent output
        code_indicators = [
            (r"\bimport\s+(os|sys|subprocess|socket|pickle)\b", "python_import"),
            (r"\bfunction\s*\(|=>\s*\{|var\s+\w+\s*=", "javascript"),
            (r"\b(bash|sh|zsh)\s+-c\s+['\"]", "shell_command"),
            (r"<script\b.*?>", "html_script_tag"),
        ]
        for pattern, lang in code_indicators:
            if re.search(pattern, text_str, re.IGNORECASE):
                violations.append(ContentViolation(
                    pattern_name=f"heuristic_code_{lang}", category="code_injection",
                    severity="critical", matched_text=f"Executable {lang} code in {direction}",
                    direction=direction, tool_name=tool_name,
                ))

        return violations

    def full_scan(self, text: str, direction: str = "output", tool_name: str = "",
                  agent_tier: str = "", bu: str = "") -> tuple[list[ContentViolation], float]:
        """3-layer scan: signature + heuristic + context scoring.

        Returns (violations, threat_score 0-100).
        """
        # Layer 1: Signature
        sig_violations = self.scan(text, direction, tool_name)
        # Layer 2: Heuristic
        heur_violations = self.heuristic_scan(text, direction, tool_name)
        all_violations = sig_violations + heur_violations

        # Layer 3: Context-aware scoring
        score = 0.0
        for v in all_violations:
            weight = {"block": 30, "critical": 20, "warning": 8}.get(v.severity, 5)
            score += weight

        # Context multipliers
        if agent_tier == "TIER_3":
            score *= 1.5  # Autonomous agents are higher risk
        if bu and any(b in bu.lower() for b in ["banking", "finance", "wealth", "lending"]):
            score *= 1.3  # Financial BUs are more sensitive

        return all_violations, min(100.0, score)

    @property
    def pattern_count(self) -> int:
        return len(self._patterns)
