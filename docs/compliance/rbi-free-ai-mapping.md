# RBI FREE-AI Framework — ACP Control Mapping

The Reserve Bank of India's **Framework for Responsible and Ethical Enablement of AI (FREE-AI)** contains 26 recommendations and 77 sub-controls governing AI use in regulated financial institutions.

ACP maps 9 key RBI recommendations to its Q1-Q32 active governance controls.

## Mapping Table

| RBI Recommendation | Sub-Controls | ACP Controls | Coverage |
|---|---|---|---|
| **Rec 16** — AI System Governance | 16.1-16.10 | Q1 Loop Prevention, Q2 Policy Engine, Q3 Versioning, Q6 Autonomy Tiers, Q14 Fairness | 73% (6 Full, 2 Partial, 3 Org) |
| **Rec 17** — Product Approval | 17.1-17.10 | Q7 Decision Quality, Q8 Data Security, Q14 Fairness | 40% (1 Full, 3 Partial, 6 Org) |
| **Rec 18** — Consumer Protection | 18.1-18.7 | Q8 Data Security, Q19 User Consent | 29% (0 Full, 2 Partial, 5 Gap) |
| **Rec 19** — Cybersecurity | 19.1-19.9 | Q1 Loop Prevention, Q8 Data Security, Q10 Drift Detection, Q23 Red Teaming | 67% (4 Full, 2 Partial, 3 Gap) |
| **Rec 21** — BCP for AI | 21.1-21.6 | Q1 Loop Prevention, Q12 Human Feedback, Q16 Dependency Mgmt, Q24 Orchestration | 83% (3 Full, 2 Partial, 1 Gap) |
| **Rec 22** — Incident Reporting | 22.1-22.9 | Q4 Tracing | 33% (0 Full, 3 Partial, 6 Gap) |
| **Rec 23** — AI Inventory | 23.1-23.8 | Q3 Versioning, Q16 Dependency Mgmt, Q18 Multi-Tenancy | 50% (1 Full, 3 Partial, 4 Gap) |
| **Rec 24** — AI Audit | 24.1-24.11 | Q4 Tracing, Q13 Compliance, Q23 Red Teaming | 36% (4 Full, 0 Partial, 7 Gap) |
| **Rec 25** — Disclosures | 25.1-25.6 | Q15 Explainability | 33% (0 Full, 2 Partial, 4 Gap) |

**Overall: 49% coverage** (19 Full + 19 Partial out of 77 sub-controls)

## Detailed Sub-Control Mapping

### Rec 16 — AI System Governance (11 sub-controls)

| Sub-Control | RBI Requirement | ACP Control | Coverage | Notes |
|---|---|---|---|---|
| 16.1 | Model Inventory & Documentation | Q3 Version Control | Partial | Tracks versions; full model cards need enrichment |
| 16.2 | Board Oversight Structure | — | Org | Requires organizational setup (template provided) |
| 16.3 | AI Ethics Committee | — | Org | Requires organizational setup (template provided) |
| 16.4 | Ongoing Performance Monitoring | Q1 Loop Prevention | Full | Real-time enforcement of thresholds |
| 16.5 | Bias Detection & Mitigation | Q14 Fairness | Partial | Runtime detection; SHAP/LIME on roadmap |
| 16.6 | Fallback & Override Mechanisms | Q1 Loop Prevention | Full | Circuit breaker auto-triggers fallback |
| 16.7 | Policy-Based Governance | Q2 Policy Engine | Full | 30 pre-loaded policies, code-level enforcement |
| 16.8 | Training Program | — | Org | Requires HR/training process (template provided) |
| 16.9 | Autonomous AI Safeguards | Q1 Loop Prevention | Full | Dead-man switch + iteration caps |
| 16.10 | Human Oversight Controls | Q6 Autonomy Tiers | Full | 3-tier RBAC: Copilot/Supervised/Autonomous |

### Rec 17 — Product Approval (10 sub-controls)

| Sub-Control | RBI Requirement | ACP Control | Coverage | Notes |
|---|---|---|---|---|
| 17.1 | Risk Assessment | — | Gap | Pre-deploy review gate addresses this |
| 17.2 | Fairness & Bias Evaluation | Q14 Fairness | Partial | Runtime bias; pre-deployment eval via Q23 |
| 17.3 | Testing Requirements | Q23 Red Teaming | Partial | CVSS scoring; stress testing to be added |
| 17.4 | Approval Authority | — | Org | Requires organizational process |
| 17.5 | Output Sampling & Back-Testing | Q7 Decision Quality | Partial | Quality metrics tracked; back-testing external |
| 17.6 | Documentation | — | Gap | Addressed by pre-deploy review checklist |
| 17.7 | Cybersecurity in Products | Q8 Data Security | Partial | PII/credential aspects covered |
| 17.8 | Monitoring Plan | — | Gap | Addressed by drift + SLA controls |
| 17.9 | Contingency | — | Gap | Addressed by BCP controls (Q21, Q16) |
| 17.10 | Regulatory Notification | — | Org | Requires organizational process (template provided) |

### Rec 18 — Consumer Protection (7 sub-controls)

| Sub-Control | RBI Requirement | ACP Control | Coverage | Notes |
|---|---|---|---|---|
| 18.1 | AI Interaction Disclosure | Q19 User Consent | Partial | Consent mgmt; disclosure UX via consumer module |
| 18.2 | Complaint Resolution | — | Gap | Consumer protection module addresses this |
| 18.3 | Redress Mechanism | — | Gap | Consumer protection module addresses this |
| 18.4 | Secure & Verifiable Channels | Q8 Data Security | Partial | Data security enforced; channel verification is infra |
| 18.5 | Fair Treatment | — | Gap | Fairness checker extension addresses this |
| 18.6 | Accessibility | — | Gap | Frontend/UX concern |
| 18.7 | Data Privacy in Interactions | — | Gap | Q8 + Q19 partially cover this |

### Rec 19 — Cybersecurity (9 sub-controls)

| Sub-Control | RBI Requirement | ACP Control | Coverage | Notes |
|---|---|---|---|---|
| 19.1 | Threat Identification | Q23 Red Teaming | Full | OWASP LLM Top 10 attack library |
| 19.2 | Vulnerability Assessment | Q23 Red Teaming | Full | CVSS scoring + pre-deploy gate |
| 19.3 | Continuous Security Monitoring | Q10 Drift Detection | Partial | Model drift; full security monitoring broader |
| 19.4 | Data Poisoning Defences | Q8 Data Security | Partial | Scans sensitive data; poisoning detection is model-level |
| 19.5 | Prompt Injection Prevention | Q23 Red Teaming | Full | Built-in prompt injection test suite |
| 19.8 | Kill Switch | Q1 Loop Prevention | Full | Budget + circuit breaker = kill switch |

### Rec 21-25 — BCP, Incidents, Inventory, Audit, Disclosures

See coverage summary table above. These are addressed by the RBI compliance report endpoint (`GET /api/compliance/rbi/report`), process templates, and manual compliance tracker.

## Usage

```python
from acp import govern

# Enable RBI FREE-AI compliance tracking
agent = govern(
    your_agent,
    config={
        "compliance": {
            "frameworks": ["EU_AI_ACT", "GDPR", "RBI_FREE_AI"],
            "high_risk_classification": True
        }
    }
)
```

The ACP Dashboard Compliance page will show a 4th score circle for RBI FREE-AI alongside EU AI Act, GDPR, and OWASP.
