# OAuth Setup — Google & Microsoft Authentication

ACP Dashboard supports Google and Microsoft SSO. This guide walks you through setting up both.

---

## Google OAuth Setup

### Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Click **Select a project** > **New Project**
3. Name it `acp-dashboard` and click **Create**

### Step 2: Configure OAuth Consent Screen

1. Go to **APIs & Services** > **OAuth consent screen**
2. Select **External** (or Internal for Google Workspace orgs)
3. Fill in:
   - App name: `ACP Dashboard`
   - User support email: your email
   - Authorized domains: your domain (or leave empty for localhost)
   - Developer contact: your email
4. Click **Save and Continue**
5. Add scopes: `openid`, `email`, `profile`
6. Click **Save and Continue** through the remaining steps

### Step 3: Create OAuth Credentials

1. Go to **APIs & Services** > **Credentials**
2. Click **Create Credentials** > **OAuth client ID**
3. Application type: **Web application**
4. Name: `ACP Dashboard`
5. Add **Authorized redirect URIs**:
   - Development: `http://localhost:3000/auth/google/callback`
   - Production: `https://your-domain.com/auth/google/callback`
6. Click **Create**
7. Copy the **Client ID** and **Client Secret**

### Step 4: Set Environment Variables

```bash
GOOGLE_CLIENT_ID=123456789-abcdefg.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-your-secret-here
OAUTH_REDIRECT_BASE=http://localhost:3000
```

---

## Microsoft Entra ID (Azure AD) Setup

### Step 1: Register an Application

1. Go to [Azure Portal](https://portal.azure.com/) > **Microsoft Entra ID** (formerly Azure Active Directory)
2. Click **App registrations** > **New registration**
3. Fill in:
   - Name: `ACP Dashboard`
   - Supported account types: Choose one:
     - **Single tenant**: Only your organization (use your tenant ID)
     - **Multitenant**: Any Azure AD organization
     - **Multitenant + personal**: Any org + personal Microsoft accounts
   - Redirect URI: **Web** > `http://localhost:3000/auth/microsoft/callback`
4. Click **Register**
5. Copy the **Application (client) ID** and **Directory (tenant) ID**

### Step 2: Create a Client Secret

1. In your app registration, go to **Certificates & secrets**
2. Click **New client secret**
3. Description: `ACP Dashboard Secret`
4. Expiry: Choose (recommended: 24 months)
5. Click **Add**
6. Copy the **Value** immediately (you cannot see it again)

### Step 3: Configure API Permissions

1. Go to **API permissions** > **Add a permission**
2. Select **Microsoft Graph** > **Delegated permissions**
3. Add:
   - `openid`
   - `email`
   - `profile`
4. Click **Grant admin consent** (if you are an admin)

### Step 4: Add Redirect URIs (Production)

1. Go to **Authentication** > **Platform configurations**
2. Under **Web**, add your production redirect URI:
   - `https://your-domain.com/auth/microsoft/callback`

### Step 5: Set Environment Variables

```bash
MICROSOFT_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
MICROSOFT_CLIENT_SECRET=your-secret-value-here
MICROSOFT_TENANT_ID=your-tenant-id-here
# Use "common" for multitenant, or your specific tenant ID for single tenant
OAUTH_REDIRECT_BASE=http://localhost:3000
```

---

## Running the Dashboard

### Without OAuth (Local Development)

No setup needed. The dashboard works without any OAuth configuration:

```bash
cd acp-dashboard
pip install -r requirements.txt
python app.py
# Open http://localhost:3000 — auto-logs in as "Local User"
```

### With OAuth

1. Copy `.env.example` to `.env` in the project root
2. Fill in your Google and/or Microsoft credentials
3. Run:

```bash
cd acp-dashboard
pip install -r requirements.txt
python app.py
# Open http://localhost:3000 — shows login page with SSO buttons
```

---

## Callback URLs Reference

Configure these redirect URIs in your OAuth provider:

| Provider | Development | Production |
|----------|-------------|------------|
| Google | `http://localhost:3000/auth/google/callback` | `https://your-domain.com/auth/google/callback` |
| Microsoft | `http://localhost:3000/auth/microsoft/callback` | `https://your-domain.com/auth/microsoft/callback` |

---

## Troubleshooting

### "redirect_uri_mismatch" Error
The redirect URI in your OAuth provider must exactly match `OAUTH_REDIRECT_BASE` + `/auth/{provider}/callback`. Check for trailing slashes and http vs https.

### "access_denied" Error
For Google: Make sure the OAuth consent screen is published (not in testing mode) or add your email as a test user.
For Microsoft: Make sure admin consent is granted for the API permissions.

### Dashboard shows "Continue as Local User" instead of SSO
The `GOOGLE_CLIENT_ID` or `MICROSOFT_CLIENT_ID` environment variable is not set. Check your `.env` file.

### Session expires immediately
Set `ACP_DASHBOARD_SECRET_KEY` to a stable value in `.env`. If it changes on restart, all sessions are invalidated.
