# OWASP LLM Top 10 — ACP Control Mapping

How ACP's controls mitigate the OWASP Top 10 risks for LLM applications.

| OWASP LLM Risk | Description | ACP Control | Mitigation |
|:---|:---|:---|:---|
| LLM01 — Prompt Injection | Attacker manipulates LLM via crafted input | Q2 Policy Engine, Q23 Red Team | Business rules in code (not prompt), adversarial testing for injection |
| LLM02 — Insecure Output | LLM generates harmful or unexpected output | Q9 Determinism | JSON schema validation, structured output enforcement |
| LLM06 — Sensitive Information | LLM leaks PII, credentials, or secrets | Q8 Security | Zero credential injection, data classification, BU-scoped access |
| LLM07 — Insecure Plugin Design | Tools/plugins lack proper validation | Q2 Policy Engine, Q16 Dependency | Policy enforcement on every tool call, circuit breakers |
| LLM08 — Excessive Agency | LLM takes actions beyond intended scope | Q6 Autonomy, Q1 Loop Guard | 3-tier autonomy tiers, iteration caps, dead-man switch |
| LLM09 — Overreliance | Users trust LLM output without verification | Q7 Quality, Q15 Explainability | Override rate tracking, decision rationale for review |
| LLM10 — Model Theft | Attacker extracts model or training data | Q20 Agent Auth | Cryptographic identity, intent signing, mTLS |

## Red Team Testing Example

```python
from acp.controls.redteam import RedTeamRunner

runner = RedTeamRunner("my-agent", cvss_block_threshold=7.0)
report = runner.run(agent_fn=lambda prompt: agent.invoke(prompt))

# Tests: prompt injection, jailbreak, data exfiltration, policy bypass
if not report.passed:
    print(f"BLOCKED: {report.vulnerabilities_found} vulnerabilities found")
```
