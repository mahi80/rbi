# SSO & Enterprise Authentication Integration

How ACP integrates with customer's existing identity systems — SAML, OIDC, LDAP, Active Directory, Okta, Entra ID, and custom SSO.

---

## The Problem

Enterprise customers don't create new logins for every tool. They have:
- **Active Directory / Entra ID** (Microsoft) — 80% of enterprises
- **Okta** — common in tech companies
- **SAML 2.0** — standard for enterprise SSO
- **OIDC** — modern alternative to SAML
- **LDAP** — legacy but still widespread
- **Custom IdP** — some companies have their own identity provider

ACP must plug into their existing system, not force them to create separate accounts.

---

## What ACP Needs from SSO

ACP needs 3 things from the customer's identity system:

| What | Why | Example |
|------|-----|---------|
| **User email** | Identify who is making decisions | `rajesh.kumar@treasury.com` |
| **User groups/roles** | Map to ACP autonomy tiers | `group:procurement_managers` → TIER_2 |
| **Business unit** | Map to ACP tenant isolation | `department:treasury` → BU `treasury` |

---

## Option 1: SAML 2.0 (Most Enterprise Customers)

### How It Works

```
User opens ACP Dashboard
    │
    ├── Dashboard redirects to customer's SAML IdP
    │   (Okta, ADFS, Entra ID, PingFederate, etc.)
    │
    ├── User authenticates with their corporate credentials
    │   (SSO — same login as email, ERP, etc.)
    │
    ├── IdP sends SAML assertion back to ACP Dashboard
    │   Contains: email, groups, department, name
    │
    ├── ACP Dashboard reads the assertion:
    │   email: rajesh.kumar@treasury.com
    │   groups: ["procurement_managers", "tier2_users"]
    │   department: "treasury"
    │
    └── ACP maps:
        email → user identity (audit trail)
        groups → autonomy tier (TIER_1/2/3)
        department → business unit (tenant isolation)
```

### Configuration

```bash
# .env — SAML configuration
ACP_AUTH_METHOD=saml

# Customer's SAML Identity Provider
SAML_IDP_METADATA_URL=https://login.microsoftonline.com/TENANT_ID/federationmetadata/2007-06/federationmetadata.xml
# Or for Okta:
# SAML_IDP_METADATA_URL=https://company.okta.com/app/APP_ID/sso/saml/metadata

# ACP Service Provider settings
SAML_SP_ENTITY_ID=https://acp.customer-domain.com
SAML_SP_ACS_URL=https://acp.customer-domain.com/auth/saml/callback
SAML_SP_SLO_URL=https://acp.customer-domain.com/auth/saml/logout

# Attribute mapping — map SAML attributes to ACP fields
SAML_ATTR_EMAIL=http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress
SAML_ATTR_NAME=http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name
SAML_ATTR_GROUPS=http://schemas.microsoft.com/ws/2008/06/identity/claims/groups
SAML_ATTR_DEPARTMENT=http://schemas.xmlsoap.org/ws/2005/05/identity/claims/department
```

### Group-to-Tier Mapping

```bash
# Map customer's AD groups to ACP autonomy tiers
ACP_TIER_MAPPING_TIER1=Operators,ReadOnly_Users,Viewers
ACP_TIER_MAPPING_TIER2=Managers,Procurement_Team,Supervisors
ACP_TIER_MAPPING_TIER3=CDO,CISO,IT_Admins,Executive_Team

# Map customer's departments to ACP business units
ACP_BU_MAPPING_TREASURY=Treasury_Dept,Aluminium_Division
ACP_BU_MAPPING_MANUFACTURING=Manufacturing_Dept,Cement_Division
ACP_BU_MAPPING_ABCL=ABCL_Dept,Chemicals_Division
```

### What the Customer Configures on Their Side

In their SAML IdP (Okta/Entra ID/ADFS), they add ACP as a Service Provider:

```
Entity ID:        https://acp.customer-domain.com
ACS URL:          https://acp.customer-domain.com/auth/saml/callback
SLO URL:          https://acp.customer-domain.com/auth/saml/logout
Name ID Format:   emailAddress
Attributes to send:
  - email (required)
  - groups (required for tier mapping)
  - department (required for BU mapping)
  - displayName (optional)
```

---

## Option 2: OIDC / OAuth 2.0 (Modern Enterprise)

### Configuration

```bash
# .env — OIDC configuration
ACP_AUTH_METHOD=oidc

# Microsoft Entra ID (Azure AD)
OIDC_ISSUER=https://login.microsoftonline.com/TENANT_ID/v2.0
OIDC_CLIENT_ID=xxxxx
OIDC_CLIENT_SECRET=xxxxx
OIDC_SCOPES=openid email profile groups

# Or Okta
# OIDC_ISSUER=https://company.okta.com
# OIDC_CLIENT_ID=xxxxx
# OIDC_CLIENT_SECRET=xxxxx

# Or Google Workspace
# OIDC_ISSUER=https://accounts.google.com
# OIDC_CLIENT_ID=xxxxx.apps.googleusercontent.com
# OIDC_CLIENT_SECRET=GOCSPX-xxxxx

# Or Auth0
# OIDC_ISSUER=https://company.auth0.com
# OIDC_CLIENT_ID=xxxxx
# OIDC_CLIENT_SECRET=xxxxx

# Or Keycloak (self-hosted)
# OIDC_ISSUER=https://keycloak.customer.com/realms/acp
# OIDC_CLIENT_ID=acp-dashboard
# OIDC_CLIENT_SECRET=xxxxx

# Attribute mapping
OIDC_CLAIM_EMAIL=email
OIDC_CLAIM_GROUPS=groups
OIDC_CLAIM_DEPARTMENT=department
```

---

## Option 3: LDAP / Active Directory (Legacy)

### Configuration

```bash
# .env — LDAP configuration
ACP_AUTH_METHOD=ldap

LDAP_SERVER=ldap://ad.customer.com:389
# Or LDAPS: ldaps://ad.customer.com:636

LDAP_BIND_DN=cn=acp-service,ou=service-accounts,dc=customer,dc=com
LDAP_BIND_PASSWORD=xxxxx
LDAP_BASE_DN=dc=customer,dc=com
LDAP_USER_FILTER=(sAMAccountName={username})
LDAP_GROUP_FILTER=(member={user_dn})

# Attribute mapping
LDAP_ATTR_EMAIL=mail
LDAP_ATTR_NAME=displayName
LDAP_ATTR_GROUPS=memberOf
LDAP_ATTR_DEPARTMENT=department
```

---

## How ACP Maps Identity to Governance

Regardless of which SSO method is used, ACP maps identity to governance the same way:

```
SSO Login
    │
    ├── Extract: email, groups, department
    │
    ├── Map groups → Autonomy Tier:
    │   "Operators" group        → TIER_1 (read-only)
    │   "Procurement_Managers"   → TIER_2 (supervised, needs approval)
    │   "CDO" group              → TIER_3 (autonomous)
    │
    ├── Map department → Business Unit:
    │   "Treasury_Dept"          → tenant: treasury
    │   "Manufacturing_Dept"         → tenant: manufacturing
    │
    ├── Set in ACPGuard:
    │   guard.pre_tool_call("sap_create_po",
    │       args={...},
    │       user_role="manager")  ← from SSO group
    │
    └── Audit trail:
        Every action logged with SSO identity
        "rajesh.kumar@treasury.com (TIER_2) approved PO-2024-001"
```

### Example: SAML Assertion → ACP Governance

```xml
<!-- SAML assertion from customer's IdP -->
<saml:Attribute Name="email">
    <saml:AttributeValue>rajesh.kumar@treasury.com</saml:AttributeValue>
</saml:Attribute>
<saml:Attribute Name="groups">
    <saml:AttributeValue>Procurement_Managers</saml:AttributeValue>
    <saml:AttributeValue>Treasury_Users</saml:AttributeValue>
</saml:Attribute>
<saml:Attribute Name="department">
    <saml:AttributeValue>Treasury_Procurement</saml:AttributeValue>
</saml:Attribute>
```

```python
# ACP reads SAML assertion and maps to governance:
user_email = "rajesh.kumar@treasury.com"
user_groups = ["Procurement_Managers", "Treasury_Users"]
user_dept = "Treasury_Procurement"

# Map to ACP
user_role = "manager"     # Procurement_Managers → TIER_2
business_unit = "treasury" # Treasury_Procurement → treasury

# Every tool call carries this identity
guard.pre_tool_call("sap_create_po",
    args={"supplier": "ABC", "amount": 225000},
    user_role=user_role)  # TIER_2 → needs approval
```

---

## Dashboard Login Flow

### With Customer's SSO

```
Employee opens: https://acp.customer-domain.com
    │
    ├── Redirect to: https://login.microsoftonline.com/TENANT_ID/...
    │   (customer's Entra ID / Okta / ADFS login page)
    │
    ├── Employee enters corporate credentials
    │   (same password as email, ERP, everything else)
    │
    ├── IdP validates → sends SAML/OIDC response
    │
    ├── ACP Dashboard reads identity:
    │   Name: Rajesh Kumar
    │   Email: rajesh.kumar@treasury.com
    │   Role: TIER_2 (from group mapping)
    │   BU: treasury (from department mapping)
    │
    └── Dashboard shows:
        Only treasury agents (BU isolation)
        Approval cards for treasury only
        Can approve TIER_2 actions
        Cannot see manufacturing/abcl agents
```

### Approval Flow with SSO Identity

```
Agent hits TIER_2 action (sap_create_po)
    │
    ├── Approval card appears in dashboard
    │   "sap_create_po — awaiting approval"
    │
    ├── Rajesh Kumar (Procurement_Managers group) logs in via SSO
    │
    ├── Sees approval card (because he's in treasury BU)
    │
    ├── Clicks "Approve"
    │
    ├── Audit log:
    │   "rajesh.kumar@treasury.com (TIER_2, Procurement_Managers)
    │    approved sap_create_po for PO-2024-001 at 2026-04-04 10:30 IST"
    │
    └── Agent continues with full identity trail
```

---

## Supported Identity Providers

| Provider | Protocol | Configuration |
|----------|----------|---------------|
| **Microsoft Entra ID** (Azure AD) | SAML 2.0 or OIDC | Set `OIDC_ISSUER` to `login.microsoftonline.com/TENANT_ID` |
| **Okta** | SAML 2.0 or OIDC | Set `OIDC_ISSUER` to `company.okta.com` |
| **Google Workspace** | OIDC | Set `OIDC_ISSUER` to `accounts.google.com` |
| **PingFederate** | SAML 2.0 | Set `SAML_IDP_METADATA_URL` |
| **ADFS** (on-prem AD) | SAML 2.0 | Set `SAML_IDP_METADATA_URL` to ADFS metadata |
| **Auth0** | OIDC | Set `OIDC_ISSUER` to `company.auth0.com` |
| **Keycloak** (self-hosted) | OIDC | Set `OIDC_ISSUER` to Keycloak realm URL |
| **OneLogin** | SAML 2.0 | Set `SAML_IDP_METADATA_URL` |
| **Active Directory** (legacy) | LDAP | Set `LDAP_SERVER` to AD domain controller |
| **Custom IdP** | SAML 2.0 or OIDC | Any IdP that supports standard protocols |

---

## Multi-Tenant SSO (Multiple BUs, One IdP)

For a conglomerate like ABG with multiple business units sharing one Entra ID:

```bash
# All BUs use same Entra ID tenant
OIDC_ISSUER=https://login.microsoftonline.com/ABG_TENANT_ID/v2.0

# Map AD groups to BUs
ACP_BU_MAPPING_TREASURY=Treasury_All,Treasury_Procurement,Treasury_Maintenance
ACP_BU_MAPPING_MANUFACTURING=Manufacturing_All,Manufacturing_Dispatch,Manufacturing_Quality
ACP_BU_MAPPING_ABCL=ABCL_All,ABCL_Chemicals

# Map AD groups to tiers (cross-BU)
ACP_TIER_MAPPING_TIER1=All_Operators,All_Viewers
ACP_TIER_MAPPING_TIER2=All_Managers,BU_Supervisors
ACP_TIER_MAPPING_TIER3=CDO,CISO,CTO,Board_Members
```

**Result:**
- Treasury employee sees only treasury agents
- Manufacturing manager can approve only manufacturing actions
- CDO sees everything across all BUs
- All via single Entra ID login — no separate ACP accounts

---

## Implementation Checklist

### Customer provides:
- [ ] Identity provider type (SAML/OIDC/LDAP)
- [ ] IdP metadata URL or issuer URL
- [ ] Client ID and secret (for OIDC)
- [ ] Group names that map to TIER_1, TIER_2, TIER_3
- [ ] Department/attribute that maps to business units
- [ ] Test user account for verification

### ACP team configures:
- [ ] Set auth method in `.env` (saml/oidc/ldap)
- [ ] Configure IdP connection details
- [ ] Set group-to-tier mapping
- [ ] Set department-to-BU mapping
- [ ] Register ACP as Service Provider in customer's IdP
- [ ] Test login with customer's test account
- [ ] Verify correct tier and BU assignment
- [ ] Verify approval flow works with SSO identity
- [ ] Verify audit trail shows SSO email
