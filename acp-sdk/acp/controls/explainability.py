"""Q15: Explainability — CoT logging, feature importance, decision rationale."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("acp.explainability")


@dataclass
class Explanation:
    """A structured explanation for a decision."""

    decision_id: str
    summary: str  # user-facing natural language
    reasoning_steps: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0
    alternatives_considered: list[str] = field(default_factory=list)
    key_factors: dict[str, float] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class ExplainabilityEngine:
    """Generates and stores decision explanations.

    Usage:
        engine = ExplainabilityEngine()
        engine.explain("d1",
            summary="Recommended supplier ABC for PR-1234",
            reasoning_steps=["Checked 5 suppliers", "ABC has lowest cost", "Delivery within SLA"],
            key_factors={"cost": 0.4, "delivery_time": 0.35, "quality_score": 0.25},
        )
    """

    def __init__(self, enable_cot: bool = True, user_facing: bool = True):
        self.enable_cot = enable_cot
        self.user_facing = user_facing
        self._explanations: list[Explanation] = []

    def explain(
        self,
        decision_id: str,
        summary: str,
        reasoning_steps: list[str] | None = None,
        evidence: list[str] | None = None,
        confidence: float = 0.0,
        alternatives: list[str] | None = None,
        key_factors: dict[str, float] | None = None,
    ) -> Explanation:
        """Create and store an explanation."""
        exp = Explanation(
            decision_id=decision_id,
            summary=summary,
            reasoning_steps=reasoning_steps or [],
            evidence=evidence or [],
            confidence=confidence,
            alternatives_considered=alternatives or [],
            key_factors=key_factors or {},
        )
        self._explanations.append(exp)
        if self.enable_cot:
            logger.info(
                f"[Q15] Explanation for {decision_id}: {summary}",
                extra={"event": "control_action", "acp_control_q": "Q15",
                       "acp_decision_id": decision_id,
                       "acp_confidence": confidence if "confidence" in locals() else None},
            )
        return exp

    def get_explanation(self, decision_id: str) -> Explanation | None:
        """Get explanation for a specific decision."""
        for exp in self._explanations:
            if exp.decision_id == decision_id:
                return exp
        return None

    def get_user_summary(self, decision_id: str) -> str:
        """Get user-facing summary for a decision."""
        exp = self.get_explanation(decision_id)
        if not exp:
            return "No explanation available."
        return exp.summary

    def get_all(self) -> list[Explanation]:
        return list(self._explanations)

    def generate_rbi_disclosure(
        self,
        organization: str,
        ai_usage_areas: list[str],
        risk_categories: list[str] | None = None,
        ethical_guidelines: list[str] | None = None,
        opt_out_contact: str = "",
        grievance_contact: str = "",
    ) -> dict[str, Any]:
        """Generate RBI FREE-AI Rec 25 disclosure document.

        Usage:
            engine = ExplainabilityEngine()
            disclosure = engine.generate_rbi_disclosure(
                organization="SBI",
                ai_usage_areas=["Credit Scoring", "Fraud Detection", "Customer Service"],
                risk_categories=["High - Credit Decisions", "Medium - Advisory"],
                opt_out_contact="ai-optout@sbi.co.in",
                grievance_contact="nodal.officer@sbi.co.in",
            )
        """
        default_ethics = [
            "Transparency: Customers will be informed when interacting with AI systems",
            "Fairness: AI decisions are monitored for bias across protected groups",
            "Accountability: Human oversight is maintained for all high-risk AI decisions",
            "Privacy: Customer data is processed with minimum necessary collection",
            "Security: AI systems undergo regular adversarial testing and security assessment",
        ]
        disclosure = {
            "document_type": "RBI FREE-AI Public Disclosure",
            "organization": organization,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
            "sections": {
                "ai_usage_disclosure": {
                    "title": "1. AI Usage in Our Services (Rec 25.1)",
                    "description": f"{organization} employs artificial intelligence in the following areas:",
                    "areas": ai_usage_areas,
                },
                "ai_adoption_areas": {
                    "title": "2. AI Adoption Areas (Rec 25.2)",
                    "areas": ai_usage_areas,
                    "governance": "All AI systems are governed by the ACP Governance Framework with 24 runtime controls",
                },
                "ethical_guidelines": {
                    "title": "3. Ethical AI Guidelines (Rec 25.3)",
                    "principles": ethical_guidelines or default_ethics,
                },
                "risk_disclosure": {
                    "title": "4. AI Risk Disclosure (Rec 25.4)",
                    "categories": risk_categories or ["Risk categories not yet classified"],
                    "mitigation": "Real-time governance controls, human oversight, and circuit breakers are in place",
                },
                "opt_out": {
                    "title": "5. Opt-Out Mechanism (Rec 25.5)",
                    "message": "Customers may opt out of AI-driven decision-making for any service",
                    "contact": opt_out_contact or f"ai-optout@{organization.lower()}.com",
                    "process": "Submit opt-out request via branch, app, or email. Processing within 2 working days.",
                },
                "grievance": {
                    "title": "6. Grievance Redressal (Rec 25.6)",
                    "message": "For complaints about AI-driven decisions, contact our designated Nodal Officer",
                    "contact": grievance_contact or f"nodal.officer@{organization.lower()}.com",
                    "escalation": "Unresolved complaints may be escalated to the RBI Banking Ombudsman",
                },
            },
        }
        logger.info(f"[Q15/Rec25] Generated RBI disclosure for {organization}")
        return disclosure
