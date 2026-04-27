# GDPR — ACP Control Mapping

How ACP's controls map to GDPR requirements for AI agent data processing.

| GDPR Article | Requirement | ACP Control | How ACP Satisfies It |
|:---|:---|:---|:---|
| Art. 5 — Data Minimization | Process only necessary data | Q8 Security, Q18 Tenant | BU-scoped access, data classification tags |
| Art. 6 — Lawful Processing | Legal basis for processing | Q19 Consent | Granular consent capture per purpose |
| Art. 7 — Consent | Explicit, informed, revocable consent | Q19 Consent | Time-limited, revocable, audit trail |
| Art. 17 — Right to Erasure | Delete personal data on request | Q13 Compliance, Mem0 Memory | `memory.delete_user_data(user_id)`, retention policies |
| Art. 22 — Automated Decision-Making | Right to human review | Q6 Autonomy, Q15 Explainability | TIER_2 human approval, decision rationale |
| Art. 25 — Data Protection by Design | Privacy built into system | Q8 Security, Q20 Agent Auth | Zero credential injection, cryptographic identity |
| Art. 30 — Records of Processing | Maintain processing records | Q4 Tracing | Full audit trail via Langfuse + OTel |

## GDPR Data Erasure Example

```python
from acp.memory.acp_memory import ACPMemory

memory = ACPMemory(business_unit="treasury", retention_days=90)

# User requests data deletion (Art. 17)
deleted = memory.delete_user_data("operator_123")
print(f"Deleted {deleted} records for operator_123")

# Automatic retention: memories auto-expire after 90 days (Art. 5)
```
