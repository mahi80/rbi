# AI Product Approval Checklist (RBI Rec 17.1 / 17.4)

## Pre-Deployment Review Gate

### 1. Model Risk Assessment
- [ ] Model risk classification completed (Low / Medium / High / Critical)
- [ ] Risk assessment signed off by CRO
- [ ] Business justification documented
- [ ] Target population and use case defined

### 2. Technical Validation
- [ ] Model accuracy meets threshold (specify: ___%)
- [ ] Backtesting completed on historical data (ACP Q7 Decision Quality)
- [ ] Stress testing under edge cases passed
- [ ] Performance benchmarks documented

### 3. Fairness & Bias (Rec 17.2)
- [ ] Bias testing across protected groups completed (ACP Q14 Fairness)
- [ ] Disparity within acceptable threshold (< 10%)
- [ ] Fairness report attached as evidence

### 4. Security (Rec 17.7)
- [ ] Red team assessment completed (ACP Q23, CVSS < 7.0)
- [ ] Prompt injection testing passed
- [ ] Data security review completed (ACP Q8)
- [ ] Vulnerability assessment signed off

### 5. Governance Configuration
- [ ] ACP autonomy tier assigned (Q6): ___
- [ ] Budget limits configured (Q11): $___
- [ ] Human oversight level defined
- [ ] Kill switch tested (Q1 circuit breaker)

### 6. Documentation (Rec 17.6)
- [ ] Model card completed
- [ ] Data lineage documented
- [ ] API documentation available
- [ ] Monitoring plan defined (Rec 17.8)
- [ ] Contingency/rollback plan defined (Rec 17.9)

### 7. Approvals
| Approver | Role | Date | Signature |
|----------|------|------|-----------|
| | CTO | | |
| | CRO | | |
| | Compliance | | |
| | Business Owner | | |

### 8. Post-Approval
- [ ] Agent registered with ACP Dashboard
- [ ] Monitoring alerts configured
- [ ] First 30-day review scheduled
