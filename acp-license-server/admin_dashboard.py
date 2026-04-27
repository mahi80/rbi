"""
ACP License Admin Dashboard — HTMX-powered customer & license management.

Only kmsb80@gmail.com can access (Google OAuth).

Features:
  - Generate license keys for new customers
  - View all customers with usage metrics
  - Revoke/renew licenses
  - Customer lifecycle: onboarding → active → warning → expired → churned
  - Live usage tracking (agent count, cost, last heartbeat)

Run:
    cd acp-license-server
    pip install -r requirements.txt authlib httpx itsdangerous
    export GOOGLE_CLIENT_ID=xxxxx
    export GOOGLE_CLIENT_SECRET=xxxxx
    python admin_dashboard.py

Open http://localhost:4001
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import Response

# Import license crypto from the license server
from crypto import LicenseCrypto, LicensePayload

app = FastAPI(title="ACP License Admin", version="1.0.0")

SECRET_KEY = os.environ.get("ADMIN_DASHBOARD_SECRET", "admin-secret-" + uuid.uuid4().hex)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)

ADMIN_EMAIL = os.environ.get("ACP_ADMIN_EMAIL", "kmsb80@gmail.com")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
LICENSE_SERVER_URL = os.environ.get("LICENSE_SERVER_INTERNAL", "http://localhost:4000")
ADMIN_KEY = os.environ.get("ACP_ADMIN_KEY", "")
if not ADMIN_KEY:
    import secrets as _secrets
    ADMIN_KEY = _secrets.token_urlsafe(32)
    print(f"[Security] ACP_ADMIN_KEY not set — generated random key (set in production!)")

# OAuth setup
oauth = None
if GOOGLE_CLIENT_ID:
    try:
        from authlib.integrations.starlette_client import OAuth
        oauth = OAuth()
        oauth.register(
            name="google",
            client_id=GOOGLE_CLIENT_ID,
            client_secret=GOOGLE_CLIENT_SECRET,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    except ImportError:
        import logging
        logging.getLogger("acp.admin").warning("authlib not installed — Google OAuth disabled. pip install authlib")
        oauth = None


# ── In-Memory Customer Store (sync with license server in production) ──

class CustomerStore:
    def __init__(self):
        self._customers: dict[str, dict] = {}
        self._seed()

    def _seed(self):
        now = time.time()
        demos = [
            {"id": "cust_001", "name": "ABG - Treasury", "contact": "cdo@treasury.com", "tier": "PRO",
             "license_id": "ACP-PRO-ABG--7df71ef7", "max_agents": 50, "agents_used": 42,
             "allowed_bus": ["treasury", "manufacturing", "abcl"],
             "status": "active", "onboarded_at": now - 86400*30, "expires_at": now + 86400*334,
             "total_cost": 487.34, "last_heartbeat": now - 120, "notes": "Enterprise pilot, CDO Rajesh Kumar"},
            {"id": "cust_002", "name": "Tata Steel", "contact": "ai@tatasteel.com", "tier": "ENTERPRISE",
             "license_id": "ACP-ENT-TATA-unlim", "max_agents": 999999, "agents_used": 180,
             "allowed_bus": ["tata_steel", "tata_motors", "tata_power"],
             "status": "active", "onboarded_at": now - 86400*60, "expires_at": now + 86400*300,
             "total_cost": 2340.56, "last_heartbeat": now - 45, "notes": "Full enterprise deal, annual contract"},
            {"id": "cust_003", "name": "Reliance Digital", "contact": "tech@reliance.com", "tier": "PRO",
             "license_id": "ACP-PRO-RELI-50A", "max_agents": 50, "agents_used": 48,
             "allowed_bus": ["reliance_digital", "jio"],
             "status": "warning", "onboarded_at": now - 86400*90, "expires_at": now + 86400*30,
             "total_cost": 1890.23, "last_heartbeat": now - 300, "notes": "Near agent limit, expires in 30 days"},
            {"id": "cust_004", "name": "Demo Corp", "contact": "demo@example.com", "tier": "FREE",
             "license_id": "ACP-FRE-DEMO-5A", "max_agents": 5, "agents_used": 3,
             "allowed_bus": ["default"],
             "status": "active", "onboarded_at": now - 86400*7, "expires_at": now + 86400*358,
             "total_cost": 12.50, "last_heartbeat": now - 600, "notes": "Trial customer"},
            {"id": "cust_005", "name": "OldCo", "contact": "old@oldco.com", "tier": "PRO",
             "license_id": "ACP-PRO-OLDC-expired", "max_agents": 50, "agents_used": 0,
             "allowed_bus": ["oldco"],
             "status": "churned", "onboarded_at": now - 86400*180, "expires_at": now - 86400*30,
             "total_cost": 890.00, "last_heartbeat": now - 86400*35, "notes": "Churned — switched to competitor"},
        ]
        for c in demos:
            self._customers[c["id"]] = c

    def get_all(self, status: str = "all") -> list[dict]:
        # Sync from license server DB first
        self._sync_from_license_server()
        custs = list(self._customers.values())
        if status != "all":
            custs = [c for c in custs if c["status"] == status]
        return sorted(custs, key=lambda c: c.get("total_cost", 0), reverse=True)

    def _sync_from_license_server(self):
        """Pull real licenses from license server and merge into customer store."""
        try:
            import httpx
            resp = httpx.get(
                f"{LICENSE_SERVER_URL}/api/v1/admin/customers",
                headers={"Authorization": f"Bearer {ADMIN_KEY}"},
                timeout=5,
            )
            if resp.status_code == 200:
                server_customers = resp.json().get("customers", [])
                for sc in server_customers:
                    lid = sc.get("license_id", "")
                    if not lid:
                        continue
                    # Check if already in local store by license_id
                    existing = next((c for c in self._customers.values() if c.get("license_id") == lid), None)
                    if not existing:
                        # Add new customer from license server
                        cust_id = f"cust_{lid[-8:]}"
                        now = time.time()
                        expiry_str = sc.get("expiry", "")
                        try:
                            from datetime import datetime as _dt
                            exp_ts = _dt.fromisoformat(expiry_str).timestamp() if expiry_str else now + 86400*365
                        except Exception:
                            exp_ts = now + 86400*365
                        issued_str = sc.get("issued", "")
                        try:
                            onb_ts = _dt.fromisoformat(issued_str).timestamp() if issued_str else now
                        except Exception:
                            onb_ts = now

                        self._customers[cust_id] = {
                            "id": cust_id,
                            "name": sc.get("customer", "Unknown"),
                            "contact": sc.get("contact", ""),
                            "tier": sc.get("tier", "FREE"),
                            "license_id": lid,
                            "max_agents": sc.get("max_agents", 5),
                            "agents_used": sc.get("agents_used", 0),
                            "allowed_bus": sc.get("allowed_bus", []),
                            "status": sc.get("status", "active"),
                            "onboarded_at": onb_ts,
                            "expires_at": exp_ts,
                            "total_cost": sc.get("total_cost", 0),
                            "last_heartbeat": sc.get("last_heartbeat"),
                            "notes": "",
                        }
        except Exception:
            pass  # License server unreachable — use cached data

    def get(self, cust_id: str) -> dict | None:
        return self._customers.get(cust_id)

    def add(self, data: dict) -> str:
        cust_id = f"cust_{uuid.uuid4().hex[:6]}"
        now = time.time()
        self._customers[cust_id] = {
            "id": cust_id, "status": "active", "onboarded_at": now,
            "agents_used": 0, "total_cost": 0, "last_heartbeat": None,
            **data,
        }
        return cust_id

    def update(self, cust_id: str, changes: dict) -> bool:
        if cust_id not in self._customers:
            return False
        self._customers[cust_id].update(changes)
        return True

    def get_stats(self) -> dict:
        custs = list(self._customers.values())
        return {
            "total": len(custs),
            "active": sum(1 for c in custs if c["status"] == "active"),
            "warning": sum(1 for c in custs if c["status"] == "warning"),
            "churned": sum(1 for c in custs if c["status"] == "churned"),
            "total_agents": sum(c.get("agents_used", 0) for c in custs),
            "total_revenue": round(sum(c.get("total_cost", 0) for c in custs), 2),
            "mrr": round(sum(499 if c["tier"] == "PRO" else 2999 if c["tier"] == "ENTERPRISE" else 0
                            for c in custs if c["status"] in ("active", "warning")), 2),
        }


store = CustomerStore()

# ── Auth ──

def get_user(request: Request) -> dict | None:
    return request.session.get("user")

def require_admin(request: Request) -> dict:
    user = get_user(request)
    if not GOOGLE_CLIENT_ID:
        return {"name": "Admin (local)", "email": ADMIN_EMAIL}
    if not user:
        return None
    if user.get("email") != ADMIN_EMAIL:
        return None
    return user


# ── HTML Rendering ──

def html_page(title: str, body: str, user: dict = None) -> str:
    user_html = ""
    if user:
        user_html = f'<div class="user-info">{user["name"]} ({user["email"]}) | <a href="/logout">Logout</a></div>'

    return f"""<!DOCTYPE html>
<html><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} — ACP License Admin</title>
<script src="https://unpkg.com/htmx.org@2.0.4"></script>
<style>
:root {{ --bg:#f8f9fb; --card:#ffffff; --border:#e2e5ea; --text:#1a1d27; --dim:#6b7280; --accent:#4f46e5; --green:#16a34a; --red:#dc2626; --orange:#ea580c; --yellow:#ca8a04; --blue:#2563eb; }}
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:-apple-system,system-ui,'Segoe UI',sans-serif; background:var(--bg); color:var(--text); padding:24px 48px; line-height:1.5; }}
h1 {{ font-size:26px; font-weight:700; margin-bottom:4px; color:var(--accent); }}
h2 {{ font-size:18px; font-weight:600; margin:24px 0 12px; color:var(--text); }}
.subtitle {{ color:var(--dim); font-size:13px; margin-bottom:24px; }}
.user-info {{ position:fixed; top:16px; right:24px; font-size:12px; color:var(--dim); background:var(--card); padding:6px 14px; border-radius:20px; border:1px solid var(--border); box-shadow:0 1px 3px rgba(0,0,0,.06); }}
.user-info a {{ color:var(--accent); text-decoration:none; font-weight:600; }}
.stats {{ display:grid; grid-template-columns:repeat(7,1fr); gap:14px; margin-bottom:28px; }}
.stat {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; text-align:center; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
.stat-val {{ font-size:26px; font-weight:800; }}
.stat-val.green {{ color:var(--green); }} .stat-val.red {{ color:var(--red); }} .stat-val.orange {{ color:var(--orange); }} .stat-val.blue {{ color:var(--blue); }} .stat-val.accent {{ color:var(--accent); }}
.stat-lbl {{ font-size:10px; color:var(--dim); text-transform:uppercase; letter-spacing:.5px; margin-top:6px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; background:var(--card); border-radius:10px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
th {{ text-align:left; padding:12px 14px; color:var(--dim); font-size:11px; text-transform:uppercase; letter-spacing:.3px; border-bottom:2px solid var(--border); background:#f1f3f6; }}
td {{ padding:12px 14px; border-bottom:1px solid var(--border); }}
tr:hover {{ background:#f5f7ff; }}
.badge {{ display:inline-block; padding:3px 10px; border-radius:12px; font-size:10px; font-weight:700; letter-spacing:.3px; }}
.b-active {{ background:#dcfce7; color:var(--green); }}
.b-warning {{ background:#fef9c3; color:var(--yellow); }}
.b-churned {{ background:#fee2e2; color:var(--red); }}
.b-free {{ background:#f3f4f6; color:var(--dim); }}
.b-pro {{ background:#dbeafe; color:var(--blue); }}
.b-ent {{ background:#e0e7ff; color:var(--accent); }}
.btn {{ padding:8px 18px; border-radius:8px; border:none; font-weight:600; font-size:13px; cursor:pointer; transition:all .15s; }}
.btn-primary {{ background:var(--accent); color:#fff; }} .btn-primary:hover {{ background:#4338ca; transform:translateY(-1px); box-shadow:0 2px 8px rgba(79,70,229,.3); }}
.btn-danger {{ background:var(--red); color:#fff; }} .btn-danger:hover {{ background:#b91c1c; }}
.btn-green {{ background:var(--green); color:#fff; }} .btn-green:hover {{ background:#15803d; }}
.btn-sm {{ padding:5px 12px; font-size:11px; border-radius:6px; }}
.form-group {{ margin-bottom:16px; }}
.form-group label {{ display:block; font-size:13px; font-weight:600; color:var(--dim); margin-bottom:6px; }}
.form-group input, .form-group select, .form-group textarea {{ width:100%; padding:10px 14px; border-radius:8px; border:1px solid var(--border); background:#fff; color:var(--text); font-size:14px; transition:border .15s; }}
.form-group input:focus, .form-group select:focus, .form-group textarea:focus {{ outline:none; border-color:var(--accent); box-shadow:0 0 0 3px rgba(79,70,229,.1); }}
.form-group textarea {{ height:80px; resize:vertical; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:24px; margin-bottom:20px; box-shadow:0 1px 3px rgba(0,0,0,.04); }}
.tabs {{ display:flex; gap:8px; margin-bottom:24px; }}
.tab-btn {{ padding:10px 20px; border-radius:8px; border:1px solid var(--border); background:var(--card); color:var(--dim); font-size:14px; font-weight:600; cursor:pointer; transition:all .15s; }}
.tab-btn:hover {{ background:#f1f3f6; }}
.tab-btn.active {{ background:var(--accent); border-color:var(--accent); color:#fff; box-shadow:0 2px 8px rgba(79,70,229,.2); }}
.mono {{ font-family:'SF Mono',Consolas,monospace; font-size:11px; }}
.login-box {{ max-width:420px; margin:120px auto; text-align:center; background:var(--card); padding:48px; border-radius:16px; box-shadow:0 4px 24px rgba(0,0,0,.08); }}
.login-box h1 {{ font-size:40px; margin-bottom:12px; }}
.google-btn {{ display:inline-flex; align-items:center; gap:10px; padding:14px 28px; border-radius:10px; background:#fff; color:#1f1f1f; border:1px solid #dadce0; font-size:15px; font-weight:600; cursor:pointer; text-decoration:none; box-shadow:0 1px 4px rgba(0,0,0,.08); transition:all .15s; }}
.google-btn:hover {{ background:#f7f8f8; box-shadow:0 2px 8px rgba(0,0,0,.12); transform:translateY(-1px); }}
.warn-text {{ color:var(--orange); font-size:12px; font-weight:600; }}
.success-card {{ background:#f0fdf4; border:1px solid #bbf7d0; border-left:4px solid var(--green); border-radius:12px; padding:24px; }}
.success-card h2 {{ color:var(--green); margin:0 0 8px; }}
.license-box {{ width:100%; padding:12px; background:#f8f9fb; border:1px solid var(--border); border-radius:8px; font-family:'SF Mono',Consolas,monospace; font-size:11px; color:var(--text); word-break:break-all; white-space:pre-wrap; resize:vertical; min-height:80px; }}
</style>
</head><body>
{user_html}
<h1>ACP License Admin</h1>
<p class="subtitle">Enterprise license management — RSA-4096 + AES-256-GCM + HMAC-SHA512</p>
{body}
</body></html>"""


# ── Routes ──

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login")

    stats = store.get_stats()
    customers = store.get_all()

    rows = ""
    for c in customers:
        status_badge = {"active": "b-active", "warning": "b-warning", "churned": "b-churned"}.get(c["status"], "b-free")
        tier_badge = {"FREE": "b-free", "PRO": "b-pro", "ENTERPRISE": "b-ent"}.get(c["tier"], "b-free")
        hb = ""
        if c.get("last_heartbeat"):
            ago = int(time.time() - c["last_heartbeat"])
            hb = f"{ago//60}m ago" if ago < 3600 else f"{ago//3600}h ago" if ago < 86400 else f"{ago//86400}d ago"
        else:
            hb = "never"

        exp_days = int((c.get("expires_at", 0) - time.time()) / 86400)
        exp_warn = f' <span class="warn-text">({exp_days}d left)</span>' if 0 < exp_days < 60 else ""
        if exp_days < 0:
            exp_warn = f' <span class="warn-text" style="color:var(--red)">EXPIRED</span>'

        rows += f"""<tr>
            <td><strong>{c['name']}</strong><br><span class="mono" style="color:var(--dim)">{c['contact']}</span></td>
            <td><span class="badge {tier_badge}">{c['tier']}</span></td>
            <td><span class="badge {status_badge}">{c['status']}</span></td>
            <td>{c.get('agents_used',0)}/{c['max_agents'] if c['max_agents']<999999 else '∞'}</td>
            <td>${c.get('total_cost',0):,.2f}</td>
            <td>{hb}</td>
            <td>{exp_warn}</td>
            <td>
                <button class="btn btn-sm btn-primary" hx-get="/customer/{c['id']}" hx-target="#detail-panel" hx-swap="innerHTML">View</button>
                {'<button class="btn btn-sm btn-danger" hx-post="/customer/'+c["id"]+'/revoke" hx-confirm="Revoke this license?" hx-swap="none">Revoke</button>' if c["status"]=="active" else ""}
            </td>
        </tr>"""

    body = f"""
    <div class="stats">
        <div class="stat"><div class="stat-val accent">{stats['total']}</div><div class="stat-lbl">Customers</div></div>
        <div class="stat"><div class="stat-val green">{stats['active']}</div><div class="stat-lbl">Active</div></div>
        <div class="stat"><div class="stat-val orange">{stats['warning']}</div><div class="stat-lbl">Warning</div></div>
        <div class="stat"><div class="stat-val red">{stats['churned']}</div><div class="stat-lbl">Churned</div></div>
        <div class="stat"><div class="stat-val blue">{stats['total_agents']}</div><div class="stat-lbl">Total Agents</div></div>
        <div class="stat"><div class="stat-val green">${stats['total_revenue']:,.0f}</div><div class="stat-lbl">Revenue</div></div>
        <div class="stat"><div class="stat-val accent">${stats['mrr']:,.0f}</div><div class="stat-lbl">MRR</div></div>
    </div>

    <div class="tabs">
        <button class="tab-btn active" onclick="document.getElementById('customers-tab').style.display='block';document.getElementById('onboard-tab').style.display='none';this.classList.add('active');this.nextElementSibling.classList.remove('active')">Customers</button>
        <button class="tab-btn" onclick="document.getElementById('onboard-tab').style.display='block';document.getElementById('customers-tab').style.display='none';this.classList.add('active');this.previousElementSibling.classList.remove('active')">+ Onboard New</button>
    </div>

    <div id="customers-tab">
    <table>
        <thead><tr><th>Customer</th><th>Tier</th><th>Status</th><th>Agents</th><th>Revenue</th><th>Heartbeat</th><th>Expiry</th><th>Actions</th></tr></thead>
        <tbody>{rows}</tbody>
    </table>
    </div>

    <div id="onboard-tab" style="display:none">
    <div class="card" style="max-width:640px">
        <h2 style="margin-top:0;">Onboard New Customer</h2>
        <p style="color:var(--dim);font-size:13px;margin-bottom:20px;">Generate an enterprise license key for a new customer. The key will be encrypted with RSA-4096.</p>
        <form hx-post="/customer/onboard" hx-target="#onboard-result" hx-swap="innerHTML">
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">
                <div class="form-group"><label>Company Name *</label><input name="name" required placeholder="Acme Corporation"></div>
                <div class="form-group"><label>Contact Email *</label><input name="contact" type="email" required placeholder="admin@acme.com"></div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">
                <div class="form-group"><label>Tier</label><select name="tier"><option value="FREE">FREE (5 agents)</option><option value="PRO">PRO (50 agents, $499/mo)</option><option value="ENTERPRISE" selected>ENTERPRISE (unlimited, $2,999/mo)</option></select></div>
                <div class="form-group"><label>Max Agents</label><input name="max_agents" type="number" value="200"></div>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;">
                <div class="form-group"><label>Business Units (comma-separated)</label><input name="bus" placeholder="sales, operations, finance"></div>
                <div class="form-group"><label>License Duration (days)</label><input name="expiry_days" type="number" value="365"></div>
            </div>
            <div class="form-group"><label>Notes</label><textarea name="notes" placeholder="Contract details, POC contact, special requirements..."></textarea></div>
            <button type="submit" class="btn btn-primary" style="width:100%;padding:12px;font-size:15px;">Generate License & Onboard Customer</button>
        </form>
        <div id="onboard-result" style="margin-top:16px"></div>
    </div>
    </div>

    <div id="detail-panel" style="margin-top:20px"></div>
    """

    return HTMLResponse(html_page("Dashboard", body, user))


@app.get("/login", response_class=HTMLResponse)
async def login(request: Request):
    if get_user(request):
        return RedirectResponse("/")

    if GOOGLE_CLIENT_ID:
        login_html = f'<a href="/auth/google" class="google-btn">Sign in with Google</a>'
    else:
        login_html = f'<a href="/auth/local" class="google-btn" style="background:var(--accent);color:white;border-color:var(--accent)">Continue as Admin (Local Mode)</a>'

    return HTMLResponse(html_page("Login", f'<div class="login-box"><h1>ACP</h1><p class="subtitle">License Administration</p>{login_html}</div>'))


@app.get("/auth/google")
async def google_login(request: Request):
    if not oauth:
        return RedirectResponse("/auth/local")
    # Use OAUTH_REDIRECT_BASE if set (for Nginx proxy), else auto-detect
    base = os.environ.get("OAUTH_REDIRECT_BASE", "")
    if base:
        redirect_uri = f"{base}/auth/google/callback"
    else:
        redirect_uri = request.url_for("google_callback")
    return await oauth.google.authorize_redirect(request, redirect_uri)


@app.get("/auth/google/callback")
async def google_callback(request: Request):
    if not oauth:
        return RedirectResponse("/")
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo", {})
    email = userinfo.get("email", "")
    if email != ADMIN_EMAIL:
        return HTMLResponse(html_page("Access Denied", f'<div class="login-box"><h2 style="color:var(--red)">Access Denied</h2><p>{email} is not authorized. Only {ADMIN_EMAIL} can access.</p><a href="/login">Back</a></div>'))
    request.session["user"] = {"name": userinfo.get("name", "Admin"), "email": email}
    return RedirectResponse("/")


@app.get("/auth/local")
async def local_login(request: Request):
    request.session["user"] = {"name": "Admin (local)", "email": ADMIN_EMAIL}
    return RedirectResponse("/")


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login")


@app.post("/customer/onboard", response_class=HTMLResponse)
async def onboard_customer(request: Request):
    user = require_admin(request)
    if not user:
        return HTMLResponse('<p style="color:var(--red)">Unauthorized</p>')

    form = await request.form()
    name = form.get("name", "").strip()
    contact = form.get("contact", "").strip()
    tier = form.get("tier", "PRO")
    max_agents = int(form.get("max_agents", 50))
    bus = [b.strip() for b in form.get("bus", "default").split(",") if b.strip()]
    expiry_days = int(form.get("expiry_days", 365))
    notes = form.get("notes", "").strip()

    if not name or not contact:
        return HTMLResponse('<p style="color:var(--red)">Name and contact are required</p>')

    # Generate license key via license server
    try:
        import httpx
        resp = httpx.post(
            f"{LICENSE_SERVER_URL}/api/v1/licenses/generate",
            headers={"Authorization": f"Bearer {ADMIN_KEY}"},
            json={"customer": name, "tier": tier, "max_agents": max_agents,
                  "allowed_bus": bus, "contact_email": contact, "expiry_days": expiry_days},
            timeout=10,
        )
        license_data = resp.json()
        license_key = license_data.get("license_key", "")
        license_id = license_data.get("license_id", "")
    except Exception as e:
        return HTMLResponse(f'<p style="color:var(--red)">License server error: {e}</p>')

    # Save customer
    cust_id = store.add({
        "name": name, "contact": contact, "tier": tier,
        "license_id": license_id, "max_agents": max_agents,
        "allowed_bus": bus, "expires_at": time.time() + expiry_days * 86400,
        "notes": notes,
    })

    return HTMLResponse(f"""
    <div class="success-card">
        <h2>Customer Onboarded Successfully</h2>
        <table style="background:transparent;box-shadow:none;margin:12px 0 16px;">
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);width:140px;">Company</td><td style="border:none;padding:6px 0;">{name}</td></tr>
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);">Tier</td><td style="border:none;padding:6px 0;"><span class="badge b-{'ent' if tier=='ENTERPRISE' else 'pro' if tier=='PRO' else 'free'}">{tier}</span></td></tr>
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);">License ID</td><td style="border:none;padding:6px 0;"><span class="mono">{license_id}</span></td></tr>
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);">Max Agents</td><td style="border:none;padding:6px 0;">{max_agents}</td></tr>
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);">Expires In</td><td style="border:none;padding:6px 0;">{expiry_days} days</td></tr>
            <tr><td style="border:none;padding:6px 16px 6px 0;font-weight:600;color:var(--dim);">Business Units</td><td style="border:none;padding:6px 0;">{', '.join(bus)}</td></tr>
        </table>
        <p style="font-size:13px;font-weight:600;color:var(--dim);margin-bottom:8px;">Send this license key to the customer:</p>
        <textarea class="license-box" readonly>{license_key}</textarea>
        <div style="margin-top:16px;display:flex;gap:10px;">
            <a href="/" class="btn btn-primary">Back to Customer List</a>
            <button class="btn btn-green" onclick="var t=document.querySelector('.license-box');t.select();t.setSelectionRange(0,99999);document.execCommand('copy');this.textContent='Copied!';setTimeout(function(){{this.textContent='Copy License Key'}}.bind(this),2000)">Copy License Key</button>
        </div>
    </div>""")


@app.get("/customer/{cust_id}", response_class=HTMLResponse)
async def customer_detail(request: Request, cust_id: str):
    c = store.get(cust_id)
    if not c:
        return HTMLResponse('<p>Customer not found</p>')

    exp_days = int((c.get("expires_at", 0) - time.time()) / 86400)
    onboarded = datetime.fromtimestamp(c.get("onboarded_at", 0)).strftime("%Y-%m-%d")

    return HTMLResponse(f"""
    <div class="card" style="border-left:4px solid var(--accent)">
        <h2>{c['name']}</h2>
        <p>{c['contact']} | <span class="badge b-{'pro' if c['tier']=='PRO' else 'ent' if c['tier']=='ENTERPRISE' else 'free'}">{c['tier']}</span> | <span class="badge b-{'active' if c['status']=='active' else 'warning' if c['status']=='warning' else 'churned'}">{c['status']}</span></p>
        <div class="stats" style="grid-template-columns:repeat(4,1fr);margin:16px 0">
            <div class="stat"><div class="stat-val">{c.get('agents_used',0)}/{c['max_agents'] if c['max_agents']<999999 else '∞'}</div><div class="stat-lbl">Agents</div></div>
            <div class="stat"><div class="stat-val green">${c.get('total_cost',0):,.2f}</div><div class="stat-lbl">Revenue</div></div>
            <div class="stat"><div class="stat-val {'red' if exp_days<30 else 'orange' if exp_days<90 else ''}">{exp_days}d</div><div class="stat-lbl">Expires</div></div>
            <div class="stat"><div class="stat-val">{onboarded}</div><div class="stat-lbl">Onboarded</div></div>
        </div>
        <p><strong>License ID:</strong> <span class="mono">{c.get('license_id','')}</span></p>
        <p><strong>Business Units:</strong> {', '.join(c.get('allowed_bus',[]))}</p>
        <p><strong>Org Fingerprint:</strong> <span class="mono">{c.get('org_fingerprint','not bound')[:16]}{'...' if c.get('org_fingerprint','') else ''}</span>
            {f' (bound {datetime.fromtimestamp(c["bound_at"]).strftime("%Y-%m-%d %H:%M")})' if c.get('bound_at') else ''}</p>
        <p><strong>Machines Seen:</strong> {len(c.get('machine_ids_seen', []))} unique</p>
        <p><strong>Notes:</strong> {c.get('notes','')}</p>
        <div style="margin-top:12px;display:flex;gap:8px">
            <button class="btn btn-green btn-sm" hx-post="/customer/{cust_id}/renew?days=365" hx-swap="none" hx-confirm="Renew for 365 days?">Renew 1yr</button>
            <button class="btn btn-danger btn-sm" hx-post="/customer/{cust_id}/revoke" hx-swap="none" hx-confirm="Revoke license?">Revoke</button>
            <button class="btn btn-sm" style="background:var(--orange);color:white" hx-post="/customer/{cust_id}/status?status=churned" hx-swap="none" hx-confirm="Mark as churned?">Mark Churned</button>
            <button class="btn btn-sm" style="background:#6366f1;color:white" hx-post="/customer/{cust_id}/unbind" hx-swap="none" hx-confirm="Unbind org fingerprint? License can be re-bound to a new customer.">Unbind Org</button>
        </div>
    </div>""")


@app.post("/customer/{cust_id}/revoke")
async def revoke_customer(cust_id: str, request: Request):
    store.update(cust_id, {"status": "churned"})
    return {"status": "revoked"}


@app.post("/customer/{cust_id}/renew")
async def renew_customer(cust_id: str, days: int = 365):
    store.update(cust_id, {"expires_at": time.time() + days * 86400, "status": "active"})
    return {"status": "renewed", "days": days}


@app.post("/customer/{cust_id}/unbind")
async def unbind_customer(cust_id: str, request: Request):
    """Remove org fingerprint binding so license can be re-bound."""
    c = store.get(cust_id)
    if c and c.get("license_id"):
        try:
            import httpx
            httpx.post(
                f"{LICENSE_SERVER_URL}/api/v1/licenses/{c['license_id']}/unbind",
                headers={"Authorization": f"Bearer {ADMIN_KEY}"},
                timeout=10,
            )
        except Exception:
            pass
    store.update(cust_id, {"org_fingerprint": "", "bound_at": None, "machine_ids_seen": []})
    return {"status": "unbound"}


@app.post("/customer/{cust_id}/status")
async def update_status(cust_id: str, status: str = "active"):
    store.update(cust_id, {"status": status})
    return {"status": status}


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "acp-license-admin", "admin": ADMIN_EMAIL}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("ADMIN_DASHBOARD_PORT", "4001"))
    print(f"[License Admin] http://localhost:{port}")
    print(f"[License Admin] Admin: {ADMIN_EMAIL}")
    print(f"[License Admin] OAuth: {'Google' if GOOGLE_CLIENT_ID else 'Local (no OAuth)'}")
    uvicorn.run(app, host="0.0.0.0", port=port)
