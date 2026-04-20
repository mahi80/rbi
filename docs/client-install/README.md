# ACP Governance Platform — Client Installation Guide

> **Version**: 0.4.0 | **Target**: 20 agents, unlimited lifetime (PRO tier)
> **Audience**: DevOps / Platform engineers installing ACP in a client environment

---

## What you're installing

| Component | What it does | Resources |
|---|---|---|
| **ACP Dashboard** | Web UI + API for governance. Approves agents, shows audit, manages controls | Docker image `acpgovernance/acp:latest` |
| **PostgreSQL 16** | Agent state, audit log, traces, approvals, policies | Managed DB (recommended) or container |
| **Redis 7** | Heartbeat buffer (Option A scalability), session cache | Managed cache or container |
| **ACP SDK** | Python package that wraps your agents with `govern()` — 32 controls | Binary wheel (Cython-compiled `.so` files) |

---

## Pick your deployment target

| Cloud / Environment | Guide | Recommended for |
|---|---|---|
| **AWS** | [aws.md](aws.md) | Teams already on AWS. Uses EC2/ECS + RDS + ElastiCache + ALB |
| **Azure** | [azure.md](azure.md) | Teams on Azure. Uses VM / Container Apps + PostgreSQL Flex + Azure Cache for Redis |
| **GCP** | [gcp.md](gcp.md) | Teams on GCP. Uses Compute Engine / Cloud Run + Cloud SQL + Memorystore |
| **On-prem / Air-gap** | [on-prem.md](on-prem.md) | Banking, defense, regulated workloads with no internet. Bare-metal Docker |

Each guide takes **45-90 minutes end-to-end** for a DevOps engineer with cloud admin access.

---

## Prerequisites (all clouds)

| Thing | AWS | Azure | GCP | On-prem |
|---|---|---|---|---|
| CLI tool | `aws` v2 | `az` v2.50+ | `gcloud` | `docker` |
| Compute quota | 2 vCPU, 4GB | 2 vCPU, 4GB | 2 vCPU, 4GB | 2 vCPU, 4GB |
| Disk | 30GB | 30GB | 30GB | 30GB |
| DB storage | 32GB | 32GB | 32GB | 32GB |
| Outbound internet | Optional | Optional | Optional | Not required |
| Domain (optional) | yourcompany.com | yourcompany.com | yourcompany.com | Internal DNS |

**License:** You get a 20-agent unlimited-lifetime PRO license. See [20-agent-license.md](20-agent-license.md).

---

## Install order (any cloud)

```
1. IAM / Service Account     ─┐
2. Network (VPC + firewall)   ├── ~15 min (one-time)
3. PostgreSQL (managed)       │
4. Redis (managed)           ─┘
5. Compute (VM / container)  ─┐
6. SSL certificate            ├── ~20 min
7. Load balancer             ─┘
8. Deploy Docker image       ─┐
9. Activate license           ├── ~10 min
10. Verify /health            │
11. Onboard first agent      ─┘
```

**Terraform alternative:** Each guide has a one-command Terraform path that provisions steps 1-7. Then you deploy the Docker image (step 8).

---

## Getting the binary + Docker image

### Option A — You received a delivery package (USB/SFTP)

```
acp-delivery-v0.4.0-CLIENT.tar.gz
├── acp-dashboard.tar         # Docker image (gzipped)
├── acp-sdk-binary.whl        # Python wheel with Cython .so files
├── license-CLIENT.txt        # Your 20-agent license key (optional)
└── README.md                 # This guide
```

Load the Docker image:
```bash
docker load < acp-dashboard.tar
```

Install the SDK:
```bash
pip install acp-sdk-binary.whl
```

### Option B — Pull from registry (if you have access)

```bash
docker pull acpgovernance/acp:latest
pip install acp-sdk  # from your private PyPI
```

---

## Reference docs (deep dives)

- **[env-vars.md](env-vars.md)** — Every environment variable explained
- **[20-agent-license.md](20-agent-license.md)** — License activation (embedded PRO vs ENTERPRISE key)
- **[troubleshooting.md](troubleshooting.md)** — Common errors and fixes
- **[`../enterprise-deployment/`](../enterprise-deployment/)** — Deeper architecture, SSO, security hardening
- **[`../../deploy/terraform/`](../../deploy/terraform/)** — Terraform modules for each cloud

---

## Support

- License questions: `kmsb80@gmail.com`
- Installation issues: See [troubleshooting.md](troubleshooting.md) first, then email
- Security disclosures: Email directly (don't post publicly)
