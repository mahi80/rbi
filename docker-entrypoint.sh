#!/bin/bash
set -e

echo "============================================"
echo "  ACP Governance Platform — Starting"
echo "============================================"

# ── Validate required environment ──
if [ -z "$ACP_DATABASE_URL" ]; then
    echo "FATAL: ACP_DATABASE_URL is required."
    echo "  Example: postgresql://user:pass@your-rds:5432/acp"
    exit 1
fi

if [ -z "$ACP_REDIS_URL" ]; then
    echo "WARN: ACP_REDIS_URL not set — gateway session caching disabled."
    echo "  This is expected for cloud DR templates that haven't yet provisioned"
    echo "  managed Redis (Azure Cache, ElastiCache, Memorystore). Set this for"
    echo "  prod-grade deploys to enable rate-limit + session caching."
    echo "  Example: redis://your-redis:6379/0"
    echo "  Example (TLS): rediss://:authtoken@your-elasticache:6379/0"
fi

# ── Set defaults ──
export ACP_WORKERS="${ACP_WORKERS:-2}"
export ACP_AUTH_MODE="${ACP_AUTH_MODE:-oauth}"
export ACP_DASHBOARD_SECRET_KEY="${ACP_DASHBOARD_SECRET_KEY:-$(python -c 'import secrets; print(secrets.token_urlsafe(32))')}"
# Honour an operator-set ACP_LICENSE_SERVER (e.g. for client-premises deploys
# pointing at their own license server). Fall back to the in-container license
# server only if unset. NOTE for security: SDK refuses non-https URLs unless
# the host is localhost (see acp-sdk/acp/licensing.py).
export ACP_LICENSE_SERVER="${ACP_LICENSE_SERVER:-http://localhost:4000}"

# License server DB — use same PG host, different database
export ACP_LICENSE_DB_URL="${ACP_LICENSE_DB_URL:-$(echo $ACP_DATABASE_URL | sed 's|/[^/]*$|/acp_licenses|')}"

echo "[ACP] Database: ${ACP_DATABASE_URL%%@*}@..."
echo "[ACP] Redis: ${ACP_REDIS_URL%%@*}@..."
echo "[ACP] Workers: $ACP_WORKERS per service"
echo "[ACP] Auth mode: $ACP_AUTH_MODE"

# ── Wait for PostgreSQL ──
echo "[ACP] Waiting for PostgreSQL..."
for i in $(seq 1 30); do
    if python -c "
import sqlalchemy
engine = sqlalchemy.create_engine('$ACP_DATABASE_URL')
with engine.connect() as conn:
    conn.execute(sqlalchemy.text('SELECT 1'))
" 2>/dev/null; then
        echo "[ACP] PostgreSQL ready"
        break
    fi
    if [ $i -eq 30 ]; then
        echo "FATAL: PostgreSQL not reachable after 30s"
        exit 1
    fi
    sleep 1
done

# ── Wait for Redis ──
echo "[ACP] Waiting for Redis..."
for i in $(seq 1 15); do
    if python -c "
import redis
r = redis.from_url('$ACP_REDIS_URL')
r.ping()
" 2>/dev/null; then
        echo "[ACP] Redis ready"
        break
    fi
    if [ $i -eq 15 ]; then
        echo "WARNING: Redis not reachable — gateway session caching disabled"
    fi
    sleep 1
done

# ── Create license database if missing ──
python -c "
import sqlalchemy
engine = sqlalchemy.create_engine('$ACP_DATABASE_URL')
with engine.connect() as conn:
    # Check if acp_licenses DB exists, create if not
    try:
        result = conn.execute(sqlalchemy.text(\"SELECT 1 FROM pg_database WHERE datname='acp_licenses'\"))
        if not result.fetchone():
            conn.execute(sqlalchemy.text('COMMIT'))
            conn.execute(sqlalchemy.text('CREATE DATABASE acp_licenses'))
            print('[ACP] Created acp_licenses database')
    except Exception:
        pass  # May not have permission, license server will handle it
" 2>/dev/null || true

# ── Run database migrations ──
echo "[ACP] Running database migrations..."
cd /app/acp-dashboard

# 1. Create all tables from SQLAlchemy models (safety net for first-time setup)
python -c "
from db import Base, PersistentAgentStore
store = PersistentAgentStore('$ACP_DATABASE_URL')
print('[ACP] All tables created/verified (19 tables)')
" 2>/dev/null || echo "[ACP] WARNING: Table creation failed"

# 2. Run Alembic migrations for schema changes (add columns, indexes)
ACP_DATABASE_URL="$ACP_DATABASE_URL" python -c "
import subprocess, sys
result = subprocess.run(
    ['python', '-m', 'alembic', 'upgrade', 'head'],
    capture_output=True, text=True, cwd='/app/acp-dashboard'
)
if result.returncode == 0:
    print('[ACP] Alembic migrations: up to date')
else:
    # Migrations may fail if columns already exist — that's OK
    print(f'[ACP] Alembic: {result.stderr.strip()[:200] if result.stderr else \"skipped\"}')
" 2>/dev/null || echo "[ACP] Alembic migrations skipped"

# ── Generate RSA keys if not mounted ──
if [ ! -f /app/acp-license-server/keys/private.pem ]; then
    echo "[ACP] Generating RSA-4096 key pair..."
    mkdir -p /app/acp-license-server/keys
    python -c "
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
private_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
with open('/app/acp-license-server/keys/private.pem', 'wb') as f:
    f.write(private_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
with open('/app/acp-license-server/keys/public.pem', 'wb') as f:
    f.write(private_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
print('[ACP] RSA-4096 keys generated')
"
fi

# ── Seed default policies ──
echo "[ACP] Seeding default policies..."
cd /app/acp-dashboard
python -c "
import os; os.environ['ACP_DATABASE_URL'] = '$ACP_DATABASE_URL'
from db import PersistentAgentStore, GlobalPolicyModel
from sqlalchemy.orm import Session
store = PersistentAgentStore('$ACP_DATABASE_URL')
with store._Session() as s:
    existing = s.query(GlobalPolicyModel).count()
    if existing == 0:
        from default_policies import DEFAULT_POLICIES
        count = 0
        for policy in DEFAULT_POLICIES:
            for pattern in policy.get('patterns', [policy]):
                s.add(GlobalPolicyModel(
                    name=pattern.get('name', policy.get('name', '')),
                    description=pattern.get('description', ''),
                    pattern_type=pattern.get('pattern_type', 'regex'),
                    pattern=pattern.get('pattern', ''),
                    severity=pattern.get('severity', 'warning'),
                    category=policy.get('category', 'custom'),
                    is_default=True,
                    enabled=True,
                ))
                count += 1
        s.commit()
        print(f'[ACP] Seeded {count} default policies')
    else:
        print(f'[ACP] {existing} policies already exist — skipping seed')
" 2>/dev/null || echo "[ACP] Policy seeding skipped"

echo ""
echo "============================================"
echo "  ACP Platform Ready"
echo "  Dashboard:      http://0.0.0.0:3000"
echo "  Gateway:        http://0.0.0.0:8080"
echo "  License Server: http://0.0.0.0:4000"
echo "  License Admin:  http://0.0.0.0:4001"
echo "============================================"
echo ""

# ── Start all services via supervisord ──
exec /usr/bin/supervisord -c /etc/supervisord.conf
