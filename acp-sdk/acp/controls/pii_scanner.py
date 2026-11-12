"""Q25 PII/DLP Scanner — Detects and blocks PII in agent inputs/outputs.

Covers: Aadhaar, PAN, Credit Card (Luhn), Bank Account, SSN, UK NI, EU IBAN,
        Phone Numbers, Email Addresses, Passport Numbers.

Usage:
    from acp.controls.pii_scanner import PIIScanner
    scanner = PIIScanner(mode="block")  # or "redact" or "log"
    result = scanner.scan(text)
    if result.has_pii:
        print(result.findings)  # [{type: "AADHAAR", value: "****8901", position: (10, 22)}]
"""

import re
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class PIIFinding:
    pii_type: str       # AADHAAR, PAN, CREDIT_CARD, SSN, etc.
    value_masked: str   # Last 4 chars visible, rest masked
    position: tuple     # (start, end) in original text
    confidence: float   # 0.0-1.0
    region: str         # IN, US, UK, EU, GLOBAL


@dataclass
class PIIScanResult:
    has_pii: bool = False
    findings: list = field(default_factory=list)
    redacted_text: str = ""
    risk_score: float = 0.0  # 0.0-1.0 based on severity


# ── PII Patterns (multi-jurisdiction) ──────────────────────

PII_PATTERNS = [
    # India
    {"name": "AADHAAR", "pattern": r"\b\d{4}\s?\d{4}\s?\d{4}\b", "region": "IN", "severity": 0.95,
     "description": "Indian Aadhaar Number (12 digits)"},
    {"name": "PAN", "pattern": r"\b[A-Z]{5}\d{4}[A-Z]\b", "region": "IN", "severity": 0.9,
     "description": "Indian PAN Card Number"},
    {"name": "IFSC", "pattern": r"\b[A-Z]{4}0[A-Z0-9]{6}\b", "region": "IN", "severity": 0.7,
     "description": "Indian IFSC Code"},

    # United States
    {"name": "SSN", "pattern": r"\b\d{3}-\d{2}-\d{4}\b", "region": "US", "severity": 0.95,
     "description": "US Social Security Number"},
    {"name": "SSN_NODASH", "pattern": r"\b(?!000|666|9\d{2})\d{3}(?!00)\d{2}(?!0000)\d{4}\b",
     "region": "US", "severity": 0.6, "description": "US SSN (no dashes, lower confidence)"},

    # United Kingdom
    {"name": "UK_NI", "pattern": r"\b[A-CEGHJ-PR-TW-Z]{2}\d{6}[A-D]\b", "region": "UK", "severity": 0.9,
     "description": "UK National Insurance Number"},
    {"name": "UK_NHS", "pattern": r"\b\d{3}\s?\d{3}\s?\d{4}\b", "region": "UK", "severity": 0.7,
     "description": "UK NHS Number (10 digits)"},

    # Europe
    {"name": "IBAN", "pattern": r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}([A-Z0-9]?){0,16}\b",
     "region": "EU", "severity": 0.85, "description": "EU IBAN Bank Account"},

    # Global Financial
    {"name": "CREDIT_CARD", "pattern": r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6(?:011|5\d{2}))[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b",
     "region": "GLOBAL", "severity": 0.95, "description": "Credit/Debit Card Number"},
    {"name": "BANK_ACCOUNT", "pattern": r"\b\d{9,18}\b", "region": "GLOBAL", "severity": 0.3,
     "description": "Potential Bank Account (9-18 digits, low confidence)"},

    # Global PII
    # Linear by construction: it can only start at the beginning of a run of address characters (the
    # lookbehind) and every part is bounded. The earlier `[a-zA-Z0-9._%+-]+@...` retried from every position
    # inside a long run, so 32 KB of "a.a.a." cost ~5 s per scan — a stall on attacker-chosen text.
    {"name": "EMAIL", "pattern": (r"(?<![a-zA-Z0-9._%+-])[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9-]{1,63}"
                                  r"(?:\.[a-zA-Z0-9-]{1,63}){0,8}\.[a-zA-Z]{2,24}\b"),
     "region": "GLOBAL", "severity": 0.6, "description": "Email Address"},
    {"name": "PHONE_INTL", "pattern": r"\b\+\d{1,3}[-.\s]?\d{4,14}\b",
     "region": "GLOBAL", "severity": 0.5, "description": "International Phone Number"},
    {"name": "PHONE_IN", "pattern": r"\b(?:91|0)?[6-9]\d{9}\b",
     "region": "IN", "severity": 0.6, "description": "Indian Mobile Number"},
    {"name": "PASSPORT", "pattern": r"\b[A-Z]\d{7}\b", "region": "GLOBAL", "severity": 0.5,
     "description": "Passport Number (letter + 7 digits)"},

    # Credentials (supplement Q8)
    {"name": "API_KEY", "pattern": r"\b(sk-|pk-|api[_-]?key)[a-zA-Z0-9_-]{20,}\b",
     "region": "GLOBAL", "severity": 0.99, "description": "API Key / Secret Key"},
    {"name": "JWT", "pattern": r"\beyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\b",
     "region": "GLOBAL", "severity": 0.95, "description": "JWT Token"},
]


def _luhn_check(num: str) -> bool:
    """Luhn algorithm for credit card validation."""
    digits = [int(d) for d in num if d.isdigit()]
    if len(digits) < 13 or len(digits) > 19:
        return False
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def _mask_value(value: str, show_last: int = 4) -> str:
    """Mask PII value, showing only last N chars."""
    if len(value) <= show_last:
        return "*" * len(value)
    return "*" * (len(value) - show_last) + value[-show_last:]


class PIIScanner:
    """Multi-jurisdiction PII detection and protection.

    Modes:
        - "block": Raise exception if PII detected (default for banking)
        - "redact": Replace PII with masked values in output
        - "log": Log PII findings but allow output through

    v2 (2026-04-22): accepts an optional ``guard`` so every scan emits an
    audit row via the standard event bus — detection rate, block counts,
    and redactions land in the dashboard Audit view + feed the Review
    Queue auto-pop heuristic.
    """

    def __init__(
        self,
        mode: Literal["block", "redact", "log"] = "block",
        regions: list[str] | None = None,
        min_confidence: float = 0.5,
        custom_patterns: list[dict] | None = None,
        *,
        guard: object | None = None,
    ):
        self.mode = mode
        self.regions = set(regions or ["IN", "US", "UK", "EU", "GLOBAL"])
        self.min_confidence = min_confidence
        self.patterns = PII_PATTERNS + (custom_patterns or [])
        self.guard = guard
        self._compiled = [
            {**p, "_re": re.compile(p["pattern"], re.IGNORECASE if p["name"] in ("EMAIL",) else 0)}
            for p in self.patterns
            if p["region"] in self.regions or p["region"] == "GLOBAL"
        ]

    def _emit(self, action: str, result: "PIIScanResult", context: str) -> None:
        """Fire an audit row per scan/enforce call. Swallows emission errors
        so the PII pipeline can't be broken by a telemetry failure."""
        try:
            from ..observability._audit_emit import emit_tool_audit
            types_found = sorted({f.pii_type for f in result.findings})
            emit_tool_audit(
                self.guard,
                tool_name=f"q25_pii.{action}",
                args={"context": context, "mode": self.mode, "regions": sorted(self.regions)},
                result={
                    "has_pii": result.has_pii,
                    "finding_count": len(result.findings),
                    "risk_score": round(result.risk_score, 3),
                    "types": types_found,
                },
                success=(action != "block"),
                span_type="control_decision",
                framework="",
                error=f"pii_blocked: {','.join(types_found)}" if action == "block" else None,
                extra_metadata={"acp_control_q": "Q25", "action": action},
            )
        except Exception:
            pass

    def scan(self, text: str) -> PIIScanResult:
        """Scan text for PII patterns."""
        if not text:
            return PIIScanResult(redacted_text=text)

        findings = []
        redacted = text

        for pat in self._compiled:
            for match in pat["_re"].finditer(text):
                value = match.group()
                confidence = pat["severity"]

                # Extra validation for credit cards (Luhn)
                if pat["name"] == "CREDIT_CARD":
                    clean = value.replace("-", "").replace(" ", "")
                    if not _luhn_check(clean):
                        continue
                    confidence = 0.98

                # Skip low-confidence bank account matches that look like timestamps/IDs
                if pat["name"] == "BANK_ACCOUNT" and len(value) < 11:
                    continue

                if confidence >= self.min_confidence:
                    finding = PIIFinding(
                        pii_type=pat["name"],
                        value_masked=_mask_value(value),
                        position=(match.start(), match.end()),
                        confidence=confidence,
                        region=pat["region"],
                    )
                    findings.append(finding)

                    # Redact in output
                    mask = f"[{pat['name']}_REDACTED]"
                    redacted = redacted[:match.start()] + mask + redacted[match.end():]

        # Deduplicate overlapping findings (keep highest confidence)
        findings.sort(key=lambda f: (-f.confidence, f.position[0]))
        seen_positions = set()
        unique = []
        for f in findings:
            key = (f.position[0] // 5, f.pii_type)  # group nearby positions
            if key not in seen_positions:
                seen_positions.add(key)
                unique.append(f)

        risk_score = max((f.confidence for f in unique), default=0.0)

        return PIIScanResult(
            has_pii=len(unique) > 0,
            findings=unique,
            redacted_text=redacted if unique else text,
            risk_score=risk_score,
        )

    def check_and_enforce(self, text: str, context: str = "output") -> str:
        """Scan and enforce PII policy. Returns text (possibly redacted) or raises.

        Emits exactly one audit row per call (scan / redact / block / allow)
        so the dashboard Audit page reflects every enforcement decision —
        previously a silent pass-through that left no paper trail.
        """
        result = self.scan(text)
        if not result.has_pii:
            # Still emit a "clean" row at log level so the operator can
            # prove the scanner ran on this text. Without this, a
            # regulator asking "was PII scanning applied to output X?"
            # gets a no-signal answer.
            self._emit("clean", result, context)
            return text

        types_found = ", ".join(set(f.pii_type for f in result.findings))
        count = len(result.findings)

        if self.mode == "block":
            self._emit("block", result, context)
            # Q27 auto-wire: P1 PII_LEAK incident so CISO/DPO are paged
            # within 5 minutes even if the customer hasn't manually
            # instantiated their own IncidentManager.
            try:
                if self.guard is not None and getattr(self.guard, "_incident_manager", None):
                    self.guard._incident_manager.report(
                        "PII_LEAK",
                        agent_id=getattr(getattr(self.guard, "config", None), "agent_name", "") or "",
                        bu=getattr(getattr(getattr(self.guard, "config", None), "tenant", None), "business_unit", "") or "",
                        details=f"{count} {types_found} in {context}; risk={result.risk_score:.2f}",
                    )
            except Exception:
                pass
            raise PIIViolation(
                f"[ACP-Q25] PII_DLP: {count} PII item(s) detected in {context}: {types_found}. "
                f"Risk score: {result.risk_score:.2f}. Output blocked.",
                findings=result.findings,
            )
        elif self.mode == "redact":
            self._emit("redact", result, context)
            return result.redacted_text
        else:  # log
            self._emit("log", result, context)
            return text


class PIIViolation(Exception):
    """Raised when PII is detected and mode is 'block'."""
    def __init__(self, message: str, findings: list | None = None):
        super().__init__(message)
        self.findings = findings or []
