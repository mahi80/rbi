#!/usr/bin/env bash
# Bootstrap the AEGIS sandbox SOC VM — run ONCE over SSH, as root, after `terraform apply`:
#
#   scp deploy/sandbox/azure/scripts/bootstrap-soc.sh azureuser@<soc-ip>:/tmp/
#   ssh azureuser@<soc-ip> 'sudo GH_TOKEN=<read-only PAT for mahi80/rbi> bash /tmp/bootstrap-soc.sh'
#   terraform output -raw aegis_env | ssh azureuser@<soc-ip> 'sudo tee /etc/aegis/aegis.env >/dev/null'
#   ssh azureuser@<soc-ip> 'sudo nano /etc/aegis/aegis.env'      # fill the <...> placeholders
#   ssh azureuser@<soc-ip> 'sudo systemctl enable --now aegis && journalctl -u aegis -f'
#
# What it does (idempotent — safe to re-run to pick up a new `main`):
#   1. clone / pull mahi80/rbi into /opt/aegis/rbi (token is used for the clone only, never stored)
#   2. build the ACP monolith image from the checkout  →  acpgovernance/acp:sandbox
#   3. write /opt/aegis/compose/.env (fresh secrets on first run) and start postgres + redis + dashboard
#      (the image entrypoint runs `alembic upgrade head` → 052)
#   4. create /opt/aegis/venv with aegis/requirements.txt + the local acp-sdk
#   5. install the aegis systemd unit (written by cloud-init) — started by you once aegis.env is filled
set -euo pipefail

REF="${REF:-main}"
REPO_DIR=/opt/aegis/rbi
COMPOSE_DIR=/opt/aegis/compose
IMAGE=acpgovernance/acp:sandbox
: "${GH_TOKEN:?export GH_TOKEN=<read-only PAT for mahi80/rbi> (used for the clone only)}"

log() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }

log "1/5 repo → $REPO_DIR ($REF)"
if [ -d "$REPO_DIR/.git" ]; then
  git -C "$REPO_DIR" remote set-url origin "https://x-access-token:${GH_TOKEN}@github.com/mahi80/rbi.git"
  git -C "$REPO_DIR" fetch -q origin "$REF" && git -C "$REPO_DIR" checkout -q "$REF" && git -C "$REPO_DIR" pull -q --ff-only
else
  git clone -q --branch "$REF" "https://x-access-token:${GH_TOKEN}@github.com/mahi80/rbi.git" "$REPO_DIR"
fi
git -C "$REPO_DIR" remote set-url origin https://github.com/mahi80/rbi.git   # never leave the token on disk
chown -R aegis:aegis "$REPO_DIR"
HEAD=$(git -C "$REPO_DIR" rev-parse --short HEAD)
echo "   at $HEAD"

log "2/5 dashboard image $IMAGE (from $HEAD)"
docker build -q -t "$IMAGE" --build-arg ACP_VERSION="sandbox-$HEAD" "$REPO_DIR" >/dev/null
docker image ls "$IMAGE" --format '   {{.Repository}}:{{.Tag}} {{.Size}}'

log "3/5 dashboard containers"
mkdir -p "$COMPOSE_DIR"
cp "$REPO_DIR/deploy/docker-compose.yml" "$COMPOSE_DIR/docker-compose.yml"
cat > "$COMPOSE_DIR/docker-compose.override.yml" <<EOF
services:
  acp-google:
    image: $IMAGE
    environment:
      ACP_THREAT_INTEL_FETCH: "1"
  ollama:
    profiles: ["slm"]   # not started by default — Groq/Anthropic serve Q chat in the sandbox
EOF
if [ ! -f "$COMPOSE_DIR/.env" ]; then
  cat > "$COMPOSE_DIR/.env" <<EOF
POSTGRES_USER=acpadmin
POSTGRES_PASSWORD=$(openssl rand -hex 16)
POSTGRES_DB=acp
ACP_DASHBOARD_SECRET_KEY=$(openssl rand -hex 32)
ACP_API_KEY=$(openssl rand -hex 24)
ACP_PORT=3000
ACP_BIND_HOST=0.0.0.0
ACP_THREAT_IMPACT_SCAN=1
ACP_THREAT_AUTO_PAUSE=0
ACP_ROGUE_AUTO_PAUSE=0
EOF
  chmod 600 "$COMPOSE_DIR/.env"
  echo "   new secrets written to $COMPOSE_DIR/.env (ACP_API_KEY goes into /etc/aegis/aegis.env too)"
fi
(cd "$COMPOSE_DIR" && docker compose up -d --remove-orphans)
for i in $(seq 1 40); do
  if curl -sf http://127.0.0.1:3000/health >/dev/null; then echo "   dashboard /health 200 after ${i}x3s"; break; fi
  sleep 3
done
# fresh container PG needs this once before migrations that create roles (CLAUDE.md local-dev note)
(cd "$COMPOSE_DIR" && docker compose exec -T acp-postgres psql -U acpadmin -d acp -c 'ALTER ROLE acpadmin SUPERUSER;' >/dev/null 2>&1 || true)
(cd "$COMPOSE_DIR" && docker compose exec -T acp-google python -m alembic current 2>/dev/null | tail -1 | sed 's/^/   alembic: /' || true)

log "4/5 AEGIS venv"
if [ ! -x /opt/aegis/venv/bin/python ]; then python3 -m venv /opt/aegis/venv; fi
/opt/aegis/venv/bin/pip install -q --upgrade pip
/opt/aegis/venv/bin/pip install -q -r "$REPO_DIR/aegis/requirements.txt" "$REPO_DIR/acp-sdk" httpx
chown -R aegis:aegis /opt/aegis/venv
echo "   $(/opt/aegis/venv/bin/python -c 'import acp, anthropic; print("acp-sdk", acp.__version__, "anthropic", anthropic.__version__)')"

log "5/5 service"
systemctl daemon-reload
if [ ! -s /etc/aegis/aegis.env ]; then
  echo "   /etc/aegis/aegis.env is empty — paste it from: terraform output -raw aegis_env"
  echo "   then: ACP_API_KEY=$(grep ^ACP_API_KEY= "$COMPOSE_DIR/.env" | cut -d= -f2)"
else
  chown root:aegis /etc/aegis/aegis.env && chmod 640 /etc/aegis/aegis.env
  echo "   env present → sudo systemctl enable --now aegis"
fi
echo
echo "smoke test (one cycle, no systemd):"
echo "   sudo -u aegis env \$(grep -v '^#' /etc/aegis/aegis.env | xargs) AEGIS_AUDIT_PATH=/var/lib/aegis/audit.jsonl \\"
echo "        /opt/aegis/venv/bin/python -m aegis.service --once"
