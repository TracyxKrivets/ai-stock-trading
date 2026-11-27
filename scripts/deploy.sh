#!/bin/bash
# =============================================================================
# AI Stock Trading — Deploy / Update Script
# Run from the project root on the VPS:  ./scripts/deploy.sh
# =============================================================================
set -e

COMPOSE_FILE="docker-compose.prod.yml"
API_HEALTH_URL="http://localhost/api/health"

echo ""
echo "============================================"
echo "  AI Stock Trading — Deploy"
echo "============================================"
echo ""

# ── Preflight checks ──────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    echo "ERROR: .env file not found."
    echo "  cp .env.example .env  → then fill in the required values."
    exit 1
fi

# Warn if secret key is still the default
if grep -q "change-this-to-a-random-secret-string" .env; then
    echo "WARNING: APP_SECRET_KEY is still the example value."
    echo "  Generate one: openssl rand -hex 32"
    echo "  Then update APP_SECRET_KEY in .env"
    echo ""
fi

if [ ! -f "$COMPOSE_FILE" ]; then
    echo "ERROR: $COMPOSE_FILE not found. Run from the project root."
    exit 1
fi

# ── Pull latest code ──────────────────────────────────────────────────────────
if git rev-parse --git-dir &>/dev/null 2>&1; then
    echo "[1/4] Pulling latest code..."
    git pull
else
    echo "[1/4] Not a git repo — skipping pull."
fi

# ── Build images ──────────────────────────────────────────────────────────────
echo "[2/4] Building Docker images..."
docker compose -f "$COMPOSE_FILE" build --pull

# ── Start / restart services ──────────────────────────────────────────────────
echo "[3/4] Starting services..."
docker compose -f "$COMPOSE_FILE" up -d --remove-orphans

# ── Health check ─────────────────────────────────────────────────────────────
echo "[4/4] Waiting for services to become healthy..."
MAX_WAIT=60
WAITED=0
until curl -sf "$API_HEALTH_URL" >/dev/null 2>&1; do
    if [ $WAITED -ge $MAX_WAIT ]; then
        echo ""
        echo "ERROR: API did not become healthy within ${MAX_WAIT}s."
        echo "Check logs: docker compose -f $COMPOSE_FILE logs api"
        exit 1
    fi
    printf "."
    sleep 3
    WAITED=$((WAITED + 3))
done

echo ""
echo ""

# ── Print status ──────────────────────────────────────────────────────────────
VPS_IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "your-vps-ip")
echo "============================================"
echo "  Deployment successful!"
echo ""
echo "  Dashboard:  http://$VPS_IP/"
echo "  API Docs:   http://$VPS_IP/docs"
echo "  Health:     http://$VPS_IP/api/health"
echo ""
echo "  Container status:"
docker compose -f "$COMPOSE_FILE" ps
echo "============================================"
echo ""
