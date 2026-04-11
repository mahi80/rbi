# US NIST AI Risk Management Framework — ACP Control Mapping

The **NIST AI RMF** (AI 100-1) provides a structured approach for managing AI risks across 4 core functions: GOVERN, MAP, MEASURE, MANAGE.

## Mapping Table

| NIST Function | Requirement | ACP Controls | How ACP Satisfies |
|---|---|---|---|
| **GOVERN 1.1** | Legal & Regulatory Compliance | Q13 Compliance, Q2 Policy Engine | Auto-maps controls to 6 regulatory frameworks; code-level policy enforcement |
| **MAP 1.1** | Purpose & Context Documented | Q3 Version Control, Q4 Tracing | Prompt registry with version history; full trace capture for every decision |
| **MAP 2.3** | Bias Identification | Q14 Fairness | Statistical parity monitoring across protected attributes in real-time |
| **MEASURE 2.6** | Bias Testing | Q14 Fairness, Q23 Red Teaming | Automated bias detection + adversarial fairness testing pre-deployment |
| **MEASURE 2.7** | Security Testing | Q23 Red Teaming, Q8 Data Security | OWASP LLM Top 10 attack suite + credential injection prevention |
| **MANAGE 1.3** | Human Oversight | Q6 Autonomy Tiers, Q12 Feedback | 3-tier RBAC (Copilot/Supervised/Autonomous) + RLHF feedback loops |
| **MANAGE 3.1** | Risk Mitigation | Q1 Loop Prevention, Q5 Saga, Q16 Dependency | Circuit breakers, compensating transactions, service dependency management |

## Usage

```python
from acp import govern

agent = govern(your_agent, "my-agent", config={
    "compliance": {"frameworks": ["NIST_AI_RMF"]}
})
```
