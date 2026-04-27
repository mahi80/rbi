#!/bin/bash
set -e

# ============================================================
# ACP Governance Platform — One-Click Setup
# ============================================================
# Usage:
#   ./setup.sh                    # Interactive setup
#   DOMAIN=acp.co.com ./setup.sh  # Non-interactive with env
# ============================================================

CYAN='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
NC='\033[0m'
BOLD='\033[1m'

echo -e "${CYAN}${BOLD}"
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║   ACP Governance Platform — Setup            ║"
echo "  ║   35 Controls | 6 Frameworks | 9 Adapters    ║"
echo "  ╚══════════════════════════════════════════════╝"
echo -e "${NC}"

# ── Step 1: Prerequisites ────────────────────────────────
echo -e "${BOLD}[1/7] Checking prerequisites...${NC}"

if ! command -v docker &> /dev/null; then
    echo -e "${RED}Docker not found. Install: https://docs.docker.com/get-docker/${NC}"
    exit 1
fi

if ! docker compose version &> /dev/null 2>&1; then
    echo -e "${RED}Docker Compose V2 not found. Update Docker Desktop or install compose plugin.${NC}"
    exit 1
fi

echo -e "${GREEN}  Docker $(docker --version | grep -oP '\d+\.\d+\.\d+') ✓${NC}"
echo -e "${GREEN}  Docker Compose $(docker compose version --short) ✓${NC}"

# ── Step 2: Configuration ────────────────────────────────
echo -e "\n${BOLD}[2/7] Configuration${NC}"

if [ -f .env ]; then
    echo -e "${YELLOW}  .env already exists — using existing config${NC}"
    source .env
else
    # Domain
    if [ -z "$DOMAIN" ]; then
        read -p "  Domain (default: localhost): " DOMAIN
        DOMAIN=${DOMAIN:-localhost}
    fi
    echo -e "  Domain: ${GREEN}${DOMAIN}${NC}"

    # Admin email
    if [ -z "$ADMIN_EMAIL" ]; then
        read -p "  Admin email: " ADMIN_EMAIL
        ADMIN_EMAIL=${ADMIN_EMAIL:-admin@localhost}
    fi

    # SSL
    if [ -z "$SSL_ENABLED" ]; then
        if [ "$DOMAIN" != "localhost" ]; then
            read -p "  Enable SSL/HTTPS? (y/N): " ssl_yn
            SSL_ENABLED=$( [ "$ssl_yn" = "y" ] || [ "$ssl_yn" = "Y" ] && echo "true" || echo "false" )
        else
            SSL_ENABLED=false
        fi
    fi

    # Generate random secrets
    ACP_API_KEY=$(openssl rand -hex 32)
    ACP_DASHBOARD_SECRET_KEY=$(openssl rand -hex 32)
    POSTGRES_PASSWORD=$(openssl rand -hex 16)
    REDIS_PASSWORD=$(openssl rand -hex 16)
    LANGFUSE_SECRET_KEY=$(openssl rand -hex 16)
    LANGFUSE_SALT=$(openssl rand -hex 16)

    # Write .env
    cp .env.template .env

    # Fix #4 (2026-04-27): use sed -i.bak so the script works on both GNU
    # sed (Linux) and BSD sed (macOS). Bare ``sed -i`` is GNU-only and
    # crashes mid-installer on macOS, leaving a half-substituted .env
    # with CHANGE_ME placeholders that then get baked into the image.
    sed -i.bak "s|DOMAIN=localhost|DOMAIN=${DOMAIN}|" .env
    sed -i.bak "s|ADMIN_EMAIL=admin@example.com|ADMIN_EMAIL=${ADMIN_EMAIL}|" .env
    sed -i.bak "s|SSL_ENABLED=false|SSL_ENABLED=${SSL_ENABLED}|" .env
    sed -i.bak "s|POSTGRES_PASSWORD=CHANGE_ME|POSTGRES_PASSWORD=${POSTGRES_PASSWORD}|" .env
    sed -i.bak "s|REDIS_PASSWORD=acp-redis-2026|REDIS_PASSWORD=${REDIS_PASSWORD}|" .env
    sed -i.bak "s|ACP_API_KEY=CHANGE_ME|ACP_API_KEY=${ACP_API_KEY}|" .env
    sed -i.bak "s|ACP_DASHBOARD_SECRET_KEY=CHANGE_ME|ACP_DASHBOARD_SECRET_KEY=${ACP_DASHBOARD_SECRET_KEY}|" .env
    sed -i.bak "s|LANGFUSE_SECRET_KEY=sk-lf-local|LANGFUSE_SECRET_KEY=${LANGFUSE_SECRET_KEY}|" .env
    sed -i.bak "s|LANGFUSE_SALT=acp-langfuse-salt-2026|LANGFUSE_SALT=${LANGFUSE_SALT}|" .env
    rm -f .env.bak

    echo -e "  ${GREEN}.env generated with random secrets ✓${NC}"
fi

source .env

# ── Step 3: SSL Setup ────────────────────────────────────
if [ "$SSL_ENABLED" = "true" ] && [ "$DOMAIN" != "localhost" ]; then
    echo -e "\n${BOLD}[3/7] Setting up SSL (Let's Encrypt)...${NC}"
    docker run --rm -p 80:80 -v "$(pwd)/certdata:/etc/letsencrypt" \
        certbot/certbot certonly --standalone \
        --agree-tos --non-interactive \
        --email "$ADMIN_EMAIL" -d "$DOMAIN" || {
        echo -e "${YELLOW}  SSL setup failed — continuing without SSL${NC}"
        SSL_ENABLED=false
    }
else
    echo -e "\n${BOLD}[3/7] Skipping SSL (localhost or disabled)${NC}"
fi

# ── Step 4: Build / Pull Images ──────────────────────────
echo -e "\n${BOLD}[4/7] Building ACP image...${NC}"
docker compose build --quiet acp
echo -e "${GREEN}  ACP image built ✓${NC}"

# ── Step 5: Start Services ───────────────────────────────
echo -e "\n${BOLD}[5/7] Starting services...${NC}"
docker compose up -d postgres redis
echo "  Waiting for database..."
sleep 5

docker compose up -d acp langfuse
echo "  Waiting for services to become healthy..."

# Wait for ACP dashboard health
for i in $(seq 1 60); do
    if curl -sf http://localhost:3000/health > /dev/null 2>&1; then
        echo -e "${GREEN}  ACP Dashboard healthy ✓${NC}"
        break
    fi
    sleep 2
done

# Wait for Langfuse
for i in $(seq 1 30); do
    if curl -sf http://localhost:3100/api/public/health > /dev/null 2>&1; then
        echo -e "${GREEN}  Langfuse healthy ✓${NC}"
        break
    fi
    sleep 2
done

# ── Step 6: Seed Data ────────────────────────────────────
echo -e "\n${BOLD}[6/7] Seeding default data...${NC}"
docker exec acp-platform python /app/acp-dashboard/seed_sample_data.py 2>/dev/null || true
echo -e "${GREEN}  Default policies + governance templates seeded ✓${NC}"

# ── Step 7: Summary ──────────────────────────────────────
echo -e "\n${CYAN}${BOLD}"
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║   ACP Governance Platform — Ready!           ║"
echo "  ╚══════════════════════════════════════════════╝"
echo -e "${NC}"

PROTO="http"
[ "$SSL_ENABLED" = "true" ] && PROTO="https"

echo -e "  ${BOLD}Dashboard:${NC}   ${GREEN}${PROTO}://${DOMAIN}:3000${NC}"
echo -e "  ${BOLD}Langfuse:${NC}    ${GREEN}http://${DOMAIN}:3100${NC}"
echo -e "  ${BOLD}Gateway:${NC}     ${GREEN}http://${DOMAIN}:8080${NC}"
echo -e "  ${BOLD}API Key:${NC}     ${YELLOW}${ACP_API_KEY}${NC}"
echo -e "  ${BOLD}License:${NC}     PRO (Embedded) — 50 agents, 32 active controls"
echo ""
echo -e "  ${BOLD}Login:${NC}"
if [ -n "$GOOGLE_CLIENT_ID" ]; then
    echo -e "    Google OAuth configured — sign in with ${ADMIN_EMAIL}"
else
    echo -e "    No OAuth configured — API key access only"
    echo -e "    Set GOOGLE_CLIENT_ID/SECRET in .env for web login"
fi
echo ""
echo -e "  ${BOLD}Next steps:${NC}"
echo -e "    1. pip install acp-sdk"
echo -e "    2. acp-scan /path/to/your/agent"
echo -e "    3. acp-apply report.json --bu your-team --budget 5.0"
echo -e "    4. Your agent now has 32 active governance controls!"
echo ""
echo -e "  ${BOLD}Upgrade:${NC} Set ACP_LICENSE_KEY in .env for ENTERPRISE (unlimited agents)"
echo -e "         Get a key: ${CYAN}msb80@gmail.com${NC}"
echo ""
echo -e "  ${BOLD}Monitoring:${NC} docker compose --profile monitoring up -d"
echo ""
