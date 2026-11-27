#!/bin/bash
# =============================================================================
# AI Stock Trading — VPS Bootstrap Script
# Target OS: Ubuntu 22.04 LTS
# Run as root on a fresh VPS: bash setup-vps.sh
# =============================================================================
set -e

REPO_URL="${REPO_URL:-}"   # Set to your git repo URL, e.g. https://github.com/you/repo
APP_DIR="/opt/ai-stock-trading"

echo ""
echo "============================================"
echo "  AI Stock Trading VPS Setup"
echo "  Target: Ubuntu 22.04 LTS"
echo "============================================"
echo ""

# ── 1. System update ──────────────────────────────────────────────────────────
echo "[1/7] Updating system packages..."
apt-get update -q && apt-get upgrade -y -q

# ── 2. Install Docker ─────────────────────────────────────────────────────────
echo "[2/7] Installing Docker..."
if ! command -v docker &>/dev/null; then
    curl -fsSL https://get.docker.com | sh
    systemctl enable docker
    systemctl start docker
    echo "Docker installed: $(docker --version)"
else
    echo "Docker already installed: $(docker --version)"
fi

# ── 3. Install Docker Compose plugin ─────────────────────────────────────────
echo "[3/7] Installing Docker Compose..."
if ! docker compose version &>/dev/null 2>&1; then
    apt-get install -y -q docker-compose-plugin
fi
echo "Docker Compose: $(docker compose version)"

# ── 4. Install utilities ──────────────────────────────────────────────────────
echo "[4/7] Installing utilities (git, curl, ufw, certbot)..."
apt-get install -y -q git curl ufw certbot python3-certbot-nginx

# ── 5. Configure firewall ─────────────────────────────────────────────────────
echo "[5/7] Configuring UFW firewall..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow ssh       # OpenSSH
ufw allow http      # Port 80
ufw allow https     # Port 443
ufw --force enable
echo "Firewall rules:"
ufw status numbered

# ── 6. Clone / pull repository ────────────────────────────────────────────────
echo "[6/7] Setting up application directory..."
if [ -d "$APP_DIR/.git" ]; then
    echo "Repository already exists — pulling latest..."
    git -C "$APP_DIR" pull
elif [ -n "$REPO_URL" ]; then
    echo "Cloning $REPO_URL → $APP_DIR"
    git clone "$REPO_URL" "$APP_DIR"
else
    echo "REPO_URL not set — creating empty directory."
    echo "Copy your project files to $APP_DIR manually, then run:"
    echo "  cd $APP_DIR && ./scripts/deploy.sh"
    mkdir -p "$APP_DIR"
fi

# ── 7. Configure environment ──────────────────────────────────────────────────
echo "[7/7] Checking .env configuration..."
if [ ! -f "$APP_DIR/.env" ]; then
    if [ -f "$APP_DIR/.env.example" ]; then
        cp "$APP_DIR/.env.example" "$APP_DIR/.env"
        echo ""
        echo "⚠  IMPORTANT: Edit $APP_DIR/.env before deploying!"
        echo "   Required changes:"
        echo "   - APP_SECRET_KEY  → run: openssl rand -hex 32"
        echo "   - POSTGRES_PASSWORD → set a strong password"
        echo "   - CORS_ORIGINS    → set to your server IP or domain"
        echo "   - DATABASE_URL    → use PostgreSQL URL (see .env comments)"
        echo ""
    fi
fi

echo ""
echo "============================================"
echo "  Setup complete!"
echo ""
echo "  Next steps:"
echo "  1. cd $APP_DIR"
echo "  2. Edit .env  (set APP_SECRET_KEY, DB password, CORS origins)"
echo "  3. ./scripts/deploy.sh"
echo ""
echo "  Optional SSL (after deploy + DNS pointing here):"
echo "  certbot --nginx -d yourdomain.com"
echo "============================================"
echo ""
