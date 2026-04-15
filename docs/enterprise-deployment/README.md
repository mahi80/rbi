# Enterprise Deployment Guide

Everything needed to install, configure, and run ACP Governance Platform on your infrastructure.

## Quick Start

```bash
git clone https://github.com/mahi80/AgentControl.git
cd AgentControl/deploy/one-click
./setup.sh
```

Dashboard runs at `https://your-domain:3000` with 50 agents, 32 active controls out of the box.

## Documents

| Document | Audience | What It Covers |
|----------|----------|---------------|
| [Installation Guide](./01-installation.md) | DevOps / IT | Docker Compose, Terraform (Azure/AWS), Helm, PostgreSQL, Redis, Langfuse, Prometheus, Grafana, SSL, SAML/SSO |
| [Configuration Guide](./02-configuration.md) | DevOps / Admins | All environment variables, .env setup, license activation |
| [Agent Onboarding](./03-agent-onboarding.md) | Developers | How to wrap any agent with govern(), scanner, auto-apply |
| [Operations Guide](./04-operations.md) | Platform team | Day-to-day monitoring, troubleshooting, upgrades, backup |
| [Licensing Guide](./05-licensing.md) | Procurement / IT | Embedded PRO (50 agents), Enterprise upgrade, offline usage |
| [Security Guide](./06-security.md) | Security team | Fernet encryption, RBAC, rate limiting, session hardening |
| [Binary Distribution](./07-binary-distribution.md) | DevOps | Cython-compiled SDK, anti-tampering, Nuitka obfuscation |
| [SSO Integration](./08-sso-integration.md) | IT / Security | SAML 2.0, OIDC, Google OAuth, Microsoft Entra ID, role mapping |
