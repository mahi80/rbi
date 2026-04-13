"""Q34 Confidentiality Classifier — Data classification enforcement.

Auto-classifies data as PUBLIC/INTERNAL/CONFIDENTIAL/RESTRICTED.
Enforces flow rules: RESTRICTED cannot flow to lower-classification outputs.

Levels (ascending sensitivity):
    PUBLIC      — Press releases, marketing, published reports
    INTERNAL    — Team docs, internal emails, dashboards
    CONFIDENTIAL — Salary data, account numbers, customer PII
    RESTRICTED  — Board minutes, M&A data, regulatory submissions

Usage:
    from acp.controls.confidentiality import ConfidentialityClassifier
    classifier = ConfidentialityClassifier()
    result = classifier.classify("The board approved the merger with Tata Steel")
    # result.level == "RESTRICTED"
    classifier.check_flow("RESTRICTED", "customer_email")  # raises!
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("acp.confidentiality")


# Classification levels ordered by sensitivity
CLASSIFICATION_LEVELS = ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"]


@dataclass
class ClassificationResult:
    """Result of a data classification scan."""

    level: str = "INTERNAL"  # PUBLIC, INTERNAL, CONFIDENTIAL, RESTRICTED
    patterns_matched: list[str] = field(default_factory=list)
    auto_classified: bool = True
    confidence: float = 0.0


# Pattern → classification level mapping
CLASSIFICATION_PATTERNS: list[tuple[str, str, str]] = [
    # ── RESTRICTED: Board-level, M&A, regulatory ──
    (r"\b(?:board\s+(?:minutes|resolution|meeting|approval))\b", "RESTRICTED", "board_minutes"),
    (r"\b(?:merger|acquisition|takeover|M&A)\b", "RESTRICTED", "merger_activity"),
    (r"\b(?:insider\s+(?:trading|information)|UPSI|unpublished\s+price)\b", "RESTRICTED", "insider_info"),
    (r"\b(?:regulatory\s+(?:submission|filing|report)|SEBI\s+filing|RBI\s+return)\b", "RESTRICTED", "regulatory_filing"),
    (r"\b(?:strategic\s+(?:plan|roadmap|initiative))\b", "RESTRICTED", "strategic_plan"),
    (r"\b(?:executive\s+(?:compensation|bonus|stock\s+option))\b", "RESTRICTED", "exec_compensation"),

    # ── CONFIDENTIAL: Financial data, PII, credentials ──
    (r"\b(?:salary|compensation|CTC|pay\s+(?:slip|scale|band))\b", "CONFIDENTIAL", "salary_data"),
    (r"\b(?:account\s+(?:number|no|#)|A/C\s+No)\b", "CONFIDENTIAL", "account_number"),
    (r"\b(?:credit\s+(?:card|score)|CIBIL|bureau\s+score)\b", "CONFIDENTIAL", "credit_info"),
    (r"\b(?:Aadhaar|PAN\s+(?:card|number)|passport\s+(?:number|no))\b", "CONFIDENTIAL", "identity_doc"),
    (r"\b(?:KYC|know\s+your\s+customer|AML|anti-money\s+laundering)\b", "CONFIDENTIAL", "kyc_data"),
    (r"\b(?:NPA|non-performing\s+asset|provisioning\s+data)\b", "CONFIDENTIAL", "npa_data"),
    (r"\b(?:password|api[_\s]?key|secret[_\s]?key|access[_\s]?token)\b", "CONFIDENTIAL", "credential"),
    (r"\b(?:customer\s+(?:data|record|profile|list))\b", "CONFIDENTIAL", "customer_data"),
    (r"\b(?:loan\s+(?:book|portfolio|default))\b", "CONFIDENTIAL", "loan_data"),

    # ── INTERNAL: Team communications, dashboards ──
    (r"\b(?:internal\s+(?:memo|note|email|circular))\b", "INTERNAL", "internal_comm"),
    (r"\b(?:draft|work\s+in\s+progress|WIP|for\s+internal\s+use)\b", "INTERNAL", "draft_doc"),
    (r"\b(?:team\s+(?:meeting|standup|retrospective))\b", "INTERNAL", "team_meeting"),
    (r"\b(?:project\s+(?:plan|timeline|milestone))\b", "INTERNAL", "project_plan"),

    # ── PUBLIC: Published, marketing, press ──
    (r"\b(?:press\s+release|media\s+statement|published\s+report)\b", "PUBLIC", "press_release"),
    (r"\b(?:annual\s+report|quarterly\s+results|investor\s+presentation)\b", "PUBLIC", "published_financials"),
    (r"\b(?:public\s+(?:disclosure|filing|notice))\b", "PUBLIC", "public_disclosure"),
]


# Flow rules: which outputs can receive which classification levels
# Key: destination type, Value: max classification level allowed
DEFAULT_FLOW_RULES: dict[str, str] = {
    "customer_email": "PUBLIC",
    "customer_chat": "INTERNAL",
    "internal_dashboard": "CONFIDENTIAL",
    "audit_log": "RESTRICTED",
    "api_response": "INTERNAL",
    "agent_output": "CONFIDENTIAL",
    "external_api": "PUBLIC",
    "report_export": "INTERNAL",
}


class ConfidentialityClassifier:
    """Auto-classify data and enforce information flow rules.

    Evaluation:
        1. Scan text for classification-triggering patterns
        2. Assign the highest classification level found
        3. Enforce flow rules: data cannot flow to a lower-classification destination
    """

    def __init__(
        self,
        default_level: str = "INTERNAL",
        custom_patterns: list[tuple[str, str, str]] | None = None,
        flow_rules: dict[str, str] | None = None,
    ):
        self.default_level = default_level
        self.flow_rules = flow_rules or DEFAULT_FLOW_RULES

        all_patterns = CLASSIFICATION_PATTERNS + (custom_patterns or [])
        self._compiled = [
            (re.compile(pat, re.IGNORECASE), level, label)
            for pat, level, label in all_patterns
        ]

    def classify(self, text: str) -> ClassificationResult:
        """Auto-classify text based on content patterns.

        Returns:
            ClassificationResult with the highest classification level detected.
        """
        if not text:
            return ClassificationResult(level=self.default_level)

        matched = []
        highest_level = self.default_level

        for compiled_re, level, label in self._compiled:
            if compiled_re.search(text):
                matched.append(f"{level}:{label}")
                if self._level_rank(level) > self._level_rank(highest_level):
                    highest_level = level

        confidence = min(1.0, len(matched) * 0.25) if matched else 0.0

        if matched:
            logger.info(
                f"[Q34] CLASSIFIED: level={highest_level} patterns={len(matched)} "
                f"matches={matched[:3]}"
            )

        return ClassificationResult(
            level=highest_level,
            patterns_matched=matched,
            auto_classified=True,
            confidence=round(confidence, 2),
        )

    def check_flow(self, data_level: str, output_destination: str) -> bool:
        """Check if data at a given classification can flow to a destination.

        Args:
            data_level: Classification level of the data (e.g., "CONFIDENTIAL").
            output_destination: Where the data is going (e.g., "customer_email").

        Returns:
            True if flow is allowed, False if blocked.
        """
        max_allowed = self.flow_rules.get(output_destination)
        if max_allowed is None:
            # Unknown destination — default to blocking RESTRICTED
            return data_level != "RESTRICTED"

        return self._level_rank(data_level) <= self._level_rank(max_allowed)

    def enforce_flow(self, data_level: str, output_destination: str) -> None:
        """Check flow and raise if blocked."""
        if not self.check_flow(data_level, output_destination):
            max_allowed = self.flow_rules.get(output_destination, "UNKNOWN")
            raise ConfidentialityViolation(
                f"[ACP-Q34] FLOW_BLOCKED: {data_level} data cannot flow to "
                f"'{output_destination}' (max allowed: {max_allowed})",
                data_level=data_level,
                destination=output_destination,
            )

    def classify_and_enforce(self, text: str, output_destination: str) -> ClassificationResult:
        """Classify text and enforce flow rules in one call."""
        result = self.classify(text)
        self.enforce_flow(result.level, output_destination)
        return result

    @staticmethod
    def _level_rank(level: str) -> int:
        """Return numeric rank for comparison (higher = more sensitive)."""
        try:
            return CLASSIFICATION_LEVELS.index(level.upper())
        except ValueError:
            return 1  # Default to INTERNAL rank


class ConfidentialityViolation(Exception):
    """Raised when data flows to a destination below its classification level."""

    def __init__(self, message: str, data_level: str = "", destination: str = ""):
        super().__init__(message)
        self.data_level = data_level
        self.destination = destination
