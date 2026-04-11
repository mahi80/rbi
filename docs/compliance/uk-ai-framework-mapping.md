# UK Pro-Innovation AI Framework — ACP Control Mapping

The **UK AI Framework** (DSIT, 2023) takes a principles-based, pro-innovation approach with 5 cross-sector principles enforced by existing regulators (FCA, ICO, Ofcom, CMA, EHRC).

## Mapping Table

| UK Principle | ACP Controls | How ACP Satisfies |
|---|---|---|
| **Safety & Security** | Q1 Loop Prevention, Q8 Data Security, Q23 Red Teaming | Circuit breakers + dead-man switches; zero credential injection; OWASP adversarial testing |
| **Transparency & Explainability** | Q4 Tracing, Q15 Explainability, Q19 User Consent | Full decision trace capture; CoT logging with user-facing summaries; granular consent management |
| **Fairness** | Q14 Fairness, Q7 Decision Quality | Statistical parity across protected groups; business-impact-weighted quality metrics |
| **Accountability & Governance** | Q6 Autonomy Tiers, Q13 Compliance, Q3 Version Control | 3-tier RBAC with approval workflows; multi-framework compliance tracking; prompt version control |
| **Contestability & Redress** | Q6 Autonomy Tiers, Q12 Feedback, Q15 Explainability | Human override capability; feedback collection for contested decisions; decision rationale available |

## UK Regulatory Context

| Regulator | Sector | ACP Relevance |
|---|---|---|
| **FCA** | Financial Services | Consumer Duty, fair treatment, AI disclosure — addressed by Q14 + Q19 + Q15 |
| **ICO** | Data Protection | UK GDPR compliance, DPIA for AI — addressed by Q8 + Q19 + Q4 |
| **EHRC** | Equality | Equality Act compliance, bias prevention — addressed by Q14 |
| **NCSC** | Cybersecurity | AI security guidelines — addressed by Q23 + Q8 |

## Usage

```python
from acp import govern

agent = govern(your_agent, "my-agent", config={
    "compliance": {"frameworks": ["UK_AI_FRAMEWORK"]}
})
```
