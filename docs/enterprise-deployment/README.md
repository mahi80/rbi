# Enterprise Deployment Guide

Everything a customer needs to install, configure, and run ACP on their infrastructure.

## Documents in This Folder

| Document | Audience | What It Covers |
|----------|----------|---------------|
| [Installation Guide](./01-installation.md) | DevOps / IT | 4 install options (pip, Docker, K8s, air-gapped) |
| [Configuration Guide](./02-configuration.md) | DevOps / Admins | All environment variables, .env setup, license activation |
| [Agent Onboarding](./03-agent-onboarding.md) | Developers | How to wrap any agent with ACP, add heartbeat, connect to dashboard |
| [Operations Guide](./04-operations.md) | Platform team | Day-to-day monitoring, troubleshooting, upgrades, backup |
| [Licensing Guide](./05-licensing.md) | Procurement / IT | Tiers, activation, renewal, offline usage, what happens on expiry |

## Quick Start (5 Minutes)

```bash
# 1. Install
pip install acp-sdk

# 2. Configure
cp .env.example .env
# Edit .env: add ACP_LICENSE_KEY + your LLM provider key

# 3. Start dashboard
cd acp-dashboard && python app.py
# Open http://localhost:3000

# 4. Register first agent in the UI
# Click "+ Add Agent" → fill form → Register

# 5. Add ACP to your agent code (5 lines)
from acp import ACPConfig, ACPGuard
config = ACPConfig(agent_name="my-agent", license_key=os.environ["ACP_LICENSE_KEY"])
guard = ACPGuard(config)
guard.pre_tool_call("my_tool", args={...})
guard.post_tool_call("my_tool", result={...}, cost_usd=0.01)
```
