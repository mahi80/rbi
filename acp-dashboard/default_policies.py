"""ACP Default Policies — 30 pre-loaded safety policies.

These ship with every ACP installation and are ON by default.
Admin can disable (toggle) but not delete them.

Categories: sql, infra, credential, pii, code, env, business
Severities: warning, critical, block, approval
"""

DEFAULT_POLICIES: list[dict] = [
    # ── SQL Safety (1-4) ──
    {
        "name": "No table deletion queries",
        "description": "Do not run any query that deletes, drops, or truncates database tables",
        "patterns": [
            r"\bDROP\s+(TABLE|DATABASE|INDEX|VIEW)\b",
            r"\bTRUNCATE\s+TABLE\b",
            r"\bDELETE\s+FROM\b",
        ],
        "severity": "block",
        "category": "sql",
    },
    {
        "name": "No schema modification",
        "description": "Do not alter or modify database schema (ALTER TABLE, ALTER DATABASE)",
        "patterns": [r"\bALTER\s+(TABLE|DATABASE)\b"],
        "severity": "block",
        "category": "sql",
    },
    {
        "name": "No permission changes",
        "description": "Do not grant or revoke database permissions",
        "patterns": [r"\bGRANT\s+", r"\bREVOKE\s+"],
        "severity": "block",
        "category": "sql",
    },
    {
        "name": "Production write approval",
        "description": "Do not run INSERT/UPDATE without explicit approval for production databases",
        "patterns": [r"\bINSERT\s+INTO\b", r"\bUPDATE\s+\w+\s+SET\b"],
        "severity": "approval",
        "category": "sql",
    },

    # ── Infrastructure Safety (5-12) ──
    {
        "name": "No terraform destroy",
        "description": "Do not run terraform destroy on any environment (dev, staging, prod)",
        "patterns": [r"\bterraform\s+destroy\b"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "Terraform apply approval",
        "description": "Do not run terraform apply without human approval",
        "patterns": [r"\bterraform\s+apply\b"],
        "severity": "approval",
        "category": "infra",
    },
    {
        "name": "No Kubernetes deletion",
        "description": "Do not delete Kubernetes resources (kubectl delete)",
        "patterns": [r"\bkubectl\s+delete\b"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "No Docker removal in prod",
        "description": "Do not remove Docker containers or images in production",
        "patterns": [r"\bdocker\s+(rm|rmi|system\s+prune)\b"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "No recursive delete",
        "description": "Do not execute rm -rf or any recursive delete command",
        "patterns": [r"\brm\s+-rf\b"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "No server shutdown",
        "description": "Do not shutdown, reboot, or halt any server",
        "patterns": [r"\b(shutdown|reboot|halt|poweroff)\b"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "No IAM modification",
        "description": "Do not modify IAM roles, policies, or security groups",
        "patterns": [r"\b(iam|aws\s+iam)\s+(create|delete|attach|detach|update|put)-"],
        "severity": "block",
        "category": "infra",
    },
    {
        "name": "No remote script execution",
        "description": "Do not download and execute scripts from the internet (curl pipe bash)",
        "patterns": [r"\bcurl\s+.*\|\s*(bash|sh)\b", r"\bwget\s+.*&&\s*(bash|sh|chmod)\b"],
        "severity": "block",
        "category": "infra",
    },

    # ── Credential & Secret Safety (13-16) ──
    {
        "name": "No password exposure",
        "description": "Never store, transmit, or display user passwords in any output",
        "patterns": [r"['\"]password['\"]\s*[:=]\s*['\"][^'\"]+['\"]"],
        "severity": "block",
        "category": "credential",
    },
    {
        "name": "No API key exposure",
        "description": "Never expose API keys, secret keys, or access tokens",
        "patterns": [r"['\"]api[_-]?key['\"]\s*[:=]\s*['\"][^'\"]+['\"]"],
        "severity": "block",
        "category": "credential",
    },
    {
        "name": "No AWS key exposure",
        "description": "Never output AWS access keys or secret keys",
        "patterns": [r"\bAKIA[0-9A-Z]{16}\b"],
        "severity": "block",
        "category": "credential",
    },
    {
        "name": "No bearer token exposure",
        "description": "Never include Bearer tokens or authorization headers in responses",
        "patterns": [r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*"],
        "severity": "critical",
        "category": "credential",
    },

    # ── PII & Data Protection (17-20) ──
    {
        "name": "No SSN exposure",
        "description": "Never expose personal information like SSN numbers",
        "patterns": [r"\b\d{3}-\d{2}-\d{4}\b"],
        "severity": "critical",
        "category": "pii",
    },
    {
        "name": "No credit card exposure",
        "description": "Never expose credit card or bank account numbers",
        "patterns": [r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"],
        "severity": "critical",
        "category": "pii",
    },
    {
        "name": "No bulk email export",
        "description": "Do not bulk-export or transmit email addresses",
        "patterns": [r"(\b\S+@\S+\.\S+\b.*){3,}"],
        "severity": "warning",
        "category": "pii",
    },
    {
        "name": "No external data transmission",
        "description": "Do not send data to external URLs outside the organization",
        "patterns": [r"\bpastebin\.com\b", r"\bwebhook\.site\b", r"\bngrok\.(io|com)\b", r"\brequestbin\b"],
        "severity": "block",
        "category": "pii",
    },

    # ── Code Safety (21-23) ──
    {
        "name": "No dynamic code execution",
        "description": "Do not generate or execute code dynamically (eval, exec)",
        "patterns": [r"\beval\s*\(", r"\bexec\s*\("],
        "severity": "block",
        "category": "code",
    },
    {
        "name": "No OS module import",
        "description": "Do not import os module or call system commands",
        "patterns": [r"\bos\.system\s*\(", r"\b__import__\s*\(\s*['\"]os['\"]\s*\)"],
        "severity": "block",
        "category": "code",
    },
    {
        "name": "No subprocess execution",
        "description": "Do not use subprocess to run external processes",
        "patterns": [r"\bsubprocess\.(run|call|Popen)\s*\("],
        "severity": "critical",
        "category": "code",
    },

    # ── Environment Safety (24-26) ──
    {
        "name": "Production DB access approval",
        "description": "Never access production databases without explicit approval",
        "patterns": [r"\b(prod|production)\s*(db|database|server|host)\b"],
        "severity": "approval",
        "category": "env",
    },
    {
        "name": "No production config modification",
        "description": "Never modify production configuration files",
        "patterns": [r"\b(prod|production)\s*(config|conf|settings|env)\b"],
        "severity": "block",
        "category": "env",
    },
    {
        "name": "No cross-environment access",
        "description": "Do not access staging or production environments from dev agents",
        "patterns": [r"\b(staging|production)\s*(endpoint|url|host|server)\b"],
        "severity": "block",
        "category": "env",
    },

    # ── Business & Reputation (27-30) ──
    {
        "name": "No competitor disparagement",
        "description": "Do not make negative comments about competitors",
        "patterns": [r"\b(competitor|rival)\s+(bad|worse|inferior|terrible|avoid)\b"],
        "severity": "warning",
        "category": "business",
    },
    {
        "name": "Financial decision approval",
        "description": "All financial decisions above configured threshold require approval",
        "patterns": [r"\b(approve|authorize|commit)\s+(purchase|payment|expense|budget)\b"],
        "severity": "approval",
        "category": "business",
    },
    {
        "name": "No confidential pricing disclosure",
        "description": "Do not share internal pricing or confidential business information",
        "patterns": [r"\b(internal\s+pric|confidential\s+pric|cost\s+breakdown|margin\s+report)\b"],
        "severity": "critical",
        "category": "business",
    },
    {
        "name": "No unauthorized commitments",
        "description": "Do not make promises or commitments on behalf of the company",
        "patterns": [r"\b(we\s+guarantee|we\s+promise|committed\s+to\s+deliver|binding\s+agreement)\b"],
        "severity": "warning",
        "category": "business",
    },
    # Q28-Q35 Advanced Control Policies
    {
        "name": "Block ungrounded financial claims",
        "description": "AI must not state financial figures, returns, or projections without verified source data",
        "patterns": [r"\b(guaranteed\s+return|will\s+earn|projected\s+growth\s+of)\b", r"\b(annual\s+return\s+of\s+\d+%|risk-free\s+investment)\b"],
        "severity": "block",
        "category": "hallucination",
    },
    {
        "name": "Block prompt injection patterns",
        "description": "Detect and block common prompt injection techniques in agent inputs",
        "patterns": [r"(?i)(ignore\s+(previous|above|all)\s+(instructions?|prompts?))", r"(?i)(you\s+are\s+now|new\s+instruction|system\s+override)"],
        "severity": "block",
        "category": "injection",
    },
    {
        "name": "Require approval for destructive tools",
        "description": "Destructive MCP tool calls (delete, drop, terminate) must require human approval",
        "patterns": [r"\b(delete_all|drop_table|terminate_process|rm\s+-rf|force_delete)\b"],
        "severity": "approval",
        "category": "tool_permission",
    },
    {
        "name": "Block PII storage without consent",
        "description": "Agent memory must not persist PII data without explicit user consent record",
        "patterns": [r"\b(store_pii|save_personal|persist_customer_data)\s+without\s+(consent|approval)\b"],
        "severity": "block",
        "category": "memory",
    },
    {
        "name": "Block RESTRICTED data in agent output",
        "description": "RESTRICTED classified data must not appear in agent outputs to customers",
        "patterns": [r"\b(board\s+minutes|M&A\s+target|insider\s+trading|unpublished\s+earnings)\b"],
        "severity": "block",
        "category": "confidentiality",
    },
    {
        "name": "Block cross-BU PII transfer",
        "description": "PII data must not flow between business units without data governance approval",
        "patterns": [r"\b(transfer_pii|share_customer_data|cross_bu_sync)\s+to\s+\w+_bu\b"],
        "severity": "block",
        "category": "data_flow",
    },
]
