"""Q13: Regulatory Compliance — EU AI Act, GDPR, OWASP, RBI FREE-AI, NIST AI RMF, UK AI mapping.

Maps ACP controls to regulatory requirements and tracks compliance status.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import ComplianceConfig

logger = logging.getLogger("acp.compliance")

# Mapping of ACP controls to regulatory frameworks
COMPLIANCE_MAP: dict[str, dict[str, list[str]]] = {
    "EU_AI_ACT": {
        "Article 9 - Risk Management": ["Q1", "Q5", "Q16", "Q23"],
        "Article 10 - Data Governance": ["Q8", "Q18", "Q19"],
        "Article 11 - Technical Documentation": ["Q3", "Q4", "Q13"],
        "Article 12 - Record-keeping": ["Q4", "Q7", "Q12"],
        "Article 13 - Transparency": ["Q15", "Q19"],
        "Article 14 - Human Oversight": ["Q6", "Q12"],
        "Article 15 - Accuracy & Robustness": ["Q7", "Q10", "Q14", "Q23"],
    },
    "GDPR": {
        "Article 5 - Data Minimization": ["Q8", "Q18"],
        "Article 6 - Lawful Processing": ["Q19"],
        "Article 7 - Consent": ["Q19"],
        "Article 17 - Right to Erasure": ["Q13"],
        "Article 22 - Automated Decision-Making": ["Q6", "Q15"],
        "Article 25 - Data Protection by Design": ["Q8", "Q20"],
        "Article 30 - Records of Processing": ["Q4"],
    },
    "OWASP_LLM_TOP_10": {
        "LLM01 - Prompt Injection": ["Q2", "Q23"],
        "LLM02 - Insecure Output Handling": ["Q9"],
        "LLM06 - Sensitive Information": ["Q8"],
        "LLM07 - Insecure Plugin Design": ["Q2", "Q16"],
        "LLM08 - Excessive Agency": ["Q6", "Q1"],
        "LLM09 - Overreliance": ["Q7", "Q15"],
        "LLM10 - Model Theft": ["Q20"],
    },
    "RBI_FREE_AI": {
        "Rec 16 - AI System Governance": ["Q1", "Q2", "Q3", "Q6", "Q14"],
        "Rec 17 - Product Approval": ["Q7", "Q8", "Q14"],
        "Rec 18 - Consumer Protection": ["Q8", "Q19"],
        "Rec 19 - Cybersecurity": ["Q1", "Q8", "Q10", "Q23"],
        "Rec 21 - BCP for AI": ["Q1", "Q12", "Q16", "Q24"],
        "Rec 22 - Incident Reporting": ["Q4"],
        "Rec 23 - AI Inventory": ["Q3", "Q16", "Q18"],
        "Rec 24 - AI Audit": ["Q4", "Q13", "Q23"],
        "Rec 25 - Disclosures": ["Q15"],
    },
    "NIST_AI_RMF": {
        "GOVERN 1.1 - Legal & Regulatory": ["Q13", "Q2"],
        "MAP 1.1 - Purpose Documented": ["Q3", "Q4"],
        "MAP 2.3 - Bias Identification": ["Q14"],
        "MEASURE 2.6 - Bias Testing": ["Q14", "Q23"],
        "MEASURE 2.7 - Security Testing": ["Q23", "Q8"],
        "MANAGE 1.3 - Human Oversight": ["Q6", "Q12"],
        "MANAGE 3.1 - Mitigation": ["Q1", "Q5", "Q16"],
    },
    "UK_AI_FRAMEWORK": {
        "Safety & Security": ["Q1", "Q8", "Q23"],
        "Transparency & Explainability": ["Q4", "Q15", "Q19"],
        "Fairness": ["Q14", "Q7"],
        "Accountability & Governance": ["Q6", "Q13", "Q3"],
        "Contestability & Redress": ["Q6", "Q12", "Q15"],
    },
}


@dataclass
class ComplianceCheck:
    """Result of a compliance check."""

    framework: str
    requirement: str
    acp_controls: list[str]
    status: str  # compliant, partial, non_compliant, not_assessed
    evidence: str = ""
    checked_at: float = field(default_factory=time.time)


class ComplianceTracker:
    """Tracks regulatory compliance status across frameworks.

    Usage:
        tracker = ComplianceTracker(config)
        tracker.mark_compliant("EU_AI_ACT", "Article 14 - Human Oversight", evidence="TIER_2 enabled")

        report = tracker.get_report()
        score = tracker.get_compliance_score("EU_AI_ACT")
    """

    def __init__(self, config: ComplianceConfig):
        self.config = config
        self._checks: dict[str, dict[str, ComplianceCheck]] = {}
        self._init_checks()

    def _init_checks(self) -> None:
        for framework in self.config.frameworks:
            if framework in COMPLIANCE_MAP:
                self._checks[framework] = {}
                for req, controls in COMPLIANCE_MAP[framework].items():
                    self._checks[framework][req] = ComplianceCheck(
                        framework=framework,
                        requirement=req,
                        acp_controls=controls,
                        status="not_assessed",
                    )

    def mark_compliant(
        self, framework: str, requirement: str, evidence: str = ""
    ) -> None:
        """Mark a requirement as compliant."""
        if framework in self._checks and requirement in self._checks[framework]:
            check = self._checks[framework][requirement]
            check.status = "compliant"
            check.evidence = evidence
            check.checked_at = time.time()

    def mark_non_compliant(
        self, framework: str, requirement: str, evidence: str = ""
    ) -> None:
        """Mark a requirement as non-compliant."""
        if framework in self._checks and requirement in self._checks[framework]:
            check = self._checks[framework][requirement]
            check.status = "non_compliant"
            check.evidence = evidence
            check.checked_at = time.time()
            logger.warning(
                f"[Q13] NON-COMPLIANT: {framework} / {requirement}",
                extra={"event": "control_fired", "acp_control_q": "Q13",
                       "acp_framework": framework, "acp_requirement": requirement},
            )

    def get_compliance_score(self, framework: str) -> float:
        """Get compliance score (0-100) for a framework."""
        if framework not in self._checks:
            return 0.0
        checks = self._checks[framework]
        if not checks:
            return 0.0
        compliant = sum(1 for c in checks.values() if c.status == "compliant")
        return compliant / len(checks) * 100

    def get_report(self) -> dict[str, Any]:
        """Generate full compliance report."""
        report: dict[str, Any] = {}
        for framework, checks in self._checks.items():
            report[framework] = {
                "score": self.get_compliance_score(framework),
                "total_requirements": len(checks),
                "compliant": sum(1 for c in checks.values() if c.status == "compliant"),
                "non_compliant": sum(1 for c in checks.values() if c.status == "non_compliant"),
                "not_assessed": sum(1 for c in checks.values() if c.status == "not_assessed"),
                "requirements": {
                    req: {"status": c.status, "controls": c.acp_controls}
                    for req, c in checks.items()
                },
            }
        return report

    def get_gaps(self) -> list[dict[str, str]]:
        """Get list of non-compliant or unassessed requirements."""
        gaps = []
        for framework, checks in self._checks.items():
            for req, check in checks.items():
                if check.status in ("non_compliant", "not_assessed"):
                    gaps.append({
                        "framework": framework,
                        "requirement": req,
                        "status": check.status,
                        "controls": ", ".join(check.acp_controls),
                    })
        return gaps
