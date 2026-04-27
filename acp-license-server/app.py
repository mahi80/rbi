"""ACP License Server — Enterprise SaaS licensing microservice.

RSA-4096 + AES-256-GCM + HMAC-SHA512 encrypted license keys.

Run:
    cd acp-license-server
    pip install -r requirements.txt
    export ACP_LICENSE_SECRET="your-super-secret-key-change-this"
    export ACP_ADMIN_KEY="admin-api-key-for-generating-licenses"
    python app.py

Server: http://localhost:4000
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from crypto import LicenseCrypto, LicensePayload, get_machine_id

logger = logging.getLogger("acp.license")

app = FastAPI(title="ACP License Server", version="1.0.0")

ADMIN_KEY = os.environ.get("ACP_ADMIN_KEY", "")
if not ADMIN_KEY:
    import secrets as _secrets
    ADMIN_KEY = _secrets.token_urlsafe(32)
    logger.warning(f"[Security] ACP_ADMIN_KEY not set — generated random key (set in production!): {ADMIN_KEY[:8]}...")

# ── Key Management ──────────────────────────────────────

KEYS_DIR = os.path.join(os.path.dirname(__file__), "keys")
os.makedirs(KEYS_DIR, exist_ok=True)

PRIVATE_KEY_PATH = os.path.join(KEYS_DIR, "private.pem")
PUBLIC_KEY_PATH = os.path.join(KEYS_DIR, "public.pem")

if not os.path.exists(PRIVATE_KEY_PATH):
    print("[License Server] Generating RSA-4096 key pair (one-time)...")
    priv, pub = LicenseCrypto.generate_key_pair()
    with open(PRIVATE_KEY_PATH, "wb") as f: f.write(priv)
    with open(PUBLIC_KEY_PATH, "wb") as f: f.write(pub)
    print(f"[License Server] Keys saved to {KEYS_DIR}/")

with open(PRIVATE_KEY_PATH, "rb") as f: private_pem = f.read()
with open(PUBLIC_KEY_PATH, "rb") as f: public_pem = f.read()

crypto = LicenseCrypto(private_key_pem=private_pem)


# ── B6/B7: validation-response signing ────────────────────────────────
#
# Sign the JSON payload of /api/v1/licenses/validate with RSA-PSS-SHA512
# so a customer SDK pointed at a hostile ACP_LICENSE_SERVER cannot trust
# a forged ENTERPRISE-tier response. Reuses the existing license keypair
# rather than introducing a separate response-signing key for v1 — the
# trust boundary is identical (both signal "this came from the license
# server"). A separate response-signing key is tracked as a follow-up
# operational improvement.
def _sign_validation_response(data: dict) -> dict:
    """RSA-PSS-SHA512 over canonical JSON of `data`. Returns signature dict
    suitable for embedding into the response body."""
    import base64
    import hashlib
    import json as _json
    canonical = _json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    payload = canonical.encode("utf-8")
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        priv = serialization.load_pem_private_key(private_pem, password=None)
        sig = priv.sign(
            payload,
            padding.PSS(mgf=padding.MGF1(hashes.SHA512()),
                        salt_length=padding.PSS.MAX_LENGTH),
            hashes.SHA512(),
        )
        # Fingerprint = first 16 hex chars of SHA-256 over the public-key PEM.
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        fp = hashlib.sha256(pub_pem).hexdigest()[:16]
        return {
            "signature_b64": base64.b64encode(sig).decode("ascii"),
            "algorithm": "RSA-PSS-SHA512",
            "key_fingerprint": fp,
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[License] response signing failed: {e}")
        return {"signature_b64": "", "algorithm": "RSA-PSS-SHA512", "key_fingerprint": ""}


# ── Persistent Store (SQLite dev, PostgreSQL production) ──

LICENSE_DB_URL = os.environ.get("ACP_LICENSE_DB_URL", "sqlite:///licenses.db")

try:
    from sqlalchemy import create_engine, Column, String, Integer, Float, Boolean, Text, DateTime, JSON
    from sqlalchemy.orm import DeclarativeBase, Session as SASession, sessionmaker

    class LicenseBase(DeclarativeBase):
        pass

    class LicenseRecord(LicenseBase):
        __tablename__ = "licenses"
        license_id = Column(String(128), primary_key=True)
        customer = Column(String(255), nullable=False)
        tier = Column(String(32), nullable=False)
        max_agents = Column(Integer, default=5)
        allowed_bus = Column(Text, default="[]")  # JSON array
        features = Column(Text, default="[]")  # JSON array
        expiry = Column(String(64), default="")
        issued = Column(String(64), default="")
        contact = Column(String(255), default="")
        status = Column(String(32), default="active")  # active, revoked

    class UsageRecord(LicenseBase):
        __tablename__ = "usage"
        license_id = Column(String(128), primary_key=True)
        validations = Column(Integer, default=0)
        last_validated = Column(Float, nullable=True)
        last_heartbeat = Column(Float, nullable=True)
        agent_count = Column(Integer, default=0)
        total_cost = Column(Float, default=0.0)
        machine_id = Column(String(255), default="")
        org_fingerprint = Column(String(64), default="")     # Bound on first validation
        bound_at = Column(Float, nullable=True)               # When org binding happened
        machine_ids_seen = Column(Text, default="[]")         # JSON array of all machine IDs

    _connect_args = {"check_same_thread": False} if "sqlite" in LICENSE_DB_URL else {}
    _engine = create_engine(LICENSE_DB_URL, connect_args=_connect_args)
    LicenseBase.metadata.create_all(_engine)
    _DBSession = sessionmaker(bind=_engine)

    HAS_DB = True
    print(f"[License Server] Database: {LICENSE_DB_URL.split('://')[0]}")
except ImportError:
    HAS_DB = False
    print("[License Server] SQLAlchemy not installed — using in-memory store (data lost on restart)")


class LicenseStore:
    """Persistent license store. Falls back to in-memory if SQLAlchemy unavailable."""

    def __init__(self):
        self._mem_licenses: dict[str, dict] = {}
        self._mem_usage: dict[str, dict] = {}
        self._mem_revoked: set[str] = set()

    def save_license(self, data: dict) -> None:
        lid = data["license_id"]
        if HAS_DB:
            import json as _json
            with _DBSession() as s:
                rec = s.get(LicenseRecord, lid)
                if not rec:
                    rec = LicenseRecord(license_id=lid)
                    s.add(rec)
                rec.customer = data.get("customer", "")
                rec.tier = data.get("tier", "")
                rec.max_agents = data.get("max_agents", 5)
                rec.allowed_bus = _json.dumps(data.get("allowed_bus", []))
                rec.features = _json.dumps(data.get("features", []))
                rec.expiry = data.get("expiry", "")
                rec.issued = data.get("issued", "")
                rec.contact = data.get("contact", "")
                rec.status = data.get("status", "active")
                s.commit()
        self._mem_licenses[lid] = data

    def get_license(self, license_id: str) -> dict | None:
        if license_id in self._mem_licenses:
            return self._mem_licenses[license_id]
        if HAS_DB:
            import json as _json
            with _DBSession() as s:
                rec = s.get(LicenseRecord, license_id)
                if rec:
                    data = {
                        "license_id": rec.license_id, "customer": rec.customer,
                        "tier": rec.tier, "max_agents": rec.max_agents,
                        "allowed_bus": _json.loads(rec.allowed_bus or "[]"),
                        "features": _json.loads(rec.features or "[]"),
                        "expiry": rec.expiry, "issued": rec.issued,
                        "contact": rec.contact, "status": rec.status,
                    }
                    self._mem_licenses[license_id] = data
                    return data
        return None

    def get_all_licenses(self) -> dict[str, dict]:
        if HAS_DB:
            import json as _json
            with _DBSession() as s:
                for rec in s.query(LicenseRecord).all():
                    self._mem_licenses[rec.license_id] = {
                        "license_id": rec.license_id, "customer": rec.customer,
                        "tier": rec.tier, "max_agents": rec.max_agents,
                        "allowed_bus": _json.loads(rec.allowed_bus or "[]"),
                        "features": _json.loads(rec.features or "[]"),
                        "expiry": rec.expiry, "issued": rec.issued,
                        "contact": rec.contact, "status": rec.status,
                    }
        return self._mem_licenses

    def revoke(self, license_id: str) -> None:
        self._mem_revoked.add(license_id)
        if HAS_DB:
            with _DBSession() as s:
                rec = s.get(LicenseRecord, license_id)
                if rec:
                    rec.status = "revoked"
                    s.commit()

    def is_revoked(self, license_id: str) -> bool:
        if license_id in self._mem_revoked:
            return True
        if HAS_DB:
            with _DBSession() as s:
                rec = s.get(LicenseRecord, license_id)
                if rec and rec.status == "revoked":
                    self._mem_revoked.add(license_id)
                    return True
        return False

    def update_usage(self, license_id: str, data: dict) -> None:
        self._mem_usage[license_id] = {**self._mem_usage.get(license_id, {}), **data}
        if HAS_DB:
            with _DBSession() as s:
                rec = s.get(UsageRecord, license_id)
                if not rec:
                    rec = UsageRecord(license_id=license_id)
                    s.add(rec)
                for k, v in data.items():
                    if hasattr(rec, k):
                        setattr(rec, k, v)
                s.commit()

    def get_usage(self, license_id: str) -> dict:
        if HAS_DB:
            import json as _json
            with _DBSession() as s:
                rec = s.get(UsageRecord, license_id)
                if rec:
                    return {
                        "validations": rec.validations, "last_validated": rec.last_validated,
                        "last_heartbeat": rec.last_heartbeat, "agent_count": rec.agent_count,
                        "total_cost": rec.total_cost, "machine_id": rec.machine_id,
                        "org_fingerprint": rec.org_fingerprint or "",
                        "bound_at": rec.bound_at,
                        "machine_ids_seen": _json.loads(rec.machine_ids_seen or "[]"),
                    }
        return self._mem_usage.get(license_id, {})


# Initialize store
store = LicenseStore()

# ── Tier Definitions ────────────────────────────────────

TIERS = {
    "FREE": {"max_agents": 5, "max_bus": 1, "controls": 10,
             "features": ["basic_controls"]},
    "PRO": {"max_agents": 50, "max_bus": 3, "controls": 35,
            "features": ["all_controls", "evolution", "mcp_gateway", "red_team", "dashboard_full"]},
    "ENTERPRISE": {"max_agents": 999999, "max_bus": 999, "controls": 35,
                   "features": ["all_controls", "evolution", "mcp_gateway", "red_team",
                                "dashboard_full", "swarm", "on_prem", "white_label", "custom_adapters"]},
}


# ── Request/Response Models ─────────────────────────────

class GenerateRequest(BaseModel):
    customer: str
    tier: str  # FREE, PRO, ENTERPRISE
    max_agents: int | None = None  # Override tier default
    allowed_bus: list[str] = []
    contact_email: str = ""
    expiry_days: int = 365
    machine_binding: str = ""  # Empty = any machine

class ValidateRequest(BaseModel):
    license_key: str
    machine_id: str = ""
    org_fingerprint: str = ""

class HeartbeatRequest(BaseModel):
    license_key: str
    agent_count: int = 0
    total_cost_usd: float = 0.0
    machine_id: str = ""
    org_fingerprint: str = ""


# ── Admin Auth ──────────────────────────────────────────

def require_admin(authorization: str = Header(None)):
    import hmac as _hmac
    if not authorization or not _hmac.compare_digest(authorization.replace("Bearer ", ""), ADMIN_KEY):
        raise HTTPException(status_code=403, detail="Invalid admin key")


# ── Routes ──────────────────────────────────────────────

@app.post("/api/v1/licenses/generate")
async def generate_license(req: GenerateRequest, authorization: str = Header(None)):
    """Admin: Generate a new license key for a customer."""
    require_admin(authorization)

    if req.tier not in TIERS:
        raise HTTPException(400, f"Invalid tier: {req.tier}. Use: {list(TIERS.keys())}")

    tier_config = TIERS[req.tier]
    license_id = f"ACP-{req.tier[:3]}-{req.customer[:4].upper()}-{uuid.uuid4().hex[:8]}"

    payload = LicensePayload(
        license_id=license_id,
        customer=req.customer,
        tier=req.tier,
        max_agents=req.max_agents or tier_config["max_agents"],
        allowed_bus=req.allowed_bus or ["default"],
        features=tier_config["features"],
        expiry_timestamp=time.time() + (req.expiry_days * 86400),
        issued_at=time.time(),
        contact_email=req.contact_email,
        machine_binding=req.machine_binding,
    )

    license_key = crypto.generate_license(payload)

    # Store in DB (persistent)
    license_data = {
        "license_id": license_id,
        "customer": req.customer,
        "tier": req.tier,
        "max_agents": payload.max_agents,
        "allowed_bus": payload.allowed_bus,
        "features": tier_config["features"],
        "expiry": datetime.fromtimestamp(payload.expiry_timestamp).isoformat(),
        "issued": datetime.now().isoformat(),
        "contact": req.contact_email,
        "status": "active",
    }
    store.save_license(license_data)

    return {
        "license_id": license_id,
        "license_key": license_key,
        "tier": req.tier,
        "max_agents": payload.max_agents,
        "expiry": license_data["expiry"],
        "public_key": public_pem.decode(),
    }


@app.post("/api/v1/licenses/validate")
async def validate_license(req: ValidateRequest):
    """Customer: Validate a license key on startup."""

    # Check revocation list first
    payload = crypto.validate_license(req.license_key)
    if not payload:
        return {"valid": False, "error": "Invalid or expired license key"}

    if store.is_revoked(payload.license_id):
        return {"valid": False, "error": "License has been revoked"}

    # Machine binding check
    if payload.machine_binding and req.machine_id:
        if payload.machine_binding != req.machine_id:
            return {"valid": False, "error": "License bound to different machine"}

    # Org fingerprint binding (anti-sharing)
    usage = store.get_usage(payload.license_id)
    if req.org_fingerprint:
        existing_fp = usage.get("org_fingerprint", "")
        if existing_fp and existing_fp != req.org_fingerprint:
            logger.warning(
                f"[License] SHARING DETECTED: {payload.license_id} bound to {existing_fp[:8]}... "
                f"but request from {req.org_fingerprint[:8]}..."
            )
            return {
                "valid": False,
                "error": "License is bound to a different organization. "
                         "Contact admin@acpgovernance.com to transfer.",
            }
        if not existing_fp:
            # First use — bind to this org
            import json as _json
            store.update_usage(payload.license_id, {
                "org_fingerprint": req.org_fingerprint,
                "bound_at": time.time(),
            })
            logger.info(f"[License] Bound {payload.license_id} to org {req.org_fingerprint[:8]}...")

    # Track machine IDs for audit
    if req.machine_id:
        seen = usage.get("machine_ids_seen", [])
        if isinstance(seen, str):
            import json as _json
            seen = _json.loads(seen) if seen else []
        if req.machine_id not in seen:
            seen.append(req.machine_id)
            import json as _json
            store.update_usage(payload.license_id, {"machine_ids_seen": _json.dumps(seen)})

    tier_config = TIERS.get(payload.tier, {})

    # Track validation count (persistent)
    store.update_usage(payload.license_id, {
        "validations": usage.get("validations", 0) + 1,
        "last_validated": time.time(),
    })

    response_data = {
        "valid": True,
        "license_id": payload.license_id,
        "customer": payload.customer,
        "tier": payload.tier,
        "max_agents": payload.max_agents,
        "allowed_bus": payload.allowed_bus,
        "features": payload.features,
        "controls_enabled": tier_config.get("controls", 10),
        "expiry": datetime.fromtimestamp(payload.expiry_timestamp).isoformat(),
        "days_remaining": int((payload.expiry_timestamp - time.time()) / 86400),
    }
    # B6/B7 full fix (2026-04-27): sign the validate response so an SDK
    # caller pointed at a malicious ACP_LICENSE_SERVER cannot trust a
    # forged ENTERPRISE response. SDK side verifies against the bundled /
    # operator-supplied public key (see acp-sdk/acp/licensing.py).
    sig = _sign_validation_response(response_data)
    response_data["signature"] = sig.get("signature_b64", "")
    response_data["signature_alg"] = sig.get("algorithm", "")
    response_data["signature_key_fp"] = sig.get("key_fingerprint", "")
    return response_data


@app.post("/api/v1/licenses/heartbeat")
async def license_heartbeat(req: HeartbeatRequest):
    """Customer: Daily usage report. Checks limits + tracks metrics."""

    payload = crypto.validate_license(req.license_key)
    if not payload:
        return {"valid": False, "error": "Invalid license"}

    if store.is_revoked(payload.license_id):
        return {"valid": False, "error": "License revoked"}

    # Org fingerprint check on heartbeat too
    if req.org_fingerprint:
        usage = store.get_usage(payload.license_id)
        existing_fp = usage.get("org_fingerprint", "")
        if existing_fp and existing_fp != req.org_fingerprint:
            return {"valid": False, "error": "License bound to different organization"}

    # Check agent limit
    warnings = []
    if req.agent_count > payload.max_agents:
        warnings.append(f"Agent limit exceeded: {req.agent_count}/{payload.max_agents}")

    # Track usage (persistent)
    store.update_usage(payload.license_id, {
        "last_heartbeat": time.time(),
        "agent_count": req.agent_count,
        "total_cost": req.total_cost_usd,
        "machine_id": req.machine_id,
    })

    return {
        "valid": True,
        "license_id": payload.license_id,
        "agent_count": req.agent_count,
        "agent_limit": payload.max_agents,
        "over_limit": req.agent_count > payload.max_agents,
        "warnings": warnings,
        "days_remaining": int((payload.expiry_timestamp - time.time()) / 86400),
    }


@app.post("/api/v1/licenses/{license_id}/revoke")
async def revoke_license(license_id: str, authorization: str = Header(None)):
    """Admin: Revoke a license immediately."""
    require_admin(authorization)
    store.revoke(license_id)
    return {"status": "revoked", "license_id": license_id}


@app.post("/api/v1/licenses/{license_id}/unbind")
async def unbind_license(license_id: str, authorization: str = Header(None)):
    """Admin: Remove org fingerprint binding so license can be re-bound to a new customer."""
    require_admin(authorization)
    usage = store.get_usage(license_id)
    old_fp = usage.get("org_fingerprint", "")
    store.update_usage(license_id, {
        "org_fingerprint": "",
        "bound_at": None,
        "machine_ids_seen": "[]",
    })
    # Also update in-memory
    if license_id in store._mem_usage:
        store._mem_usage[license_id]["org_fingerprint"] = ""
        store._mem_usage[license_id]["bound_at"] = None
        store._mem_usage[license_id]["machine_ids_seen"] = []
    logger.info(f"[License] Unbound {license_id} from org {old_fp[:8]}...")
    return {"status": "unbound", "license_id": license_id, "previous_fingerprint": old_fp}


@app.get("/api/v1/licenses/{license_id}/status")
async def license_status(license_id: str, authorization: str = Header(None)):
    """Admin: Check license status and usage."""
    require_admin(authorization)
    info = store.get_license(license_id) or {}
    usage = store.get_usage(license_id)
    return {"license": info, "usage": usage, "revoked": store.is_revoked(license_id)}


@app.get("/api/v1/admin/customers")
async def list_customers(authorization: str = Header(None)):
    """Admin: List all customers and their usage."""
    require_admin(authorization)
    customers = []
    for lid, info in store.get_all_licenses().items():
        usage = store.get_usage(lid)
        customers.append({
            **info,
            "agents_used": usage.get("agent_count", 0),
            "total_cost": usage.get("total_cost", 0),
            "last_heartbeat": usage.get("last_heartbeat"),
            "revoked": store.is_revoked(lid),
        })
    return {"customers": customers, "total": len(customers)}


@app.get("/api/v1/public-key")
async def get_public_key():
    """Public: Get the public key for offline validation."""
    return {"public_key": public_pem.decode()}


@app.get("/", response_class=HTMLResponse)
async def root():
    """Landing page for the license server."""
    from fastapi.responses import HTMLResponse
    stats = {
        "issued": len(store.get_all_licenses()),
        "revoked": len(store._mem_revoked),
        "persistence": "PostgreSQL" if HAS_DB else "In-Memory",
    }
    return HTMLResponse(f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>ACP License Server</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:-apple-system,system-ui,sans-serif;background:#f8f9fb;color:#1a1d27;display:flex;justify-content:center;align-items:center;min-height:100vh}}
.card{{background:#fff;border-radius:16px;padding:48px;max-width:520px;width:100%;box-shadow:0 4px 24px rgba(0,0,0,.08);text-align:center}}
h1{{font-size:42px;color:#4f46e5;margin-bottom:4px}}
.sub{{color:#6b7280;font-size:14px;margin-bottom:28px}}
.stats{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:28px}}
.stat{{background:#f1f3f6;border-radius:10px;padding:14px}}
.stat-val{{font-size:22px;font-weight:800;color:#4f46e5}}
.stat-lbl{{font-size:10px;color:#6b7280;text-transform:uppercase;letter-spacing:.5px;margin-top:4px}}
.badge{{display:inline-block;padding:4px 12px;border-radius:20px;background:#dcfce7;color:#16a34a;font-size:12px;font-weight:700;margin-bottom:20px}}
.endpoints{{text-align:left;background:#f8f9fb;border-radius:10px;padding:16px;font-size:13px}}
.endpoints p{{margin-bottom:6px;color:#6b7280}}
.endpoints code{{font-family:Consolas,monospace;color:#1a1d27;font-weight:600}}
.footer{{margin-top:20px;font-size:11px;color:#9ca3af}}
</style></head><body>
<div class="card">
<h1>ACP</h1>
<p class="sub">License Server &mdash; RSA-4096 + AES-256-GCM + HMAC-SHA512</p>
<span class="badge">Healthy</span>
<div class="stats">
<div class="stat"><div class="stat-val">{stats['issued']}</div><div class="stat-lbl">Licenses</div></div>
<div class="stat"><div class="stat-val">{stats['revoked']}</div><div class="stat-lbl">Revoked</div></div>
<div class="stat"><div class="stat-val">{stats['persistence']}</div><div class="stat-lbl">Storage</div></div>
</div>
<div class="endpoints">
<p><code>POST /api/v1/licenses/generate</code> &mdash; Generate license</p>
<p><code>POST /api/v1/licenses/validate</code> &mdash; Validate license</p>
<p><code>POST /api/v1/licenses/heartbeat</code> &mdash; Usage heartbeat</p>
<p><code>GET /api/v1/public-key</code> &mdash; Public key (offline validation)</p>
<p><code>GET /health</code> &mdash; Health check</p>
</div>
<p class="footer">Admin Dashboard &rarr; <a href="https://admin.acpgovernance.com" style="color:#4f46e5">admin.acpgovernance.com</a></p>
</div>
</body></html>""")


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "acp-license-server",
        "version": "1.0.0",
        "licenses_issued": len(store.get_all_licenses()),
        "licenses_revoked": len(store._mem_revoked),
        "persistence": "database" if HAS_DB else "in-memory",
        "encryption": "RSA-4096 + AES-256-GCM + HMAC-SHA512",
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("ACP_LICENSE_PORT", "4000"))
    print(f"[License Server] Starting on port {port}")
    print(f"[License Server] Encryption: RSA-4096 + AES-256-GCM + HMAC-SHA512")
    print(f"[License Server] Public key: {PUBLIC_KEY_PATH}")
    uvicorn.run(app, host="0.0.0.0", port=port)
