# ACP Governance Platform — Unified Docker Image
# Dashboard (3000) + Gateway (8080) + License Server (4000)
# External: PostgreSQL + Redis (client provides)
#
# Build:
#   docker build -t acpgovernance/acp:latest .
#
# Run:
#   docker run -p 3000:3000 -p 8080:8080 -p 4000:4000 \
#     -e ACP_DATABASE_URL=postgresql://user:pass@host:5432/acp \
#     -e ACP_REDIS_URL=redis://host:6379/0 \
#     acpgovernance/acp:latest

# ── Stage 1: Build React frontend ──
FROM node:20-alpine AS frontend-builder
WORKDIR /app/acp-dashboard/frontend
COPY acp-dashboard/frontend/package.json acp-dashboard/frontend/package-lock.json* ./
RUN npm ci --prefer-offline 2>/dev/null || npm install
COPY acp-dashboard/frontend/ ./
RUN npm run build

# ── Stage 2: Python application ──
FROM python:3.12-slim AS base

# Install system deps + supervisord
RUN apt-get update && apt-get install -y --no-install-recommends \
    supervisor curl libpq-dev gcc libxml2-dev libxmlsec1-dev pkg-config git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ── Install Python dependencies (cached layer) ──
# Merge all requirements into one install for layer caching
COPY acp-sdk/ /app/acp-sdk/
COPY acp-dashboard/requirements.txt /app/requirements-dashboard.txt
COPY acp-license-server/requirements.txt /app/requirements-license.txt

RUN pip install --no-cache-dir --upgrade 'pip>=25.3' \
    && pip install --no-cache-dir \
    -r /app/requirements-dashboard.txt \
    -r /app/requirements-license.txt \
    supervisor redis python3-saml authlib httpx cython \
    && pip install --no-cache-dir /app/acp-sdk/
# cryptography>=46.0.7 is pinned in both requirements-dashboard.txt and
# requirements-license.txt to clear CVEs found by AEGIS scanner + pip-audit:
#   - cryptography: CVE-2024-12797 (44.0.1), CVE-2026-26007 (46.0.5),
#                   CVE-2026-34073 (46.0.6), CVE-2026-39892 (46.0.7)
#   - pip:          CVE-2025-8869, CVE-2026-1703 (covered by pip upgrade)
# pip is upgraded first so it resolves modern hashing syntax cleanly.

# ── Copy application code ──

# SDK already copied above for pip install
# Compile guard, licensing, integrity, swarm to binary (.so)
# Removes .py source for these files — clients cannot reverse-engineer license logic
RUN cd /app/acp-sdk && \
    python setup_cython.py build_ext --inplace 2>/dev/null && \
    rm -f acp/guard.py acp/licensing.py acp/integrity.py acp/controls/swarm.py && \
    echo "[ACP] Critical modules compiled to binary" || \
    echo "[ACP] Cython compilation skipped — shipping source"

# Evolution engine
COPY acp-evolve/ /app/acp-evolve/

# Dashboard — copy ALL Python modules + subpackages + data files.
# NOTE: this used to cherry-pick ~20 individual files, which silently broke
# every time a new module was added. v60.27 added eu_ai_act, audit_chain,
# cert_in_reporter, q_journey, etc. — none were in the manifest, so app.py
# crashed at import with ModuleNotFoundError. Copy the whole module set instead.
# Frontend source is excluded via .dockerignore; the built SPA comes from stage 1.
COPY acp-dashboard/*.py /app/acp-dashboard/
COPY acp-dashboard/ai_schema.yaml /app/acp-dashboard/ai_schema.yaml
COPY acp-dashboard/ai_guide.md /app/acp-dashboard/ai_guide.md
COPY acp-dashboard/alembic.ini /app/acp-dashboard/alembic.ini
COPY acp-dashboard/alembic/ /app/acp-dashboard/alembic/
COPY acp-dashboard/eu_ai_act_pack/ /app/acp-dashboard/eu_ai_act_pack/
COPY acp-dashboard/rbi_free_ai_pack/ /app/acp-dashboard/rbi_free_ai_pack/
COPY acp-dashboard/vuln_scanner/ /app/acp-dashboard/vuln_scanner/
COPY acp-dashboard/acp_evolve/ /app/acp-dashboard/acp_evolve/
COPY acp-dashboard/seed/ /app/acp-dashboard/seed/
# Static files for endpoints that serve raw HTML (e.g. /guide serves
# static/guide.html). NOT part of the React SPA (served from frontend/dist/).
COPY acp-dashboard/static/ /app/acp-dashboard/static/

# React SPA (built in stage 1)
COPY --from=frontend-builder /app/acp-dashboard/frontend/dist /app/acp-dashboard/frontend/dist

# License Server
COPY acp-license-server/app.py /app/acp-license-server/app.py
COPY acp-license-server/crypto.py /app/acp-license-server/crypto.py
COPY acp-license-server/admin_dashboard.py /app/acp-license-server/admin_dashboard.py

# ── Configuration ──
COPY supervisord.conf /etc/supervisord.conf
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh

# Create keys directory (can be overridden by volume mount)
RUN mkdir -p /app/acp-license-server/keys

# ── Environment defaults ──
ENV PYTHONPATH="/app/acp-sdk:/app/acp-evolve:/app"
ENV PYTHONUNBUFFERED=1
ENV ACP_WORKERS=2

# ── Ports ──
EXPOSE 3000 4000 4001 8080

# ── Health check (dashboard + license server) ──
# Gateway :8080 is intentionally disabled in supervisord.conf ("not yet built"),
# so it must NOT be probed here — otherwise the container is permanently
# "unhealthy" even when the dashboard + license server are fine.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=5 \
    CMD curl -sf http://localhost:3000/health && \
        curl -sf http://localhost:4000/health || exit 1

# ── Volume for license keys ──
VOLUME /app/acp-license-server/keys

# ── Entrypoint ──
ENTRYPOINT ["/app/docker-entrypoint.sh"]
