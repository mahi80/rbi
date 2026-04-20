# ACP Environment Variables Reference

Complete reference for every environment variable. Used by the dashboard container and SDK.

---

## Required (will fail to start without these)

| Variable | Example | Description |
|---|---|---|
| `ACP_DATABASE_URL` | `postgresql://acp:PASSWORD@host:5432/acp?sslmode=require` | PostgreSQL connection string |
| `ACP_REDIS_URL` | `redis://:PASSWORD@host:6379/0` | Redis connection string (required for heartbeat buffer) |
| `ACP_DASHBOARD_SECRET_KEY` | Random 32-char hex | Session encryption. Generate: `openssl rand -hex 32` |
| `ACP_API_KEY` | Random 32-char hex | Internal API auth. Generate: `openssl rand -hex 32` |
| `ENVIRONMENT` | `production` | Enables strict security (CSRF, secure cookies) |

---

## License (pick one mode)

### Mode A: Embedded PRO (20 agents, no license server)
| Variable | Example | Description |
|---|---|---|
| `ACP_LICENSE_KEY` | *(empty)* | Leave empty to enable embedded PRO |
| `ACP_MAX_AGENTS` | `20` | Caps agent count at 20 |

### Mode B: ENTERPRISE key
| Variable | Example | Description |
|---|---|---|
| `ACP_LICENSE_KEY` | `eyJ2IjoxLCJuIjoiZm5IV2R...` | RSA-signed license key (from `kmsb80@gmail.com`) |
| `ACP_LICENSE_SERVER` | `https://license.acpgovernance.com` | License validation server (default) |

---

## Authentication / SSO

### Google OAuth
| Variable | Example | Description |
|---|---|---|
| `GOOGLE_CLIENT_ID` | `977267...apps.googleusercontent.com` | From Google Cloud Console → OAuth 2.0 Client IDs |
| `GOOGLE_CLIENT_SECRET` | `GOCSPX-...` | Google OAuth client secret |
| `OAUTH_REDIRECT_BASE` | `https://dashboard.yourcompany.com` | Must match Google OAuth authorized redirect URI |

### Microsoft / Azure AD
| Variable | Example | Description |
|---|---|---|
| `MICROSOFT_CLIENT_ID` | `your-app-id` | Azure AD application ID |
| `MICROSOFT_CLIENT_SECRET` | `your-secret` | Azure AD client secret |
| `MICROSOFT_TENANT_ID` | `your-tenant-id` | Azure AD tenant ID (or `common`) |

### SAML 2.0
| Variable | Example | Description |
|---|---|---|
| `SAML_METADATA_URL` | `https://idp.corp/metadata.xml` | IdP metadata endpoint |
| `SAML_ENTITY_ID` | `acp-dashboard` | Service provider identifier |
| `SAML_ACS_URL` | `https://dashboard.../saml/acs` | Assertion consumer service URL |

### OIDC (Okta, Auth0, Keycloak)
| Variable | Example | Description |
|---|---|---|
| `OIDC_CLIENT_ID` | `your-client-id` | OIDC client ID |
| `OIDC_CLIENT_SECRET` | `your-secret` | OIDC secret |
| `OIDC_DISCOVERY_URL` | `https://idp/.well-known/openid-configuration` | OIDC discovery endpoint |

### Role assignment
| Variable | Example | Description |
|---|---|---|
| `ACP_ADMIN_EMAILS` | `admin@company.com,ops@company.com` | Full admin access (comma-separated) |
| `ACP_CIO_EMAILS` | `cio@company.com` | Can de-escalate, approve critical actions |
| `ACP_BU_HEAD_EMAILS` | `lending-head@company.com` | Can approve agents in their BU |
| `ALLOWED_EMAILS` | `@company.com` or `user1@company.com,user2@company.com` | Who can sign in (domain or explicit list) |

---

## Observability

### Langfuse (LLM tracing)
| Variable | Example | Description |
|---|---|---|
| `LANGFUSE_HOST` | `https://cloud.langfuse.com` or `http://langfuse:3000` | Langfuse server |
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-...` | Public key |
| `LANGFUSE_SECRET_KEY` | `sk-lf-...` | Secret key |
| `LANGFUSE_SALT` | Random hex | Required for self-hosted |

### OpenTelemetry
| Variable | Example | Description |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-collector:4317` | OTEL collector endpoint |
| `OTEL_SERVICE_NAME` | `acp-dashboard` | Service identifier |

---

## Heartbeat buffer (Option A scalability)

| Variable | Default | Description |
|---|---|---|
| `ACP_ENABLE_HEARTBEAT_BUFFER` | `false` | Set `true` to buffer heartbeats in Redis (3x DB write reduction) |
| `ACP_HEARTBEAT_FLUSH_SEC` | `30` | Flush interval (seconds) |

Recommended for production: `ACP_ENABLE_HEARTBEAT_BUFFER=true`

---

## Container runtime

| Variable | Default | Description |
|---|---|---|
| `ACP_DASHBOARD_PORT` | `3000` | Dashboard listen port |
| `ACP_WORKERS` | `2` | Uvicorn worker count |
| `ACP_AUTO_REGISTER_AGENTS` | `false` | Auto-create agents on first heartbeat (dev only) |
| `ACP_CORS_ORIGINS` | `*` | Comma-separated allowed origins |

---

## LLM providers (for compliance evaluation)

| Variable | Example | Description |
|---|---|---|
| `ACP_EVAL_LLM_PROVIDER` | `anthropic` / `openai` / `bedrock` / `databricks` | Which LLM evaluates compliance |
| `ACP_EVAL_MODEL` | `claude-sonnet-4-20250514` | Model name |
| `ANTHROPIC_API_KEY` | `sk-ant-...` | If using Anthropic |
| `OPENAI_API_KEY` | `sk-...` | If using OpenAI |
| `AWS_REGION` | `us-east-1` | If using Bedrock |
| `DATABRICKS_HOST` | `https://adb-xxx.azuredatabricks.net` | If using Databricks |
| `DATABRICKS_TOKEN` | `dapi-...` | Databricks access token |

---

## Integration webhooks

| Variable | Example | Description |
|---|---|---|
| `ACP_WEBHOOK_URL` | `https://slack.com/hooks/...` | Webhook for compliance events |
| `ACP_NOTIFICATION_CHANNELS` | `slack,email` | Active notification channels |

---

## SDK-side variables (on your agent machine)

Set these where your agent runs (not the dashboard):

| Variable | Example | Description |
|---|---|---|
| `ACP_AGENT_NAME` | `loan-underwriting-agent` | Agent identifier |
| `ACP_BU` | `Lending` | Business unit |
| `ACP_BUDGET` | `5.0` | Cost budget per task (USD) |
| `ACP_TIER` | `TIER_2` | Autonomy tier (TIER_1/2/3) |
| `ACP_MAX_ITERATIONS` | `15` | Max tool calls per session |
| `ACP_TOKEN_BUDGET` | `50000` | Max tokens per session |
| `ACP_DASHBOARD_URL` | `https://dashboard.yourcompany.com` | Dashboard for heartbeat registration |
| `ACP_LICENSE_KEY` | *(empty for embedded PRO)* | License key if using ENTERPRISE mode |
| `ACP_HEARTBEAT_SEC` | `10` | Heartbeat interval |
| `ACP_ENABLE_ALL_CONTROLS` | `true` | Enable all 32 controls |
| `ACP_DISABLED_CONTROLS` | *(empty)* | Comma-separated Q-numbers to disable (e.g. `Q17,Q12`) |

---

## Example `.env` file (complete)

```bash
# ─────────── Required ───────────
ACP_DATABASE_URL=postgresql://acp:RANDOMPW@postgres.internal:5432/acp?sslmode=require
ACP_REDIS_URL=redis://:REDISPW@redis.internal:6379/0
ACP_DASHBOARD_SECRET_KEY=a1b2c3d4e5f6...  # openssl rand -hex 32
ACP_API_KEY=x1y2z3a4b5c6...               # openssl rand -hex 32
ENVIRONMENT=production

# ─────────── License (Option A: Embedded PRO) ───────────
ACP_MAX_AGENTS=20
# ACP_LICENSE_KEY=  (leave empty for embedded PRO)

# ─────────── Auth (Google OAuth example) ───────────
GOOGLE_CLIENT_ID=977267690160-xxxxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxxx
OAUTH_REDIRECT_BASE=https://dashboard.yourcompany.com
ACP_ADMIN_EMAILS=admin@yourcompany.com
ALLOWED_EMAILS=@yourcompany.com

# ─────────── Observability ───────────
LANGFUSE_HOST=http://langfuse:3000
LANGFUSE_PUBLIC_KEY=pk-lf-xxxxxx
LANGFUSE_SECRET_KEY=sk-lf-xxxxxx

# ─────────── Scalability (recommended) ───────────
ACP_ENABLE_HEARTBEAT_BUFFER=true
ACP_HEARTBEAT_FLUSH_SEC=30

# ─────────── Runtime ───────────
ACP_DASHBOARD_PORT=3000
ACP_WORKERS=2
ACP_CORS_ORIGINS=https://dashboard.yourcompany.com
```
