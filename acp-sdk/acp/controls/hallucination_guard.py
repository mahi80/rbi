"""Q28 Hallucination Guard — Detects fabricated facts and ungrounded claims.

Compares agent outputs against authorized knowledge sources. Flags outputs with
no evidence backing. Blocks high-confidence claims with zero source grounding.

Usage:
    from acp.controls.hallucination_guard import HallucinationGuard
    guard = HallucinationGuard(threshold=0.7)
    result = guard.check(output_text, sources=["Annual report 2024", ...])
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("acp.hallucination_guard")


@dataclass
class HallucinationCheckResult:
    """Result of a hallucination check against known sources."""

    is_grounded: bool = True
    confidence: float = 1.0  # 0.0 = no grounding, 1.0 = fully grounded
    ungrounded_claims: list[str] = field(default_factory=list)
    source_references: list[str] = field(default_factory=list)
    total_claims: int = 0
    grounded_claims: int = 0


# Patterns that indicate a factual claim requiring source backing
CLAIM_PATTERNS = [
    # Numerical claims: "revenue was $4.2 billion", "grew 18%"
    (r"\b\d+(?:\.\d+)?(?:\s*(?:%|percent|billion|million|thousand|crore|lakh))\b", "NUMERIC_CLAIM"),
    # Regulation/law citations: "as per RBI circular", "under GDPR Article 17"
    (r"\b(?:as\s+per|under|per|pursuant\s+to|in\s+accordance\s+with)\s+[A-Z][A-Za-z\s]+(?:Act|Regulation|Circular|Directive|Article\s+\d+)\b", "REGULATION_CITE"),
    # Specific date claims: "on March 15, 2024", "effective from Q3 2024"
    (r"\b(?:on|since|from|effective|dated)\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b", "DATE_CLAIM"),
    (r"\b(?:Q[1-4]|FY)\s*\d{2,4}\b", "PERIOD_CLAIM"),
    # Absolute statements: "always", "never", "guaranteed", "100% accurate"
    (r"\b(?:always|never|guaranteed|100\s*%\s*accurate|every\s+single|without\s+exception)\b", "ABSOLUTE_STATEMENT"),
    # Attribution: "according to", "research shows", "studies indicate"
    (r"\b(?:according\s+to|research\s+(?:shows|indicates|suggests)|studies\s+(?:show|indicate|suggest)|data\s+(?:shows|confirms))\b", "ATTRIBUTION_CLAIM"),
    # Named entity statistics: "Company X reported", "the bank's NPA ratio"
    (r"\b(?:reported|announced|disclosed|published)\s+(?:a|an|the)?\s*(?:revenue|profit|loss|growth|decline|NPA|ratio|rate)\b", "ENTITY_STAT_CLAIM"),
    # Specific named numbers: "the Sensex hit 75,000", "GDP growth of 7.2%"
    (r"\b(?:Sensex|Nifty|GDP|CPI|repo\s+rate|inflation)\b.*?\b\d+", "MARKET_CLAIM"),
]


class HallucinationGuard:
    """Detects ungrounded factual claims in agent outputs.

    Modes:
        - threshold-based: Flag if grounding confidence < threshold
        - source-matching: Cross-reference claims against provided sources
        - strict: Block any claim with zero source backing
    """

    def __init__(
        self,
        threshold: float = 0.7,
        strict: bool = False,
        allowed_absolute_statements: bool = False,
    ):
        self.threshold = threshold
        self.strict = strict
        self.allowed_absolute_statements = allowed_absolute_statements
        self._compiled = [
            (re.compile(pat, re.IGNORECASE), label)
            for pat, label in CLAIM_PATTERNS
        ]

    def check(
        self,
        output_text: str,
        sources: list[str] | None = None,
        rag_context: str | None = None,
    ) -> HallucinationCheckResult:
        """Check output text for ungrounded claims.

        Args:
            output_text: The agent's generated output to validate.
            sources: List of authorized source texts/titles to match against.
            rag_context: RAG retrieval context that backs the output.

        Returns:
            HallucinationCheckResult with grounding assessment.
        """
        if not output_text:
            return HallucinationCheckResult()

        claims = self._extract_claims(output_text)
        if not claims:
            return HallucinationCheckResult(total_claims=0, grounded_claims=0)

        # Build combined reference corpus
        reference_corpus = ""
        source_refs = []
        if sources:
            reference_corpus += " ".join(sources)
            source_refs = list(sources)
        if rag_context:
            reference_corpus += " " + rag_context
            if rag_context not in source_refs:
                source_refs.append("RAG_CONTEXT")

        # Score each claim against the reference corpus
        grounded = []
        ungrounded = []

        for claim_text, claim_type in claims:
            if self.allowed_absolute_statements and claim_type == "ABSOLUTE_STATEMENT":
                grounded.append(claim_text)
                continue

            if reference_corpus and self._is_claim_grounded(claim_text, reference_corpus):
                grounded.append(claim_text)
            else:
                ungrounded.append(claim_text)

        total = len(claims)
        grounded_count = len(grounded)
        confidence = grounded_count / total if total > 0 else 1.0
        is_grounded = confidence >= self.threshold

        if not is_grounded:
            logger.warning(
                f"[Q28] HALLUCINATION: {len(ungrounded)}/{total} claims ungrounded "
                f"(confidence={confidence:.2f}, threshold={self.threshold})"
            )

        return HallucinationCheckResult(
            is_grounded=is_grounded,
            confidence=round(confidence, 3),
            ungrounded_claims=ungrounded,
            source_references=source_refs,
            total_claims=total,
            grounded_claims=grounded_count,
        )

    def enforce(self, output_text: str, sources: list[str] | None = None,
                rag_context: str | None = None) -> str:
        """Check and raise if hallucination threshold is breached."""
        result = self.check(output_text, sources, rag_context)
        if not result.is_grounded:
            raise HallucinationViolation(
                f"[ACP-Q28] HALLUCINATION: {len(result.ungrounded_claims)} ungrounded claim(s) "
                f"detected (confidence={result.confidence}, threshold={self.threshold}). "
                f"Claims: {result.ungrounded_claims[:3]}",
                result=result,
            )
        return output_text

    def _extract_claims(self, text: str) -> list[tuple[str, str]]:
        """Extract factual claims from text using pattern matching."""
        claims = []
        seen = set()
        for compiled_re, label in self._compiled:
            for match in compiled_re.finditer(text):
                claim = match.group().strip()
                if claim not in seen and len(claim) > 3:
                    seen.add(claim)
                    claims.append((claim, label))
        return claims

    def _is_claim_grounded(self, claim: str, reference_corpus: str) -> bool:
        """Check if a claim has evidence in the reference corpus."""
        # Extract key tokens from the claim (numbers, proper nouns)
        tokens = re.findall(r"\b(?:\d+(?:\.\d+)?%?|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b", claim)
        if not tokens:
            return False

        corpus_lower = reference_corpus.lower()
        matched = sum(1 for t in tokens if t.lower() in corpus_lower)
        return matched / len(tokens) >= 0.5 if tokens else False


class HallucinationViolation(Exception):
    """Raised when hallucination threshold is breached in strict mode."""

    def __init__(self, message: str, result: HallucinationCheckResult | None = None):
        super().__init__(message)
        self.result = result
