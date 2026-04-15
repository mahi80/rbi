# EU AI Act — ACP Control Mapping

How ACP's 32 active controls map to EU AI Act requirements for high-risk AI systems.

| EU AI Act Article | Requirement | ACP Control | How ACP Satisfies It |
|:---|:---|:---|:---|
| Art. 9 — Risk Management | Continuous risk identification and mitigation | Q1 Loop Guard, Q5 Saga, Q16 Dependency, Q23 Red Team | Loop prevention, partial failure handling, circuit breakers, adversarial testing |
| Art. 10 — Data Governance | Data quality, relevance, representativeness | Q8 Security, Q18 Tenant, Q19 Consent | BU-scoped data access, data classification, user consent management |
| Art. 11 — Technical Documentation | System description, design, monitoring | Q3 Versioning, Q4 Tracing, Q13 Compliance | Prompt registry, full trace capture, compliance mapping docs |
| Art. 12 — Record-Keeping | Automatic logging of events | Q4 Tracing, Q7 Quality, Q12 Feedback | Langfuse traces, decision quality logs, human feedback records |
| Art. 13 — Transparency | Users informed about AI interaction | Q15 Explainability, Q19 Consent | Decision rationale in natural language, consent capture |
| Art. 14 — Human Oversight | Ability to understand and override AI | Q6 Autonomy, Q12 Feedback | 3-tier autonomy (TIER_2 requires approval), human override capture |
| Art. 15 — Accuracy, Robustness | Appropriate accuracy, resilience to errors | Q7 Quality, Q10 Drift, Q14 Fairness, Q23 Red Team | Business-impact scoring, drift detection, bias monitoring, adversarial testing |

## Compliance Score

Use `ComplianceTracker` to track your score programmatically:

```python
from acp.controls.compliance import ComplianceTracker, ComplianceConfig

tracker = ComplianceTracker(ComplianceConfig(frameworks=["EU_AI_ACT"]))
tracker.mark_compliant("EU_AI_ACT", "Article 14 - Human Oversight", evidence="TIER_2 enabled")

score = tracker.get_compliance_score("EU_AI_ACT")  # 0-100
gaps = tracker.get_gaps()  # What's still missing
```
